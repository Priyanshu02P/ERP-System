from datetime import datetime
from typing import List, Optional

from sqlalchemy.orm import Session

from app.iam.models import ApiKey, Sandbox, User, UserRole, UserSession
from app.shared.base_repository import BaseRepository


class UserRepository(BaseRepository[User]):
    def __init__(self, db: Session):
        super().__init__(User, db)

    def get_by_username(self, username: str) -> Optional[User]:
        return self.db.query(User).filter(User.username == username.lower()).first()

    def count_active_admins(self) -> int:
        return (
            self.db.query(User)
            .join(UserRole, UserRole.user_id == User.id)
            .filter(User.is_active.is_(True), UserRole.role == "ADMIN")
            .distinct()
            .count()
        )


class SessionRepository(BaseRepository[UserSession]):
    def __init__(self, db: Session):
        super().__init__(UserSession, db)

    def get_by_token_hash(self, token_hash: str) -> Optional[UserSession]:
        return self.db.query(UserSession).filter(UserSession.token_hash == token_hash).first()

    def list_active(self, limit: int = 200) -> List[UserSession]:
        return (
            self.db.query(UserSession)
            .filter(UserSession.revoked_at.is_(None))
            .order_by(UserSession.last_seen_at.desc())
            .limit(limit)
            .all()
        )

    def revoke_all_for_user(self, user_id: int, revoked_at: datetime, exclude_session_id: Optional[int] = None) -> int:
        q = self.db.query(UserSession).filter(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        )
        if exclude_session_id is not None:
            q = q.filter(UserSession.id != exclude_session_id)
        count = q.update({"revoked_at": revoked_at}, synchronize_session="fetch")
        self.db.commit()
        return count


class ApiKeyRepository(BaseRepository[ApiKey]):
    def __init__(self, db: Session):
        super().__init__(ApiKey, db)

    def get_by_name(self, name: str) -> Optional[ApiKey]:
        return self.db.query(ApiKey).filter(ApiKey.name == name).first()

    def get_by_key_hash(self, key_hash: str) -> Optional[ApiKey]:
        return self.db.query(ApiKey).filter(ApiKey.key_hash == key_hash).first()


class SandboxRepository(BaseRepository[Sandbox]):
    def __init__(self, db: Session):
        super().__init__(Sandbox, db)

    def get_active_for_user(self, user_id: int) -> Optional[Sandbox]:
        return (
            self.db.query(Sandbox)
            .filter(Sandbox.user_id == user_id, Sandbox.status == "ACTIVE")
            .order_by(Sandbox.id.desc())
            .first()
        )

    def count_active(self) -> int:
        return self.db.query(Sandbox).filter(Sandbox.status == "ACTIVE").count()

    def list_active(self) -> List[Sandbox]:
        return self.db.query(Sandbox).filter(Sandbox.status == "ACTIVE").all()
