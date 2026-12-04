"""Rules for users and profiles: unique email, argon2 hashes, a profile version that grows with every change."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ivcommon.schemas import StudentProfile

from ..errors import Conflict, Invalid, NotFound, Unauthorized
from ..models import Profile, User
from ..repositories.users import ProfileRepository, UserRepository
from .ids import new_id

_hasher = PasswordHasher()  # argon2id with the library's recommended parameters
PROFILE_FIELDS = ("skills", "hours_per_week", "weeks_available", "team_size", "compute", "goal", "interests")


@lru_cache(maxsize=1)
def _decoy_hash() -> str:
    """Checked when the email is unknown, so a wrong email costs the same time as a wrong password."""
    return _hasher.hash("decoy-password-for-unknown-emails")


def _matches(stored_hash: str, password: str) -> bool:
    try:
        return bool(_hasher.verify(stored_hash, password))
    except (VerificationError, InvalidHashError):
        return False


def to_student_profile(row: Profile) -> StudentProfile:
    return StudentProfile(
        user_id=row.user_id, skills=list(row.skills), hours_per_week=row.hours_per_week,
        weeks_available=row.weeks_available, team_size=row.team_size, compute=row.compute,  # type: ignore[arg-type]
        goal=row.goal, interests=list(row.interests), version=row.version,  # type: ignore[arg-type]
    )


def default_profile_row(user_id: str) -> Profile:
    defaults = StudentProfile(user_id=user_id)
    return Profile(user_id=user_id, version=1, **{name: getattr(defaults, name) for name in PROFILE_FIELDS})


class UserService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.profiles = ProfileRepository(session)

    def register(self, email: str, password: str) -> User:
        if self.users.get_by_email(email) is not None:
            raise Conflict("email already registered")
        user = User(id=new_id("u"), email=email, password_hash=_hasher.hash(password))
        try:
            self.users.add(user)
            self.profiles.save(default_profile_row(user.id))
            self.session.commit()
        except IntegrityError as exc:  # two registrations of one email at the same moment
            self.session.rollback()
            raise Conflict("email already registered") from exc
        return user

    def verify(self, email: str, password: str) -> User:
        user = self.users.get_by_email(email)
        if user is None:
            _matches(_decoy_hash(), password)
            raise Unauthorized("wrong email or password")
        if not _matches(user.password_hash, password):
            raise Unauthorized("wrong email or password")
        return user


class ProfileService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.profiles = ProfileRepository(session)

    def _row(self, user_id: str, lock: bool = False) -> Profile:
        if self.users.get(user_id) is None:
            raise NotFound("user not found")
        row = self.profiles.get(user_id, lock=lock)
        if row is None:
            row = self.profiles.save(default_profile_row(user_id))
            self.session.commit()
        return row

    def get(self, user_id: str) -> StudentProfile:
        return to_student_profile(self._row(user_id))

    def current_version(self, user_id: str) -> int:
        return self._row(user_id).version

    def update(self, user_id: str, data: dict[str, Any]) -> StudentProfile:
        """Validate with `StudentProfile`, then store. The version grows by one whenever a field changed.

        Fields that are not sent keep their stored value, so a partial edit never resets the rest.
        """
        row = self._row(user_id, lock=True)
        stored = to_student_profile(row).model_dump()
        try:
            wanted = StudentProfile.model_validate({**stored, **data, "user_id": user_id, "version": row.version})
        except ValidationError as exc:
            raise Invalid(_first_error(exc)) from exc
        changed = [name for name in PROFILE_FIELDS if getattr(row, name) != getattr(wanted, name)]
        if changed:
            for name in changed:
                setattr(row, name, getattr(wanted, name))
            row.version += 1
            self.profiles.save(row)
            self.session.commit()
        return to_student_profile(row)


def _first_error(exc: ValidationError) -> str:
    error = exc.errors()[0]
    where = ".".join(str(part) for part in error["loc"])
    return f"{where}: {error['msg']}" if where else str(error["msg"])
