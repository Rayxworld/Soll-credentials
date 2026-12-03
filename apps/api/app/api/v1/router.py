from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.certificate_previews import router as certificate_previews_router
from app.api.v1.credential_issuance import router as credential_issuance_router
from app.api.v1.health import router as health_router
from app.api.v1.organizations import router as organizations_router
from app.api.v1.participant_imports import router as participant_imports_router
from app.api.v1.soroban import router as soroban_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(certificate_previews_router)
api_router.include_router(organizations_router)
api_router.include_router(participant_imports_router)
api_router.include_router(credential_issuance_router)
api_router.include_router(soroban_router)
