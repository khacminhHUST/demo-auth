"""Hicas IAM SSO (BFF). Mọi đường dẫn nằm dưới /auth/sso nên Nginx/Vite đang proxy /auth là đủ.

- GET  /auth/sso/login     launch URL đăng ký với Portal; Portal thêm ?organization=&project=
- GET  /auth/sso/callback  redirect_uri đăng ký trong manifest
- GET  /auth/sso/status    FE biết SSO đã bật chưa
- GET  /auth/sso/context   claims + permission snapshot (trang test)
- POST /auth/sso/project   chọn dự án đang làm việc (chỉ là điều hướng; quyền luôn hỏi lại IAM)
- GET  /auth/sso/events    sự kiện authorization.context.changed gần đây của tổ chức
"""

import logging
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.auth_api import REFRESH_COOKIE_NAME, _set_refresh_cookie
from app.config import settings
from app.core.deps import AuthContext, get_sso_context
from app.core.security import hash_token
from app.db.session import get_db
from app.service import auth_service, sso_service
from app.service.sso_service import PENDING_COOKIE_NAME, PENDING_COOKIE_PATH, SsoLoginError

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth/sso", tags=["sso"])


def _error_redirect(message: str) -> RedirectResponse:
    response = RedirectResponse(f"/login?sso_error={quote(message[:300])}", status_code=302)
    response.delete_cookie(PENDING_COOKIE_NAME, path=PENDING_COOKIE_PATH)
    return response


@router.get("/status")
def sso_status():
    return {"enabled": settings.iam_enabled, "decisions_enabled": settings.iam_decisions_enabled}


@router.get("/login")
def sso_login(
    request: Request,
    organization: str | None = None,
    project: str | None = None,
    interactive: bool = False,
    db: Session = Depends(get_db),
):
    # A5: phiên đang lưu đã đúng tổ chức → bỏ qua vòng qua IAM, chỉ cập nhật dự án được mở
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if raw_refresh and not interactive:
        current = sso_service.find_session_by_local_refresh(db, hash_token(raw_refresh))
        if current is not None and (organization is None or organization == current.organization_id):
            if sso_service.is_guid(project):
                current.project_id = project
                db.commit()
            return RedirectResponse("/dashboard", status_code=302)

    try:
        start = sso_service.start_login(organization, project, interactive)
    except SsoLoginError as exc:
        return _error_redirect(str(exc))

    response = RedirectResponse(start.redirect_url, status_code=302)
    response.set_cookie(
        PENDING_COOKIE_NAME,
        start.pending_cookie,
        max_age=sso_service.PENDING_TTL_SECONDS,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",  # callback là điều hướng GET top-level từ IAM → cookie lax vẫn được gửi
        path=PENDING_COOKIE_PATH,
    )
    return response


@router.get("/callback")
def sso_callback(
    request: Request,
    state: str | None = None,
    code: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
    db: Session = Depends(get_db),
):
    pending = sso_service.read_pending(request.cookies.get(PENDING_COOKIE_NAME))
    if pending is None:
        return _error_redirect("Phiên đăng nhập SSO đã hết hạn hoặc bị chặn cookie, vui lòng thử lại")
    if not state or state != pending["state"]:
        return _error_redirect("state không khớp (có thể là yêu cầu giả mạo), vui lòng thử lại")

    if error:
        retry = sso_service.silent_retry_path(pending, error)
        if retry:
            response = RedirectResponse(retry, status_code=302)
            response.delete_cookie(PENDING_COOKIE_NAME, path=PENDING_COOKIE_PATH)
            return response
        return _error_redirect(f"IAM: {error}{' — ' + error_description if error_description else ''}")
    if not code:
        return _error_redirect("IAM không trả code")

    try:
        result = sso_service.complete_login(db, pending, code)
    except SsoLoginError as exc:
        db.rollback()
        log.warning("SSO callback thất bại: %s", exc)
        return _error_redirect(str(exc))

    # Thay phiên cũ (nếu có) trên trình duyệt này
    old_raw = request.cookies.get(REFRESH_COOKIE_NAME)
    if old_raw:
        auth_service.logout(db, old_raw)

    raw_refresh = auth_service.issue_sso_login(
        db,
        result.user,
        result.sso_session.id,
        request.headers.get("user-agent"),
        request.client.host if request.client else None,
    )
    response = RedirectResponse("/dashboard", status_code=302)
    _set_refresh_cookie(response, raw_refresh)
    response.delete_cookie(PENDING_COOKIE_NAME, path=PENDING_COOKIE_PATH)
    return response


@router.get("/context")
def sso_context(ctx: AuthContext = Depends(get_sso_context), db: Session = Depends(get_db)):
    return sso_service.get_context(db, ctx.sso_session_id)


class ProjectRequest(BaseModel):
    project_id: str | None = None


@router.post("/project")
def sso_set_project(payload: ProjectRequest, ctx: AuthContext = Depends(get_sso_context), db: Session = Depends(get_db)):
    sso_service.set_project(db, ctx.sso_session_id, payload.project_id or None)
    return sso_service.get_context(db, ctx.sso_session_id)


@router.get("/events")
def sso_events(ctx: AuthContext = Depends(get_sso_context), db: Session = Depends(get_db)):
    sso = sso_service.get_active_session(db, ctx.sso_session_id)
    return {"items": sso_service.recent_events(sso.organization_id)}
