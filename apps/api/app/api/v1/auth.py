import secrets
from datetime import datetime, timezone
import hmac

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    AuthContext,
    get_current_auth,
    require_csrf,
)
from app.core.config import settings
from app.core.security import hash_token
from app.db.dependencies import get_db
from app.models import User
from app.schemas.auth import (
    AuthenticatedResponse,
    CSRFTokenResponse,
    AuthenticatedUserResponse,
    MessageResponse,
    PasswordLoginRequest,
)
from app.services.auth_session import (
    create_auth_session,
    revoke_auth_session,
)
from app.services.email_otp import normalize_email
from app.services.ip_rate_limit import enforce_ip_rate_limit


router = APIRouter(prefix="/auth", tags=["Authentication"])


def _allowed_owner_emails() -> set[str]:
    configured = [settings.owner_email, settings.owner_emails]
    return {
        normalize_email(email)
        for value in configured
        for email in value.split(",")
        if email.strip()
    }


def _require_owner_email(email: str) -> str:
    normalized = normalize_email(email)
    if normalized not in _allowed_owner_emails():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This workspace is restricted to its authorised operators.",
        )
    return normalized


def set_auth_cookies(
    response: Response,
    session_token: str,
    csrf_token: str,
) -> None:
    max_age = settings.session_ttl_days * 24 * 60 * 60

    response.set_cookie(
        key=settings.session_cookie_name,
        value=session_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )

    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite=settings.cookie_samesite,
    )

    response.delete_cookie(
        key=settings.csrf_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=False,
        samesite=settings.cookie_samesite,
    )


@router.post(
    "/login",
    response_model=AuthenticatedResponse,
)
def password_login(
    request: Request,
    payload: PasswordLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthenticatedResponse:
    email = _require_owner_email(str(payload.email))
    configured_password = settings.shared_access_password

    if configured_password is None or not configured_password.get_secret_value():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Private workspace access is not configured.",
        )

    enforce_ip_rate_limit(request, db, "password_login")

    if not hmac.compare_digest(
        payload.password,
        configured_password.get_secret_value(),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or workspace password.",
        )

    user = db.scalar(
        select(User)
        .where(func.lower(User.email) == email)
        .with_for_update()
    )
    now = datetime.now(timezone.utc)

    if user is None:
        user = User(email=email, email_verified_at=now)
        db.add(user)
        db.flush()
    elif not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is inactive.",
        )
    elif user.email_verified_at is None:
        user.email_verified_at = now

    created = create_auth_session(db, user)
    db.commit()

    set_auth_cookies(response, created.session_token, created.csrf_token)

    return AuthenticatedResponse(
        user=AuthenticatedUserResponse(id=user.id, email=user.email),
        csrf_token=created.csrf_token,
    )


@router.get(
    "/me",
    response_model=AuthenticatedUserResponse,
)
def current_user(
    auth: AuthContext = Depends(get_current_auth),
) -> AuthenticatedUserResponse:
    return AuthenticatedUserResponse(
        id=auth.user.id,
        email=auth.user.email,
    )


@router.post(
    "/logout",
    response_model=MessageResponse,
)
def logout(
    response: Response,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> MessageResponse:
    revoke_auth_session(db, auth.session)
    db.commit()
    clear_auth_cookies(response)

    return MessageResponse(message="Signed out successfully.")


@router.post(
    "/csrf",
    response_model=CSRFTokenResponse,
)
def refresh_csrf_token(
    response: Response,
    auth: AuthContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> CSRFTokenResponse:
    """Rotate the CSRF token for an existing authenticated session."""
    csrf_token = secrets.token_urlsafe(32)
    auth.session.csrf_token_hash = hash_token(csrf_token)
    db.commit()

    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        max_age=settings.session_ttl_days * 24 * 60 * 60,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )
    return CSRFTokenResponse(csrf_token=csrf_token)
