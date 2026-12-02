from sqlalchemy import text

from app.db.session import Base, engine
# import để SQLAlchemy biết các bảng cần tạo
from app.model.entity import refresh_token, sso_session, user  # noqa: F401

# create_all không sửa bảng đã có — các câu dưới đây nâng cấp DB cũ cho tính năng SSO (chạy lại nhiều lần an toàn).
_MIGRATIONS = [
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS iam_sub VARCHAR(64)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_iam_sub ON users (iam_sub)",
    "ALTER TABLE users ALTER COLUMN email DROP NOT NULL",
    # Bỏ đăng nhập email/mật khẩu: email không còn là khoá → bỏ ràng buộc duy nhất (index thường cùng tên)
    "DROP INDEX IF EXISTS ix_users_email",
    "CREATE INDEX IF NOT EXISTS ix_users_email ON users (email)",
    "ALTER TABLE users ALTER COLUMN password_hash DROP NOT NULL",
    "ALTER TABLE refresh_tokens ADD COLUMN IF NOT EXISTS sso_session_id UUID "
    "REFERENCES sso_sessions(id) ON DELETE SET NULL",
]


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        for statement in _MIGRATIONS:
            conn.execute(text(statement))
