"""Gọi Hicas IAM: OIDC (discovery, JWKS, /connect/*) và API phân quyền /internal/v1 (decisions, snapshots, events).

Tham chiếu: tài liệu bàn giao Hicas, Phần A (A4 đăng nhập, A6 kiểm tra token, A7 hỏi quyền, A8 đăng xuất).
"""

import base64
import hashlib
import logging
import secrets
import threading
import time
import uuid
from urllib.parse import urlencode

import httpx
from jose import jwt
from jose.exceptions import JOSEError

from app.config import settings

log = logging.getLogger(__name__)

_DISCOVERY_TTL = 3600
_lock = threading.Lock()
_discovery: dict | None = None
_discovery_at = 0.0
_jwks: dict | None = None
_jwks_at = 0.0
_service_token: str | None = None
_service_token_exp = 0.0


class IamUnavailable(Exception):
    """IAM không trả lời / lỗi 5xx → API của app trả 503 (thử lại)."""


class IamTokenError(Exception):
    """/connect/token hoặc /internal trả lỗi (invalid_grant, access_denied, invalid_scope, 4xx...)."""

    def __init__(self, error: str, description: str | None = None, status_code: int = 400):
        super().__init__(f"{error}: {description or ''}")
        self.error = error
        self.description = description
        self.status_code = status_code


class IamTokenInvalid(Exception):
    """Token IAM không qua được kiểm tra chữ ký / iss / aud / typ / hạn."""


def _http() -> httpx.Client:
    return httpx.Client(timeout=settings.IAM_HTTP_TIMEOUT_SECONDS)


def _get_json(url: str) -> dict:
    try:
        with _http() as client:
            response = client.get(url)
    except httpx.HTTPError as exc:
        raise IamUnavailable(str(exc)) from exc
    if response.status_code >= 400:
        raise IamUnavailable(f"{url} → {response.status_code}")
    return response.json()


# ── Discovery / JWKS ─────────────────────────────────────────────────────────


def discovery() -> dict:
    global _discovery, _discovery_at
    with _lock:
        cached, cached_at = _discovery, _discovery_at
    if cached is not None and time.time() - cached_at < _DISCOVERY_TTL:
        return cached
    data = _get_json(f"{settings.IAM_ISSUER.rstrip('/')}/.well-known/openid-configuration")
    with _lock:
        _discovery, _discovery_at = data, time.time()
    return data


def issuer() -> str:
    # Lấy đúng chuỗi issuer từ discovery (STG có dấu "/" ở cuối) để so khớp claim iss
    return discovery()["issuer"]


def _jwks_keys(force: bool = False) -> list[dict]:
    global _jwks, _jwks_at
    with _lock:
        cached, cached_at = _jwks, _jwks_at
    if force or cached is None or time.time() - cached_at > _DISCOVERY_TTL:
        cached = _get_json(discovery()["jwks_uri"])
        with _lock:
            _jwks, _jwks_at = cached, time.time()
    return cached.get("keys", [])


def _signing_key(token: str) -> dict:
    try:
        header = jwt.get_unverified_header(token)
    except JOSEError as exc:
        raise IamTokenInvalid("Token không phải JWT") from exc
    kid = header.get("kid")
    for force in (False, True):  # không thấy kid → tải lại JWKS một lần (IAM xoay khoá)
        keys = [k for k in _jwks_keys(force) if k.get("use", "sig") == "sig"]
        match = [k for k in keys if kid is None or k.get("kid") == kid]
        if match:
            return match[0]
    raise IamTokenInvalid(f"Không tìm thấy khoá ký kid={kid}")


def _decode(token: str, audience: str, access_token: str | None = None) -> dict:
    key = _signing_key(token)
    try:
        return jwt.decode(
            token,
            key,
            algorithms=[key.get("alg") or jwt.get_unverified_header(token).get("alg", "RS256")],
            audience=audience,
            issuer=issuer(),
            access_token=access_token,
            options={"leeway": 60},
        )
    except JOSEError as exc:
        raise IamTokenInvalid(str(exc)) from exc


def validate_access_token(token: str) -> dict:
    """A6: chữ ký theo JWKS, iss đúng IAM, aud đúng audience API của mình, typ = at+jwt, còn hạn."""
    try:
        typ = (jwt.get_unverified_header(token).get("typ") or "").lower()
    except JOSEError as exc:
        raise IamTokenInvalid("Access token không phải JWT") from exc
    if typ != "at+jwt":
        raise IamTokenInvalid(f"typ={typ!r}, cần at+jwt")
    return _decode(token, settings.IAM_API_AUDIENCE)


def validate_id_token(token: str, nonce: str, access_token: str | None) -> dict:
    claims = _decode(token, settings.IAM_WEB_CLIENT_ID, access_token=access_token)
    if claims.get("nonce") != nonce:
        raise IamTokenInvalid("nonce không khớp")
    return claims


# ── Authorization code + PKCE ────────────────────────────────────────────────


