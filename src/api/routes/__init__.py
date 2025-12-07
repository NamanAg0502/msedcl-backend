"""API routes"""

from fastapi import APIRouter

from src.api.routes import consumers, bills, login, register, bill_download, bill_sync, jobs

# Health routes are included separately at root level in main.py
api_router = APIRouter()

# New job-based routes (recommended)
api_router.include_router(jobs.router)

# Existing routes (to be deprecated)
api_router.include_router(consumers.router)
api_router.include_router(bills.router)
api_router.include_router(bill_download.router)
api_router.include_router(bill_sync.router)
api_router.include_router(login.router)
api_router.include_router(register.router)

__all__ = ["api_router"]
