"""Thử quyền thật ở backend: mỗi thao tác hỏi IAM (POST /internal/v1/authorization/decisions) rồi mới trả dữ liệu.

- GET /access            BE hỏi IAM từng quyền của app → vai trò hiện tại + bảng được/không được
- GET /access/dashboard  thao tác cần demo-auth.dashboard.view
- GET /access/users      thao tác cần demo-auth.user.read
IAM từ chối → 403 kèm reasonCode; giao diện chỉ hiển thị kết quả, không tự quyết định.
"""

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import AuthContext, get_sso_context
from app.db.session import get_db
from app.model.entity.sso_session import SsoSession
from app.service import sso_service, user_service

router = APIRouter(prefix="/access", tags=["access"])

# (quyền, resource type, resource id, mô tả thao tác) — khớp catalog trong iam/demo-auth.json
ACTIONS = [
    (sso_service.PERMISSION_DASHBOARD_VIEW, "dashboard", "main", "Xem số liệu tổng quan"),
    (sso_service.PERMISSION_USER_READ, "user", "directory", "Xem danh sách người dùng"),
]

# Vai trò trên Portal (appRoles trong manifest) suy ra từ tập quyền IAM cho phép
ROLES = [
    ({sso_service.PERMISSION_DASHBOARD_VIEW, sso_service.PERMISSION_USER_READ}, "Quản trị"),
    ({sso_service.PERMISSION_DASHBOARD_VIEW}, "Xem"),
]


@router.get("")
def my_access(ctx: AuthContext = Depends(get_sso_context), db: Session = Depends(get_db)):
    sso = sso_service.get_active_session(db, ctx.sso_session_id)
    items, allowed = [], set()
    for permission, resource_type, resource_id, label in ACTIONS:
        result = sso_service.decide(db, ctx.sso_session_id, permission, resource_type, resource_id)
        ok = result.get("decision") == "allow"
        if ok:
            allowed.add(permission)
        items.append(
            {
                "permission": permission,
                "label": label,
                "allowed": ok,
                "reason": None if ok else (result.get("reasonCode") or "DENIED"),
            }
        )
    role = next((name for perms, name in ROLES if perms == allowed), None)
    if role is None:
        role = "Không có vai trò" if not allowed else "Tuỳ chỉnh"
    return {
        "organization": sso.organization_name,
        "project_id": sso.project_id,
        "role": role,
        "actions": items,
    }


@router.get("/dashboard")
def dashboard(ctx: AuthContext = Depends(get_sso_context), db: Session = Depends(get_db)):
    sso_service.require_decision(db, ctx.sso_session_id, *ACTIONS[0][:3])
    users = len(user_service.list_users(db))
    sessions = db.scalar(select(func.count()).select_from(SsoSession).where(SsoSession.ended_at.is_(None)))
    return {
        "message": "IAM cho phép demo-auth.dashboard.view",
        "data": {"Người dùng đã đăng nhập app": users, "Phiên SSO đang mở": sessions},
    }


@router.get("/users")
def users(ctx: AuthContext = Depends(get_sso_context), db: Session = Depends(get_db)):
    sso_service.require_decision(db, ctx.sso_session_id, *ACTIONS[1][:3])
    names = [u.full_name for u in user_service.list_users(db)]
    return {
        "message": "IAM cho phép demo-auth.user.read",
        "data": {"Số người dùng": len(names), "Danh sách": ", ".join(names)},
    }
