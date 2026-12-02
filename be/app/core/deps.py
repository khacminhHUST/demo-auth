import uuid
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.session import get_db
from app.model.entity.user import User

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthContext:
    user: User
    # Có giá trị khi người dùng đăng nhập bằng Hicas IAM — dùng để hỏi quyền IAM cho từng thao tác
    sso_session_id: uuid.UUID | None


def _resolve(token: str, db: Session) -> AuthContext:
    payload = decode_access_token(token)
    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token không hợp lệ hoặc đã hết hạn")

    user = db.get(User, uuid.UUID(payload["sub"]))
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Người dùng không tồn tại")

    ssid = payload.get("ssid")
    if not ssid:
        # Token của đăng nhập email/mật khẩu cũ — app chỉ còn chấp nhận phiên Hicas IAM
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Vui lòng đăng nhập bằng Hicas IAM")
    return AuthContext(user=user, sso_session_id=uuid.UUID(ssid))


def get_auth_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> AuthContext:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Chưa đăng nhập")
    return _resolve(credentials.credentials, db)


def get_current_user(ctx: AuthContext = Depends(get_auth_context)) -> User:
    return ctx.user


def get_sso_context(ctx: AuthContext = Depends(get_auth_context)) -> AuthContext:
    if ctx.sso_session_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Phiên này không đăng nhập bằng Hicas IAM")
    return ctx


def get_auth_context_from_query_token(
    token: str = Query(...),
    db: Session = Depends(get_db),
) -> AuthContext:
    # Dùng riêng cho endpoint SSE (EventSource của trình duyệt không set được header Authorization)
    return _resolve(token, db)
