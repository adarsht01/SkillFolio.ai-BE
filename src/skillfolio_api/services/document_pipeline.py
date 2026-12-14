"""LangGraph pipeline for extracting structured knowledge from uploaded files."""

import asyncio
from io import BytesIO
import json
import logging
from time import perf_counter
from typing import Any, TypedDict
from uuid import UUID

from docx import Document
from langgraph.graph import END, StateGraph
from openai import AsyncOpenAI, BadRequestError
from pypdf import PdfReader
from sqlalchemy import delete, select

from skillfolio_api.db.session import SessionFactory
from skillfolio_api.models.knowledge_enums import (
    KnowledgeCardinality,
    KnowledgeSourceStatus,
    KnowledgeSourceType,
)
from skillfolio_api.models.knowledge_item import KnowledgeItem
from skillfolio_api.models.knowledge_source import KnowledgeSource
from skillfolio_api.models.knowledge_type import KnowledgeType
from skillfolio_api.models.llm_credential import LlmCredential
from skillfolio_api.schemas.knowledge import (
    ExtractedKnowledgeItem,
    KnowledgeDataField,
    KnowledgeExtraction,
)
from skillfolio_api.core.security import decrypt_llm_key
from skillfolio_api.services.embeddings import embed_texts
from skillfolio_api.services.supabase_storage import download_knowledge_document

logger = logging.getLogger(__name__)
CHAT_MODEL = "gpt-4o-mini"
GROQ_CHAT_MODEL = "openai/gpt-oss-20b"
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
EXTRACTION_CHUNK_CHARS = 12_000


def _item_data(item: ExtractedKnowledgeItem) -> dict[str, Any]:
    """Convert strict key/value entries into the JSON object stored in JSONB."""
    result: dict[str, Any] = {}
    for field in item.data:
        if field.key in result:
            raise ValueError("The model returned a duplicate data key")
        value_json = field.value_json.strip()
        if not value_json:
            result[field.key] = ""
            continue
        try:
            result[field.key] = json.loads(value_json)
        except json.JSONDecodeError:
            # Keep useful extracted text even when the model omits JSON quotes.
            result[field.key] = field.value_json
    return result


def _strict_schema(model: type[KnowledgeExtraction]) -> dict[str, Any]:
    """Make the Pydantic schema conform to Groq strict structured-output rules."""
    schema = model.model_json_schema()

    def normalize(node: Any) -> None:
        if isinstance(node, dict):
            node.pop("default", None)
            if node.get("type") == "object" and isinstance(node.get("properties"), dict):
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for value in node.values():
                normalize(value)
        elif isinstance(node, list):
            for value in node:
                normalize(value)

    normalize(schema)
    return schema


def _split_text(text: str, max_chars: int = EXTRACTION_CHUNK_CHARS) -> list[str]:
    """Split long documents into bounded, paragraph-aware LLM requests."""
    chunks: list[str] = []
    current = ""
    for paragraph in text.splitlines():
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        while len(paragraph) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(paragraph[:max_chars])
            paragraph = paragraph[max_chars:]
        candidate = f"{current}\n{paragraph}" if current else paragraph
        if len(candidate) > max_chars:
            chunks.append(current)
            current = paragraph
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


async def _request_extraction(
    client: AsyncOpenAI,
    provider: str,
    messages: list[dict[str, str]],
    source_id: UUID,
) -> KnowledgeExtraction:
    """Call the configured model and validate its response against our schema."""
    if provider == "groq":
        try:
            response = await client.chat.completions.create(
                model=GROQ_CHAT_MODEL,
                messages=messages,
                # Groq defaults to 1024 completion tokens; reasoning plus extracted
                # JSON can exceed that and leave the constrained response empty.
                max_completion_tokens=8192,
                reasoning_effort="low",
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "knowledge_extraction",
                        "strict": True,
                        "schema": _strict_schema(KnowledgeExtraction),
                    },
                },
            )
        except BadRequestError as exc:
            error_body = exc.body if isinstance(exc.body, dict) else {}
            provider_error = error_body.get("error", {})
            provider_code = exc.code or (
                provider_error.get("code") if isinstance(provider_error, dict) else None
            )
            if provider_code != "json_validate_failed":
                raise
            logger.warning(
                "Groq strict structured output failed for source %s; retrying with JSON mode",
                source_id,
            )
            response = await client.chat.completions.create(
                model=GROQ_CHAT_MODEL,
                messages=messages,
                max_completion_tokens=8192,
                reasoning_effort="low",
                response_format={"type": "json_object"},
            )
        content = response.choices[0].message.content
        if not content:
            raise ValueError("Groq returned an empty structured response")
        return KnowledgeExtraction.model_validate_json(content)

    response = await client.beta.chat.completions.parse(
        model=CHAT_MODEL,
        messages=messages,
        response_format=KnowledgeExtraction,
        temperature=0,
    )
    extraction = response.choices[0].message.parsed
    if extraction is None:
        raise ValueError("The model did not return structured knowledge")
    return extraction


