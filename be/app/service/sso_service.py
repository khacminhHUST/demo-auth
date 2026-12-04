"""Đăng nhập một lần với Hicas IAM theo mô hình BFF (client "web" confidential).

- Trình duyệt chỉ giữ phiên của chính app (access token ngắn hạn + cookie refresh httpOnly như cũ).
- Token IAM (refresh/access/id) nằm ở backend, mã hoá trong bảng sso_sessions.
- Quyền KHÔNG nằm trong token: mỗi thao tác hỏi IAM (decision), giao diện dựng từ permission snapshot.
"""

import json
import logging
import re
import secrets
import uuid
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.core import crypto
from app.model.entity.refresh_token import RefreshToken
from app.model.entity.sso_session import SsoSession
from app.model.entity.user import User
from app.service import iam_client, realtime_service
from app.service.iam_client import IamTokenError, IamTokenInvalid, IamUnavailable

log = logging.getLogger(__name__)

PENDING_COOKIE_NAME = "sso_pending"
PENDING_COOKIE_PATH = "/auth/sso"
PENDING_TTL_SECONDS = 600

_GUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
# Lỗi mà IAM trả khi prompt=none mà cần người dùng thao tác → đăng nhập lại không kèm prompt
_SILENT_FAILURES = {"login_required", "interaction_required", "consent_required", "account_selection_required"}
# Lỗi refresh nghĩa là phiên IAM / tư cách thành viên đã hết → coi như đã đăng xuất
_SESSION_GONE = {"invalid_grant", "access_denied"}

PERMISSION_DASHBOARD_VIEW = "demo-auth.dashboard.view"
PERMISSION_USER_READ = "demo-auth.user.read"


def is_guid(value: str | None) -> bool:
    return bool(value and _GUID_RE.match(value))


class SsoLoginError(Exception):
    """Lỗi trong luồng đăng nhập — hiển thị cho người dùng trên trang /login."""


# ── Bắt đầu đăng nhập ────────────────────────────────────────────────────────


@dataclass
class LoginStart:
    redirect_url: str
    pending_cookie: str


def start_login(organization: str | None, project: str | None, interactive: bool) -> LoginStart:
    if not settings.iam_enabled:
        raise SsoLoginError("SSO chưa được cấu hình trên máy chủ (thiếu IAM_ISSUER / IAM_WEB_CLIENT_ID / secret)")

    org = organization if is_guid(organization) else None
    proj = project if is_guid(project) else None
    # A5: được Portal mở kèm organization → thử SSO im lặng (prompt=none) trước.
    # Không có tổ chức → để IAM tự chọn / hiện màn chọn tổ chức (organization=select).
    prompt = "none" if org and not interactive else None

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier, challenge = iam_client.new_pkce()
    try:
        url = iam_client.authorize_url(
            state=state, nonce=nonce, code_challenge=challenge, organization=org or "select", prompt=prompt
        )
    except IamUnavailable as exc:
        raise SsoLoginError(f"Không kết nối được Hicas IAM: {exc}") from exc

    pending = {"state": state, "nonce": nonce, "verifier": verifier, "org": org, "project": proj, "prompt": prompt}
    return LoginStart(redirect_url=url, pending_cookie=crypto.encrypt(json.dumps(pending)))


def read_pending(cookie_value: str | None) -> dict | None:
    raw = crypto.decrypt(cookie_value, ttl_seconds=PENDING_TTL_SECONDS)
    return json.loads(raw) if raw else None


def silent_retry_path(pending: dict, error: str | None) -> str | None:
    """IAM trả login_required cho prompt=none → đường dẫn gọi lại /auth/sso/login KHÔNG kèm prompt."""
    if pending.get("prompt") != "none" or error not in _SILENT_FAILURES:
        return None
    params = ["interactive=1"]
    if pending.get("org"):
        params.append(f"organization={pending['org']}")
    if pending.get("project"):
        params.append(f"project={pending['project']}")
    return "/auth/sso/login?" + "&".join(params)


# ── Callback: đổi code, kiểm tra token, tạo phiên ────────────────────────────


@dataclass
class LoginResult:
    user: User
    sso_session: SsoSession


