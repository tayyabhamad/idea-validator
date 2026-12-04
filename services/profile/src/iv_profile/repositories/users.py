"""SQL for users and profiles."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Profile, User


class UserRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, user_id: str) -> User | None:
        return self.session.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        return self.session.scalar(select(User).where(User.email == email))

    def add(self, user: User) -> User:
        self.session.add(user)
        self.session.flush()
        return user


class ProfileRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, user_id: str, lock: bool = False) -> Profile | None:
        """`lock` holds the row until the transaction ends, so two edits cannot share a version number."""
        return self.session.get(Profile, user_id, with_for_update=lock)

    def save(self, profile: Profile) -> Profile:
        self.session.add(profile)
        self.session.flush()
        return profile
