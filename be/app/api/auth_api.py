import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.config import settings
from app.core.deps import get_current_user
from app.core.security import decode_access_token
from app.db.session import get_db
from app.model.entity.user import User
from app.model.schema.auth_schema import AccessTokenResponse, LogoutResponse, UserResponse
from app.service import auth_service

# Đăng nhập chỉ qua Hicas IAM (/auth/sso/*). Router này giữ phiên của app: làm mới, đăng xuất, thông tin mình.
router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE_NAME = "refresh_token"


def _set_refresh_cookie(response: Response, raw_refresh_token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh_token,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        path="/",
    )


@router.post("/refresh", response_model=AccessTokenResponse)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    raw_refresh_token = request.cookies.get(REFRESH_COOKIE_NAME)
    access_token, new_raw_refresh_token = auth_service.refresh_access_token(
        db, raw_refresh_token, request.headers.get("user-agent"), request.client.host if request.client else None
    )
    _set_refresh_cookie(response, new_raw_refresh_token)

    payload = decode_access_token(access_token)
    user = db.get(User, uuid.UUID(payload["sub"]))
    return AccessTokenResponse(access_token=access_token, user=UserResponse.model_validate(user))


@router.post("/logout", response_model=LogoutResponse)
def logout(request: Request, response: Response, sso_everywhere: bool = False, db: Session = Depends(get_db)):
    raw_refresh_token = request.cookies.get(REFRESH_COOKIE_NAME)
    logout_url = auth_service.logout(db, raw_refresh_token, sso_everywhere)
    response.delete_cookie(REFRESH_COOKIE_NAME, path="/")
    return LogoutResponse(message="Đã đăng xuất", logout_url=logout_url)


@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_user)):
    return UserResponse.model_validate(current_user)