def complete_login(db: Session, pending: dict, code: str) -> LoginResult:
    try:
        tokens = iam_client.exchange_code(code, pending["verifier"])
        access_token = tokens.get("access_token")
        id_token = tokens.get("id_token")
        if not id_token:
            raise SsoLoginError("IAM không trả id_token (thiếu scope openid?)")
        id_claims = iam_client.validate_id_token(id_token, pending["nonce"], access_token)

        refresh_token = tokens.get("refresh_token")
        if not access_token:
            # A4.3: đăng nhập không gắn tổ chức → chưa có access token, xin bằng refresh cho tổ chức cụ thể
            org_id = id_claims.get("organization_id") or pending.get("org")
            if not (refresh_token and org_id):
                raise SsoLoginError("IAM không trả access token cho API và không xác định được tổ chức")
            tokens = iam_client.refresh(refresh_token, org_id)
            access_token = tokens["access_token"]
            refresh_token = tokens.get("refresh_token", refresh_token)

        access_claims = iam_client.validate_access_token(access_token)
    except IamTokenError as exc:
        raise SsoLoginError(f"IAM từ chối cấp token: {exc.error} {exc.description or ''}".strip()) from exc
    except IamTokenInvalid as exc:
        raise SsoLoginError(f"Token IAM không hợp lệ: {exc}") from exc
    except IamUnavailable as exc:
        raise SsoLoginError(f"Không kết nối được Hicas IAM: {exc}") from exc

    if access_claims.get("sub") != id_claims.get("sub"):
        raise SsoLoginError("sub của access token và id token không khớp")
    if not refresh_token:
        raise SsoLoginError("IAM không trả refresh token (client chưa được cấp offline_access?)")

    user = _upsert_user(db, id_claims)
    now = datetime.now(timezone.utc)
    sso = SsoSession(
        user_id=user.id,
        iam_sub=id_claims["sub"],
        iam_sid=access_claims.get("sid"),
        organization_id=access_claims["organization_id"],
        organization_name=id_claims.get("organization_name"),
        membership_id=access_claims.get("membership_id"),
        project_id=pending.get("project"),
        refresh_token_enc=crypto.encrypt(refresh_token),
        access_token_enc=crypto.encrypt(access_token),
        access_expires_at=now + timedelta(seconds=int(tokens.get("expires_in", 300))),
        id_token_enc=crypto.encrypt(id_token),
        access_claims_json=json.dumps(access_claims),
        id_claims_json=json.dumps(id_claims),
    )
    db.add(sso)
    db.flush()
    return LoginResult(user=user, sso_session=sso)


def _upsert_user(db: Session, id_claims: dict) -> User:
    """Khoá người dùng là sub (không phải email — email đổi được)."""
    sub = id_claims["sub"]
    name = id_claims.get("name") or id_claims.get("preferred_username") or id_claims.get("email") or sub
    email = (id_claims.get("email") or "").strip().lower() or None

    user = db.query(User).filter(User.iam_sub == sub).first()
    if user is None:
        user = User(full_name=name[:255], email=email, password_hash=None, email_verified=True, iam_sub=sub)
        db.add(user)
        db.flush()
        realtime_service.publish_user_created(
            db,
            {"id": str(user.id), "full_name": user.full_name, "email": user.email, "created_at": user.created_at.isoformat()},
        )
    else:
        user.full_name = name[:255]
        user.email = email
    return user


# ── Phiên SSO đang hoạt động ─────────────────────────────────────────────────


def _session_gone(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=message)


def get_active_session(db: Session, sso_session_id: uuid.UUID) -> SsoSession:
    sso = db.get(SsoSession, sso_session_id)
    if sso is None or sso.ended_at is not None:
        raise _session_gone("Phiên Hicas IAM đã kết thúc, vui lòng đăng nhập lại")
    return sso


def find_session_by_local_refresh(db: Session, raw_hash: str) -> SsoSession | None:
    stored = db.query(RefreshToken).filter(RefreshToken.token_hash == raw_hash).first()
    now = datetime.now(timezone.utc)
    if stored is None or stored.revoked_at is not None or stored.expires_at < now or stored.sso_session_id is None:
        return None
    sso = db.get(SsoSession, stored.sso_session_id)
    return sso if sso is not None and sso.ended_at is None else None


