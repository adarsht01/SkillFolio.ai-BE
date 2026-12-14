"""Route aggregation for API version 1."""

from fastapi import APIRouter

from skillfolio_api.api.v1.endpoints import auth, health, knowledge, llm_key, users

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(auth.router, tags=["auth"])
api_router.include_router(llm_key.router, tags=["llm credentials"])
api_router.include_router(users.router, tags=["users"])
api_router.include_router(knowledge.router, tags=["knowledge"])
