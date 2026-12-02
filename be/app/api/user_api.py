import asyncio

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.deps import AuthContext, get_auth_context, get_auth_context_from_query_token
from app.db.session import get_db
from app.model.schema.user_schema import UserListItem
from app.service import realtime_service, sso_service, user_service

router = APIRouter(prefix="/users", tags=["users"])


def _authorize(ctx: AuthContext, db: Session) -> None:
    # Hỏi IAM ngay lúc thao tác (A7.1), không dựa vào token hay cache
    if ctx.sso_session_id is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Vui lòng đăng nhập bằng Hicas IAM")
    sso_service.require_decision(db, ctx.sso_session_id, sso_service.PERMISSION_USER_READ, "user", "directory")


@router.get("", response_model=list[UserListItem])
def list_users(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _authorize(ctx, db)
    return [UserListItem.model_validate(u) for u in user_service.list_users(db)]


@router.get("/stream")
async def stream_users(
    ctx: AuthContext = Depends(get_auth_context_from_query_token),
    db: Session = Depends(get_db),
):
    await run_in_threadpool(_authorize, ctx, db)
    db.close()  # trả connection về pool — stream SSE có thể mở hàng giờ
    queue = await realtime_service.subscribe_new_user()

    async def event_generator():
        try:
            yield ": connected\n\n"
            while True:
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=25)
                    yield f"data: {payload}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"  # keepalive để tránh proxy đóng connection
        finally:
            await realtime_service.close_listener(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