class PipelineState(TypedDict, total=False):
    source_id: UUID
    user_id: UUID
    file_name: str | None
    object_key: str | None
    raw_text: str
    extraction: KnowledgeExtraction
    provider: str
    api_key: str
    existing_types: list[dict[str, str]]


def _read_document(content: bytes, file_name: str) -> str:
    """Extract text from a PDF or Word document."""
    if file_name.lower().endswith(".pdf"):
        reader = PdfReader(BytesIO(content))
        return "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    document = Document(BytesIO(content))
    parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(parts).strip()


async def mark_processing(state: PipelineState) -> dict[str, Any]:
    stage_started = perf_counter()
    logger.info("Source pipeline stage started source_id=%s stage=mark_processing", state["source_id"])
    async with SessionFactory() as session:
        source = await session.get(KnowledgeSource, state["source_id"])
        if source is None:
            raise ValueError("Knowledge source no longer exists")
        source.status = KnowledgeSourceStatus.IN_PROGRESS
        source.processing_error = None
        await session.commit()
    logger.info(
        "Source pipeline stage completed source_id=%s stage=mark_processing duration_ms=%d status=%s",
        state["source_id"],
        int((perf_counter() - stage_started) * 1000),
        KnowledgeSourceStatus.IN_PROGRESS.value,
    )
    return {}


async def parse_document(state: PipelineState) -> dict[str, Any]:
    stage_started = perf_counter()
    logger.info("Source pipeline stage started source_id=%s stage=parse_document", state["source_id"])
    async with SessionFactory() as session:
        source = await session.get(KnowledgeSource, state["source_id"])
        if source is None:
            raise ValueError("Knowledge source no longer exists")
        if source.source_type == KnowledgeSourceType.MANUAL:
            logger.info("Source text parsing started source_id=%s source_type=manual", state["source_id"])
            raw_text = (source.raw_text or "").strip()
            if not raw_text:
                raise ValueError("The additional information text is empty")
            logger.info(
                "Source pipeline stage completed source_id=%s stage=parse_document duration_ms=%d text_chars=%d source_type=manual",
                state["source_id"],
                int((perf_counter() - stage_started) * 1000),
                len(raw_text),
            )
            return {"raw_text": raw_text}

    file_name = state.get("file_name")
    object_key = state.get("object_key")
    if not file_name or not object_key:
        raise ValueError("The file source is missing its stored document")
    download_started = perf_counter()
    logger.info("Source document download started source_id=%s", state["source_id"])
    content = await asyncio.to_thread(download_knowledge_document, object_key)
    logger.info(
        "Source document download completed source_id=%s duration_ms=%d bytes=%d",
        state["source_id"],
        int((perf_counter() - download_started) * 1000),
        len(content),
    )
    parse_started = perf_counter()
    logger.info("Source document text extraction started source_id=%s file_name=%s", state["source_id"], file_name)
    raw_text = await asyncio.to_thread(_read_document, content, file_name)
    logger.info(
        "Source document text extraction completed source_id=%s duration_ms=%d text_chars=%d",
        state["source_id"],
        int((perf_counter() - parse_started) * 1000),
        len(raw_text),
    )
    if not raw_text:
        raise ValueError("The document contains no extractable text")
    async with SessionFactory() as session:
        source = await session.get(KnowledgeSource, state["source_id"])
        if source is None:
            raise ValueError("Knowledge source no longer exists")
        source.raw_text = raw_text
        await session.commit()
    logger.info(
        "Source pipeline stage completed source_id=%s stage=parse_document duration_ms=%d text_chars=%d",
        state["source_id"],
        int((perf_counter() - stage_started) * 1000),
        len(raw_text),
    )
    return {"raw_text": raw_text}


