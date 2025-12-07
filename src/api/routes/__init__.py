"""API routes"""

from fastapi import APIRouter

from src.api.routes import consumers, bills, jobs

# Health routes are included separately at root level in main.py
api_router = APIRouter()

# Job-based routes (primary interface)
api_router.include_router(jobs.router)

# Resource routes
api_router.include_router(consumers.router)
api_router.include_router(bills.router)

__all__ = ["api_router"]
