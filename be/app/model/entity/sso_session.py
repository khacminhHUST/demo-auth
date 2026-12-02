import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class SsoSession(Base):
    """Phiên đăng nhập Hicas IAM do backend (BFF) giữ. Token IAM không bao giờ xuống trình duyệt:
    refresh/access/id token được mã hoá (Fernet) trước khi lưu."""

    __tablename__ = "sso_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    iam_sub: Mapped[str] = mapped_column(String(64), nullable=False)
    iam_sid: Mapped[str | None] = mapped_column(String(128), nullable=True)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    organization_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    membership_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Dự án hiện tại: chỉ là thông tin điều hướng (từ launch URL), quyền luôn hỏi lại IAM
    project_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    refresh_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    access_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    access_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    id_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Claims đã kiểm tra (JSON) — để hiển thị trên trang test, không dùng để phân quyền
    access_claims_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    id_claims_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    end_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
