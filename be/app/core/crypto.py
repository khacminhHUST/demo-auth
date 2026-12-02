import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings

# Khoá mã hoá token IAM lưu trong DB / cookie tạm, suy ra từ JWT_ACCESS_SECRET
# (đổi secret = mọi phiên SSO phải đăng nhập lại).
_fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"sso:{settings.JWT_ACCESS_SECRET}".encode()).digest()))


def encrypt(value: str) -> str:
    return _fernet.encrypt(value.encode("utf-8")).decode("ascii")


def decrypt(value: str | None, ttl_seconds: int | None = None) -> str | None:
    if not value:
        return None
    try:
        return _fernet.decrypt(value.encode("ascii"), ttl=ttl_seconds).decode("utf-8")
    except (InvalidToken, ValueError):
        return None