async def extract_knowledge(state: PipelineState) -> dict[str, Any]:
    stage_started = perf_counter()
    logger.info(
        "Source pipeline stage started source_id=%s stage=extract_knowledge text_chars=%d",
        state["source_id"],
        len(state.get("raw_text", "")),
    )
    async with SessionFactory() as session:
        credentials = (
            await session.scalars(
                select(LlmCredential).where(
                    LlmCredential.user_id == state["user_id"],
                    LlmCredential.provider.in_(["openai", "groq"]),
                )
            )
        ).all()
        types = (
            await session.scalars(
                select(KnowledgeType).where(KnowledgeType.user_id == state["user_id"])
            )
        ).all()
    credentials_by_provider = {item.provider: item for item in credentials}
    provider = state.get("provider") or next(
        (name for name in ("openai", "groq") if name in credentials_by_provider), "openai"
    )
    credential = credentials_by_provider.get(provider)
    if credential is None:
        raise ValueError(
            "Configure an OpenAI or Groq key with PUT /api/v1/llmkey before uploading"
        )
    api_key = decrypt_llm_key(credential.encrypted_api_key)
    existing_types = [
        {"type": item.type, "cardinality": item.cardinality.value, "description": item.description or ""}
        for item in types
    ]
    chunks = _split_text(state["raw_text"])
    logger.info(
        "Source extraction configured source_id=%s provider=%s existing_types=%d chunks=%d",
        state["source_id"],
        provider,
        len(existing_types),
        len(chunks),
    )
    prompt_prefix = (
        "Extract useful, durable facts from the supplied document as knowledge items. "
        "Reuse an existing type when it fits, and always copy that type's cardinality exactly. "
        "For a new type, decide cardinality by how many independent records a person can have, "
        "not by how many fields are in one record or how many examples happen to appear in this "
        "document. Use 'one' for a unique profile fact or singleton record, even if its data object "
        "has several fields. Use 'many' when a person can have multiple separate records of that "
        "kind. For a 'many' type, emit one knowledge item per occurrence, all with the same type "
        "and cardinality; do not combine multiple records into one item or encode the records as "
        "an array in data. The fields inside each occurrence belong together in that item's data. "
        "Skills are a specific exception: collect all technology, programming language, "
        "framework, library, platform, and developer-tool skills into ONE TechnicalSkills item, "
        "and collect all conceptual, process, methodology, leadership, and communication skills "
        "into ONE ConceptualSkills item. Store each group's skills as an array under one data field; "
        "do not create one item per skill. Use cardinality 'one' for each grouped skills item. "
        "Examples (illustrative only): PersonalInformation is 'one' and can contain name, email, "
        "and location fields in one item; current_salary is 'one'; expected_salary is 'one'. "
        "ProfessionalExperience is 'many' (emit one item per job/role); Education is 'many' "
        "(one item per degree/program); Achievement is 'many' (one item per award/accomplishment). "
        "If a document contains two jobs and two degrees, return two ProfessionalExperience items "
        "and two Education items, each marked 'many'. Salary or personal-information field count "
        "does not change those types' cardinality. Few-shot example: for the fictional text "
        "'Maya lives in Pune, has current salary 90000 and expected salary 110000, worked at Acme "
        "as an analyst and later at Nova as a manager, earned a BSc, and received a design award', "
        "the expected type/cardinality decisions are PersonalInformation/one (one item containing "
        "name or location fields), current_salary/one (one item), expected_salary/one (one item), "
        "ProfessionalExperience/many (two items, one per role), Education/many (one item for the "
        "degree), and Achievement/many (one item for the award). If the example had multiple "
        "degrees or awards, emit a separate item for each, still marked 'many'. This example is "
        "only a classification guide; extract facts only from the supplied document. Return every "
        "field required by the schema. Set "
        "type_description to null when reusing a type, and provide a concise description for a new "
        "type. Set labels to [] when there are no useful labels. Represent data as an array of "
        "{key, value_json} entries; encode text values as valid JSON strings (including quotes), "
        "numbers and booleans as JSON literals, and use valid JSON for arrays or objects. "
        "Use [] for data when there are no properties. Preserve complete descriptions and narrative "
        "details from the source instead of summarizing them. For ProfessionalExperience and project "
        "records, keep the role, period, company, project name, and description as separate data fields "
        "when present. The description field must retain the full relevant source text, including "
        "responsibilities, technologies, implementation details, achievements, and outcomes; do not "
        "reduce it to a one-line headline or omit details. Preserve the original wording and specifics "
        "as closely as possible, normalizing only obvious extraction or formatting artifacts. If a "
        "description spans multiple sentences or paragraphs, include all of it. Never invent missing "
        "details. Provide a short title. Do not infer facts absent from the text. Return an empty items "
        "array when no useful facts are present.\n\n"
        f"Existing types: {json.dumps(existing_types, ensure_ascii=False)}\n\n"
    )
    client = AsyncOpenAI(
        api_key=api_key,
        **({"base_url": GROQ_BASE_URL} if provider == "groq" else {}),
    )
    try:
        extracted_items: list[ExtractedKnowledgeItem] = []
        for index, chunk in enumerate(chunks, start=1):
            prompt = (
                f"Document section {index} of {len(chunks)}. Extract facts from this section only.\n\n"
                f"{prompt_prefix}Document text:\n{chunk}"
            )
            messages = [
                {
                    "role": "system",
                    "content": (
                        "Extract facts and return one JSON object with an items array. Every item must "
                        "contain type, type_description, cardinality, title, data, and labels. Include "
                        "every field, using null or an empty array when specified. Follow the user's "
                        "instructions and do not add other fields."
                    ),
                },
                {"role": "user", "content": prompt},
            ]
            chunk_started = perf_counter()
            logger.info(
                "Source extraction request started source_id=%s provider=%s chunk=%d/%d chunk_chars=%d",
                state["source_id"],
                provider,
                index,
                len(chunks),
                len(chunk),
            )
            extraction = await _request_extraction(
                client, provider, messages, state["source_id"]
            )
            extracted_items.extend(extraction.items)
            logger.info(
                "Source extraction request completed source_id=%s provider=%s chunk=%d/%d duration_ms=%d items=%d",
                state["source_id"],
                provider,
                index,
                len(chunks),
                int((perf_counter() - chunk_started) * 1000),
                len(extraction.items),
            )
            # Teach subsequent sections about any new types introduced earlier in this document.
            known = {entry["type"].casefold() for entry in existing_types}
            for item in extraction.items:
                if item.type.casefold() not in known:
                    existing_types.append(
                        {
                            "type": item.type,
                            "cardinality": item.cardinality.value,
                            "description": item.type_description or "",
                        }
                    )
                    known.add(item.type.casefold())
        extraction = KnowledgeExtraction(items=extracted_items)
    finally:
        await client.close()
    logger.info(
        "Source pipeline stage completed source_id=%s stage=extract_knowledge duration_ms=%d items=%d provider=%s",
        state["source_id"],
        int((perf_counter() - stage_started) * 1000),
        len(extraction.items),
        provider,
    )
    return {"extraction": extraction, "api_key": api_key, "provider": provider}


