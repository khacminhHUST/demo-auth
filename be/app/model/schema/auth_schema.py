import uuid
from datetime import datetime

from pydantic import BaseModel


class UserResponse(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str | None
    auth_source: str  # "iam" (Hicas SSO); "local" chỉ còn ở bản ghi cũ
    created_at: datetime

    class Config:
        from_attributes = True


class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class MessageResponse(BaseModel):
    message: str


class LogoutResponse(MessageResponse):
    # Có giá trị khi đăng xuất toàn bộ SSO: trình duyệt phải chuyển tới URL này (/connect/logout của IAM)
    logout_url: str | None = None
