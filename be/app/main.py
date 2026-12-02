from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth_api, password_api, sso_api, user_api
from app.config import settings
from app.db.bootstrap import init_db
from app.service.cleanup_service import cleanup_expired_refresh_tokens
from app.service.sso_service import poll_context_events

app = FastAPI(title=settings.APP_NAME)
scheduler = BackgroundScheduler()

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(sso_api.router)  # trước auth_api cho rõ ràng; prefix /auth/sso
app.include_router(auth_api.router)
app.include_router(password_api.router)
app.include_router(user_api.router)


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    cleanup_expired_refresh_tokens()
    scheduler.add_job(cleanup_expired_refresh_tokens, "interval", hours=24, id="cleanup_refresh_tokens")
    if settings.iam_decisions_enabled:
        # A7.3: đọc feed authorization.context.changed để giao diện biết khi nào đọc lại snapshot
        scheduler.add_job(poll_context_events, "interval", seconds=15, id="iam_context_events", max_instances=1)
    scheduler.start()


@app.on_event("shutdown")
def on_shutdown() -> None:
    scheduler.shutdown(wait=False)


@app.get("/health")
def health():
    return {"status": "ok"}