async def persist_knowledge(state: PipelineState) -> dict[str, Any]:
    stage_started = perf_counter()
    extraction = state["extraction"]
    items = extraction.items
    logger.info(
        "Source pipeline stage started source_id=%s stage=persist_knowledge extracted_items=%d",
        state["source_id"],
        len(items),
    )
    async with SessionFactory() as session:
        source = await session.get(KnowledgeSource, state["source_id"])
        if source is None:
            raise ValueError("Knowledge source no longer exists")
        if source.source_type == KnowledgeSourceType.MANUAL and not items:
            raw_text = state.get("raw_text") or source.raw_text or ""
            if not raw_text.strip():
                raise ValueError("The additional information source contains no text")
            logger.warning(
                "Structured extraction returned no items for manual source %s; preserving its text as a searchable item",
                source.id,
            )
            items = [
                ExtractedKnowledgeItem(
                    type="AdditionalInformation",
                    type_description="Additional candidate information entered directly by the user.",
                    cardinality=KnowledgeCardinality.MANY,
                    title="Additional information",
                    data=[
                        KnowledgeDataField(
                            key="information",
                            value_json=json.dumps(raw_text.strip(), ensure_ascii=False),
                        )
                    ],
                    labels=["additional information"],
                )
            ]
        elif not items:
            raise ValueError("Knowledge extraction returned no items for this source")

    embedding_texts = [
        "\n".join(
            part
            for part in (
                item.type,
                item.title,
                " ".join(item.labels),
                json.dumps(_item_data(item), ensure_ascii=False, sort_keys=True),
            )
            if part
        )
        for item in items
    ]
    embedding_started = perf_counter()
    logger.info(
        "Source embedding generation started source_id=%s items=%d",
        state["source_id"],
        len(embedding_texts),
    )
    embeddings = await asyncio.to_thread(embed_texts, embedding_texts)
    logger.info(
        "Source embedding generation completed source_id=%s duration_ms=%d embeddings=%d",
        state["source_id"],
        int((perf_counter() - embedding_started) * 1000),
        len(embeddings),
    )
    async with SessionFactory() as session:
        types = (
            await session.scalars(
                select(KnowledgeType).where(KnowledgeType.user_id == state["user_id"])
            )
        ).all()
        by_name = {item.type.casefold(): item for item in types}
        source = await session.get(KnowledgeSource, state["source_id"])
        if source is None:
            raise ValueError("Knowledge source no longer exists")
        await session.execute(
            delete(KnowledgeItem).where(KnowledgeItem.source_id == source.id)
        )
        for item, embedding in zip(items, embeddings, strict=True):
            normalized_type = item.type.strip()
            existing = by_name.get(normalized_type.casefold())
            cardinality = existing.cardinality if existing is not None else item.cardinality
            if existing is None:
                existing = KnowledgeType(
                    user_id=state["user_id"],
                    type=normalized_type,
                    description=item.type_description,
                    cardinality=cardinality,
                )
                session.add(existing)
                by_name[normalized_type.casefold()] = existing
            session.add(
                KnowledgeItem(
                    user_id=state["user_id"],
                    source_id=source.id,
                    type=existing.type,
                    cardinality=cardinality,
                    title=item.title,
                    data=_item_data(item),
                    labels=item.labels,
                    embedding=embedding,
                )
            )
        source.status = KnowledgeSourceStatus.SUCCESS
        source.processing_error = None
        await session.commit()
    logger.info(
        "Source pipeline stage completed source_id=%s stage=persist_knowledge duration_ms=%d items=%d status=%s",
        state["source_id"],
        int((perf_counter() - stage_started) * 1000),
        len(items),
        KnowledgeSourceStatus.SUCCESS.value,
    )
    return {}


