from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    ENV: str = "development"
    APP_NAME: str = "Demo Auth API"
    CORS_ORIGIN: str = "http://localhost:5173"
    FE_BASE_URL: str = "http://localhost:5173"

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGIN.split(",") if origin.strip()]

    DATABASE_URL: str

    JWT_ACCESS_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    OTP_TTL_MINUTES: int = 10
    RESET_TOKEN_TTL_MINUTES: int = 30
    OTP_MAX_ATTEMPTS: int = 5

    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASS: str = ""
    SMTP_FROM_NAME: str = "Demo App"

    # ── Hicas IAM (SSO) ── để trống IAM_ISSUER / client web = tắt SSO, app vẫn chạy đăng nhập email như cũ.
    IAM_ISSUER: str = ""  # vd https://id.lakehouse-stg.hawee.com.vn
    IAM_WEB_CLIENT_ID: str = ""  # client "web" (confidential) — BFF đăng nhập người dùng
    IAM_WEB_CLIENT_SECRET: str = ""
    IAM_API_SCOPE: str = "demo-auth"  # scope API của sản phẩm (manifest apiResources[0].scopes)
    IAM_API_AUDIENCE: str = "demo-auth-api"  # audience API (manifest apiResources[0].audience)
    IAM_SERVICE_CLIENT_ID: str = ""  # client "machine" decisionCaller — hỏi quyền /internal/v1
    IAM_SERVICE_CLIENT_SECRET: str = ""
    IAM_HTTP_TIMEOUT_SECONDS: float = 10.0

    @property
    def iam_enabled(self) -> bool:
        return bool(self.IAM_ISSUER and self.IAM_WEB_CLIENT_ID and self.IAM_WEB_CLIENT_SECRET)

    @property
    def iam_decisions_enabled(self) -> bool:
        return self.iam_enabled and bool(self.IAM_SERVICE_CLIENT_ID and self.IAM_SERVICE_CLIENT_SECRET)

    @property
    def iam_redirect_uri(self) -> str:
        # Phải khớp CHÍNH XÁC redirectUris đã khai trong manifest (clients[].environments.<env>)
        return f"{self.FE_BASE_URL.rstrip('/')}/auth/sso/callback"

    @property
    def iam_post_logout_redirect_uri(self) -> str:
        return f"{self.FE_BASE_URL.rstrip('/')}/login"

    @property
    def is_production(self) -> bool:
        return self.ENV == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