def end_session(db: Session, sso: SsoSession, reason: str, revoke_at_iam: bool) -> None:
    if sso.ended_at is None:
        sso.ended_at = datetime.now(timezone.utc)
        sso.end_reason = reason
    refresh_token = crypto.decrypt(sso.refresh_token_enc)
    sso.refresh_token_enc = None
    sso.access_token_enc = None
    db.query(RefreshToken).filter(RefreshToken.sso_session_id == sso.id, RefreshToken.revoked_at.is_(None)).update(
        {"revoked_at": datetime.now(timezone.utc)}
    )
    if revoke_at_iam and refresh_token:
        iam_client.revoke(refresh_token)


def get_iam_access_token(db: Session, sso_session_id: uuid.UUID) -> str:
    """Access token IAM còn hạn cho API của app; hết hạn thì refresh (xoay vòng, khoá dòng để không dùng lại token cũ)."""
    sso = get_active_session(db, sso_session_id)
    now = datetime.now(timezone.utc)
    token = crypto.decrypt(sso.access_token_enc)
    if token and sso.access_expires_at and sso.access_expires_at - now > timedelta(seconds=30):
        return token

    # Khoá dòng: hai request cùng lúc không được cùng dùng một refresh token (IAM không cho dùng lại)
    sso = (
        db.query(SsoSession).filter(SsoSession.id == sso_session_id).with_for_update().populate_existing().one_or_none()
    )
    if sso is None or sso.ended_at is not None:
        db.rollback()
        raise _session_gone("Phiên Hicas IAM đã kết thúc, vui lòng đăng nhập lại")
    token = crypto.decrypt(sso.access_token_enc)
    if token and sso.access_expires_at and sso.access_expires_at - now > timedelta(seconds=30):
        db.commit()  # request khác vừa refresh xong
        return token

    refresh_token = crypto.decrypt(sso.refresh_token_enc)
    if not refresh_token:
        end_session(db, sso, "refresh_token_missing", revoke_at_iam=False)
        db.commit()
        raise _session_gone("Phiên Hicas IAM đã kết thúc, vui lòng đăng nhập lại")
    try:
        tokens = iam_client.refresh(refresh_token, sso.organization_id)
        claims = iam_client.validate_access_token(tokens["access_token"])
    except IamTokenError as exc:
        if exc.error in _SESSION_GONE:
            # A8: phiên IAM bị kết thúc ở nơi khác (Portal / app khác) hoặc đã rời tổ chức → đăng xuất
            end_session(db, sso, f"iam_{exc.error}", revoke_at_iam=False)
            db.commit()
            raise _session_gone("Phiên Hicas IAM đã kết thúc (đăng xuất ở nơi khác hoặc mất quyền tổ chức)") from exc
        db.rollback()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"IAM từ chối refresh: {exc.error}") from exc
    except IamTokenInvalid as exc:
        db.rollback()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Access token IAM không hợp lệ: {exc}") from exc
    except IamUnavailable as exc:
        db.rollback()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Hicas IAM tạm không phục vụ, thử lại sau") from exc

    sso.refresh_token_enc = crypto.encrypt(tokens.get("refresh_token") or refresh_token)
    sso.access_token_enc = crypto.encrypt(tokens["access_token"])
    sso.access_expires_at = now + timedelta(seconds=int(tokens.get("expires_in", 300)))
    sso.access_claims_json = json.dumps(claims)
    sso.membership_id = claims.get("membership_id") or sso.membership_id
    if tokens.get("id_token"):
        sso.id_token_enc = crypto.encrypt(tokens["id_token"])
    db.commit()
    return tokens["access_token"]


# ── Phân quyền ───────────────────────────────────────────────────────────────


def decide(db: Session, sso_session_id: uuid.UUID, action: str, resource_type: str, resource_id: str) -> dict:
    """Hỏi IAM một quyết định, trả nguyên kết quả allow/deny. Chỉ raise khi không hỏi được (401/502/503)."""
    if not settings.iam_decisions_enabled:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Chưa cấu hình client machine (IAM_SERVICE_CLIENT_ID / secret) để hỏi quyền IAM",
        )
    subject_token = get_iam_access_token(db, sso_session_id)
    sso = get_active_session(db, sso_session_id)
    resource = {"type": resource_type, "id": resource_id, "organizationId": sso.organization_id}
    if sso.project_id:
        resource["projectId"] = sso.project_id
    try:
        result = iam_client.decide(subject_token, action, resource)
    except IamUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "API phân quyền IAM tạm không phục vụ") from exc
    except IamTokenError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"IAM từ chối lời hỏi quyền: {exc}") from exc
    if result.get("decision") != "allow":
        reason = result.get("reasonCode") or "DENIED"
        if reason in ("TOKEN_INVALID", "TOKEN_INACTIVE"):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"IAM: {reason}")
    return result