workflow = StateGraph(PipelineState)
workflow.add_node("mark_processing", mark_processing)
workflow.add_node("parse_document", parse_document)
workflow.add_node("extract_knowledge", extract_knowledge)
workflow.add_node("persist_knowledge", persist_knowledge)
workflow.set_entry_point("mark_processing")
workflow.add_edge("mark_processing", "parse_document")
workflow.add_edge("parse_document", "extract_knowledge")
workflow.add_edge("extract_knowledge", "persist_knowledge")
workflow.add_edge("persist_knowledge", END)
document_graph = workflow.compile()


async def process_document(
    source_id: UUID, user_id: UUID, file_name: str | None, object_key: str | None
) -> None:
    """Run the graph as a queued FastAPI background task and record failures."""
    pipeline_started = perf_counter()
    logger.info(
        "Source pipeline started source_id=%s user_id=%s file_name=%s",
        source_id,
        user_id,
        file_name or "<manual>",
    )
    try:
        await document_graph.ainvoke(
            {
                "source_id": source_id,
                "user_id": user_id,
                "file_name": file_name,
                "object_key": object_key,
            }
        )
        logger.info(
            "Source pipeline completed source_id=%s user_id=%s duration_ms=%d",
            source_id,
            user_id,
            int((perf_counter() - pipeline_started) * 1000),
        )
    except Exception:
        logger.exception("Knowledge source processing failed: %s", source_id)
        try:
            async with SessionFactory() as session:
                source = await session.get(KnowledgeSource, source_id)
                if source is not None:
                    source.status = KnowledgeSourceStatus.FAILED
                    source.processing_error = (
                        "Knowledge source processing failed. Check storage and configured LLM provider settings, then retry."
                    )
                    await session.commit()
                    logger.info(
                        "Source pipeline marked failed source_id=%s duration_ms=%d",
                        source_id,
                        int((perf_counter() - pipeline_started) * 1000),
                    )
                else:
                    logger.error("Could not mark source failed; source no longer exists source_id=%s", source_id)
        except Exception:
            logger.exception("Could not persist failed status for source_id=%s", source_id)
