from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.model.entity.user import User


def list_users(db: Session) -> list[User]:
    # Chỉ người dùng Hicas IAM (bản ghi email/mật khẩu cũ không còn đăng nhập được)
    return db.query(User).filter(User.iam_sub.isnot(None)).order_by(desc(User.created_at)).all()