def require_decision(db: Session, sso_session_id: uuid.UUID, action: str, resource_type: str, resource_id: str) -> dict:
    """A7.1: hỏi IAM cho đúng thao tác này. 401 khi TOKEN_INVALID/INACTIVE, 403 với mọi từ chối khác."""
    result = decide(db, sso_session_id, action, resource_type, resource_id)
    if result.get("decision") == "allow":
        return result
    reason = result.get("reasonCode") or "DENIED"
    raise HTTPException(status.HTTP_403_FORBIDDEN, f"IAM từ chối quyền {action}: {reason}")


def get_context(db: Session, sso_session_id: uuid.UUID) -> dict:
    """Dữ liệu cho trang test: claims đã kiểm tra + permission snapshot (A7.2)."""
    subject_token = get_iam_access_token(db, sso_session_id)
    sso = get_active_session(db, sso_session_id)

    snapshot, snapshot_error = None, None
    if not settings.iam_decisions_enabled:
        snapshot_error = "Chưa cấu hình client machine (IAM_SERVICE_CLIENT_ID / secret) nên chưa hỏi được quyền"
    else:
        try:
            snapshot = iam_client.permission_snapshot(subject_token, sso.organization_id, sso.project_id, True)
        except IamUnavailable as exc:
            snapshot_error = f"API phân quyền IAM tạm không phục vụ: {exc}"
        except IamTokenError as exc:
            snapshot_error = f"IAM từ chối: {exc.error} {exc.description or ''}"

    return {
        "organization": {"id": sso.organization_id, "name": sso.organization_name},
        "membership_id": sso.membership_id,
        "project_id": sso.project_id,
        "access_token": {
            "claims": json.loads(sso.access_claims_json or "{}"),
            "expires_at": sso.access_expires_at.isoformat() if sso.access_expires_at else None,
        },
        "id_token_claims": json.loads(sso.id_claims_json or "{}"),
        "session": {"id": str(sso.id), "created_at": sso.created_at.isoformat()},
        "decisions_enabled": settings.iam_decisions_enabled,
        "snapshot": snapshot,
        "snapshot_error": snapshot_error,
    }


def set_project(db: Session, sso_session_id: uuid.UUID, project_id: str | None) -> None:
    if project_id is not None and not is_guid(project_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "project_id phải là GUID")
    sso = get_active_session(db, sso_session_id)
    sso.project_id = project_id
    db.commit()


def logout(db: Session, sso_session_id: uuid.UUID, everywhere: bool) -> str | None:
    """Đăng xuất: chỉ app (thu hồi refresh token IAM của app) hoặc toàn bộ (trả URL /connect/logout)."""
    sso = db.get(SsoSession, sso_session_id)
    if sso is None:
        return None
    id_token = crypto.decrypt(sso.id_token_enc)
    end_session(db, sso, "logout_everywhere" if everywhere else "logout_app", revoke_at_iam=True)
    db.commit()
    if not everywhere or not settings.iam_enabled:
        return None
    try:
        return iam_client.end_session_url(id_token)
    except IamUnavailable:
        return None


# ── Feed sự kiện thay đổi quyền (A7.3) ───────────────────────────────────────

_events_cursor: str | None = None
_recent_events: deque = deque(maxlen=200)


def poll_context_events() -> None:
    """Chạy định kỳ (scheduler). Lưu cursor trong bộ nhớ — đủ cho bản test 1 worker."""
    global _events_cursor
    if not settings.iam_decisions_enabled:
        return
    try:
        for _ in range(50):
            page = iam_client.context_events(_events_cursor)
            for item in page.get("items", []):
                _recent_events.append(item)
            _events_cursor = page.get("nextCursor") or _events_cursor
            if not page.get("hasMore"):
                break
    except (IamUnavailable, IamTokenError) as exc:
        log.warning("Không đọc được context-events: %s", exc)


def recent_events(organization_id: str, limit: int = 20) -> list[dict]:
    items = [e for e in _recent_events if e.get("organizationId") == organization_id]
    return items[-limit:][::-1]
