"""Route aggregation for API version 1."""

from fastapi import APIRouter

from skillfolio_api.api.v1.endpoints import health

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["health"])
