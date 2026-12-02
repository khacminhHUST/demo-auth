import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr


class UserListItem(BaseModel):
    id: uuid.UUID
    full_name: str
    email: EmailStr | None
    auth_source: str = "local"
    created_at: datetime

    class Config:
        from_attributes = True
