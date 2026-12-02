"""Phiên của app (access token ngắn hạn + refresh token xoay vòng trong cookie httpOnly).

App không còn tự đăng nhập bằng email/mật khẩu: phiên chỉ được tạo sau khi đăng nhập Hicas IAM thành công
(sso_api callback → issue_sso_login). Mỗi phiên local trỏ tới một phiên IAM (sso_sessions).
"""

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import create_access_token, generate_raw_token, hash_token
from app.model.entity.refresh_token import RefreshToken
from app.model.entity.sso_session import SsoSession
from app.model.entity.user import User
from app.service import sso_service


def issue_sso_login(db: Session, user: User, sso_session_id, user_agent: str | None, ip: str | None) -> str:
    """Phiên local cho người vừa đăng nhập bằng Hicas IAM. Trả refresh token thô để đặt cookie."""
    raw = _issue_refresh_token(db, user, user_agent, ip, sso_session_id)
    db.commit()
    return raw


def _issue_refresh_token(db: Session, user: User, user_agent: str | None, ip: str | None, sso_session_id) -> str:
    raw_token = generate_raw_token()
    refresh_token = RefreshToken(
        user_id=user.id,
        sso_session_id=sso_session_id,
        token_hash=hash_token(raw_token),
        user_agent=user_agent,
        ip=ip,
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(refresh_token)
    return raw_token


def refresh_access_token(
    db: Session, raw_refresh_token: str | None, user_agent: str | None, ip: str | None
) -> tuple[str, str]:
    unauthorized = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Phiên đăng nhập không hợp lệ")

    if not raw_refresh_token:
        raise unauthorized

    token_hash = hash_token(raw_refresh_token)
    # khoá row ngay khi đọc để 2 request refresh cùng lúc (2 tab, StrictMode double-effect...)
    # không thể cùng đọc thấy "chưa revoke" rồi cùng xoay token từ 1 row gốc
    stored = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).with_for_update().first()

    if stored is None:
        raise unauthorized

    if stored.revoked_at is not None:
        # token cũ bị dùng lại sau khi đã rotate -> nghi ngờ bị đánh cắp, revoke toàn bộ token của user
        db.query(RefreshToken).filter(RefreshToken.user_id == stored.user_id, RefreshToken.revoked_at.is_(None)).update(
            {"revoked_at": datetime.now(timezone.utc)}
        )
        db.commit()
        raise unauthorized

    if stored.expires_at < datetime.now(timezone.utc):
        raise unauthorized

    user = db.get(User, stored.user_id)
    # Phiên không gắn với phiên Hicas IAM (phiên email/mật khẩu cũ) không còn hợp lệ
    if user is None or stored.sso_session_id is None:
        stored.revoked_at = datetime.now(timezone.utc)
        db.commit()
        raise unauthorized

    sso_session_id = stored.sso_session_id
    sso = db.get(SsoSession, sso_session_id)
    if sso is None or sso.ended_at is not None:
        stored.revoked_at = datetime.now(timezone.utc)
        db.commit()
        raise unauthorized

    new_raw_token = _issue_refresh_token(db, user, user_agent, ip, sso_session_id)
    stored.revoked_at = datetime.now(timezone.utc)
    stored.replaced_by = hash_token(new_raw_token)

    access_token = create_access_token(user.id, user.email, sso_session_id)
    db.commit()

    # Mỗi lần làm mới phiên local, xác nhận phiên IAM còn sống: access token IAM hết hạn thì refresh;
    # nhận invalid_grant (đã đăng xuất ở Portal / app khác) → sso_service kết thúc phiên và trả 401.
    try:
        sso_service.get_iam_access_token(db, sso_session_id)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            raise unauthorized from exc
        # IAM tạm lỗi (502/503) → giữ phiên, thử lại ở lần sau

    return access_token, new_raw_token


def logout(db: Session, raw_refresh_token: str | None, sso_everywhere: bool = False) -> str | None:
    """Thu hồi phiên local và refresh token IAM của app; sso_everywhere=True trả về URL /connect/logout
    để trình duyệt chuyển tới (kết thúc phiên IAM ở mọi ứng dụng)."""
    if not raw_refresh_token:
        return None
    token_hash = hash_token(raw_refresh_token)
    stored = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
    if stored is None:
        return None
    if stored.revoked_at is None:
        stored.revoked_at = datetime.now(timezone.utc)
        db.commit()
    if stored.sso_session_id is not None:
        return sso_service.logout(db, stored.sso_session_id, sso_everywhere)
    return None
