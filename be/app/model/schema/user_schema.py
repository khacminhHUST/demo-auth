import uuid
from datetime import datetime

from pydantic import BaseModel


class UserListItem(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str | None
    auth_source: str = "local"
    created_at: datetime

    class Config:
        from_attributes = True