def new_pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def authorize_url(*, state: str, nonce: str, code_challenge: str, organization: str | None, prompt: str | None) -> str:
    params = {
        "client_id": settings.IAM_WEB_CLIENT_ID,
        "response_type": "code",
        "redirect_uri": settings.iam_redirect_uri,
        "scope": f"openid profile email offline_access {settings.IAM_API_SCOPE}",
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    if organization:
        params["organization"] = organization
    if prompt:
        params["prompt"] = prompt
    return f"{discovery()['authorization_endpoint']}?{urlencode(params)}"


def _token_request(form: dict) -> dict:
    try:
        with _http() as client:
            response = client.post(discovery()["token_endpoint"], data=form)
    except httpx.HTTPError as exc:
        raise IamUnavailable(str(exc)) from exc
    if response.status_code >= 500:
        raise IamUnavailable(f"/connect/token → {response.status_code}")
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code != 200 or "error" in data:
        raise IamTokenError(data.get("error", f"HTTP_{response.status_code}"), data.get("error_description"),
                            response.status_code)
    return data


def exchange_code(code: str, code_verifier: str) -> dict:
    return _token_request(
        {
            "grant_type": "authorization_code",
            "client_id": settings.IAM_WEB_CLIENT_ID,
            "client_secret": settings.IAM_WEB_CLIENT_SECRET,
            "code": code,
            "redirect_uri": settings.iam_redirect_uri,
            "code_verifier": code_verifier,
        }
    )


def refresh(refresh_token: str, organization_id: str) -> dict:
    """A4.4: access token cho MỘT API + MỘT tổ chức. Refresh token xoay vòng — luôn lưu token mới."""
    return _token_request(
        {
            "grant_type": "refresh_token",
            "client_id": settings.IAM_WEB_CLIENT_ID,
            "client_secret": settings.IAM_WEB_CLIENT_SECRET,
            "refresh_token": refresh_token,
            "scope": settings.IAM_API_SCOPE,
            "organization": organization_id,
        }
    )


def revoke(refresh_token: str) -> None:
    try:
        endpoint = discovery().get("revocation_endpoint")
        if not endpoint:
            return
        with _http() as client:
            client.post(
                endpoint,
                data={
                    "token": refresh_token,
                    "token_type_hint": "refresh_token",
                    "client_id": settings.IAM_WEB_CLIENT_ID,
                    "client_secret": settings.IAM_WEB_CLIENT_SECRET,
                },
            )
    except (httpx.HTTPError, IamUnavailable) as exc:
        log.warning("Không thu hồi được refresh token IAM: %s", exc)


def end_session_url(id_token: str | None) -> str:
    """A8: single sign-out — kết thúc phiên IAM, thu hồi mọi refresh token của phiên ở mọi ứng dụng."""
    params = {"post_logout_redirect_uri": settings.iam_post_logout_redirect_uri, "state": secrets.token_urlsafe(16)}
    if id_token:
        params["id_token_hint"] = id_token
    return f"{discovery()['end_session_endpoint']}?{urlencode(params)}"


# ── API phân quyền /internal/v1 (client machine decisionCaller) ──────────────


def _service_access_token(force: bool = False) -> str:
    global _service_token, _service_token_exp
    with _lock:
        if not force and _service_token and time.time() < _service_token_exp - 30:
            return _service_token
    data = _token_request(
        {
            "grant_type": "client_credentials",
            "client_id": settings.IAM_SERVICE_CLIENT_ID,
            "client_secret": settings.IAM_SERVICE_CLIENT_SECRET,
            "scope": "iam-internal",
        }
    )
    with _lock:
        _service_token = data["access_token"]
        _service_token_exp = time.time() + int(data.get("expires_in", 300))
        return _service_token


def _internal(method: str, path: str, *, json: dict | None = None, params: dict | None = None) -> dict:
    url = f"{settings.IAM_ISSUER.rstrip('/')}/internal/v1{path}"
    for attempt in range(2):
        headers = {"Authorization": f"Bearer {_service_access_token(force=attempt > 0)}"}
        try:
            with _http() as client:
                response = client.request(method, url, json=json, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise IamUnavailable(str(exc)) from exc
        if response.status_code == 401 and attempt == 0:
            continue  # token iam-internal hết hạn sớm → xin lại một lần
        if response.status_code >= 500:
            raise IamUnavailable(f"{path} → {response.status_code}")
        if response.status_code >= 400:
            raise IamTokenError(f"HTTP_{response.status_code}", response.text[:500], response.status_code)
        return response.json()
    raise IamTokenError("HTTP_401", "Client machine bị từ chối (thiếu decisionCaller hoặc scope iam-internal)", 401)


def decide(subject_token: str, action: str, resource: dict) -> dict:
    """A7.1: một quyết định allow/deny cho một thao tác. Không lưu đệm (maxAgeSeconds = 0)."""
    return _internal(
        "POST",
        "/authorization/decisions",
        json={"requestId": str(uuid.uuid4()), "subjectToken": subject_token, "action": action, "resource": resource},
    )


def permission_snapshot(subject_token: str, organization_id: str, project_id: str | None, include_projects: bool) -> dict:
    """A7.2: quyền của người dùng trong tổ chức / dự án — dùng dựng giao diện."""
    body = {
        "requestId": str(uuid.uuid4()),
        "subjectToken": subject_token,
        "organizationId": organization_id,
        "includeProjects": include_projects,
    }
    if project_id:
        body["projectId"] = project_id
    return _internal("POST", "/authorization/permission-snapshots", json=body)


def context_events(after: str | None, limit: int = 100) -> dict:
    """A7.3: feed authorization.context.changed (cũ nhất trước)."""
    params: dict = {"limit": limit}
    if after:
        params["after"] = after
    return _internal("GET", "/context-events", params=params)
