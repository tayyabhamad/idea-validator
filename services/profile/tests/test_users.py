"""Users and profiles: argon2 hashes, unique email, a profile version that grows with every change."""

from __future__ import annotations

from fastapi.testclient import TestClient
from iv_profile import db
from iv_profile.models import User
from sqlalchemy import select
from sqlalchemy.orm import Session

EMAIL = "sana@example.com"
PASSWORD = "correct-horse-9"


def test_register_then_verify_returns_the_same_user(client: TestClient, user_id: str) -> None:
    response = client.post("/users/verify", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200
    assert response.json() == {"user_id": user_id, "email": EMAIL}


def test_email_is_matched_without_case_or_outer_spaces(client: TestClient, user_id: str) -> None:
    response = client.post("/users/verify", json={"email": "  Sana@Example.COM ", "password": PASSWORD})
    assert response.status_code == 200 and response.json()["user_id"] == user_id


def test_password_is_stored_as_an_argon2_hash_never_as_text(client: TestClient, user_id: str) -> None:
    with Session(db.engine()) as session:
        stored = session.scalar(select(User).where(User.id == user_id))
    assert stored is not None
    assert stored.password_hash.startswith("$argon2id$")
    assert PASSWORD not in stored.password_hash


def test_wrong_password_and_unknown_email_are_both_401(client: TestClient, user_id: str) -> None:
    wrong = client.post("/users/verify", json={"email": EMAIL, "password": "not-the-password"})
    unknown = client.post("/users/verify", json={"email": "nobody@example.com", "password": PASSWORD})
    assert wrong.status_code == 401 and unknown.status_code == 401
    assert wrong.json() == unknown.json()  # the reply does not say which of the two was wrong


def test_duplicate_email_is_refused_with_409(client: TestClient, user_id: str) -> None:
    again = client.post("/users", json={"email": "SANA@example.com", "password": "another-password-1"})
    assert again.status_code == 409
    assert again.json()["detail"] == "email already registered"


def test_bad_email_or_short_password_is_422(client: TestClient) -> None:
    assert client.post("/users", json={"email": "not-an-email", "password": PASSWORD}).status_code == 422
    assert client.post("/users", json={"email": EMAIL, "password": "short"}).status_code == 422


def test_new_user_gets_a_default_profile_at_version_1(client: TestClient, user_id: str) -> None:
    body = client.get(f"/profiles/{user_id}").json()
    assert body["user_id"] == user_id and body["version"] == 1
    assert (body["hours_per_week"], body["weeks_available"], body["team_size"], body["goal"]) == (10, 12, 1, "course_project")


def test_profile_version_grows_with_every_change_and_only_then(client: TestClient, user_id: str) -> None:
    edit = {"skills": ["python", "sql"], "hours_per_week": 8, "weeks_available": 10, "team_size": 2,
            "compute": "free_gpu", "goal": "portfolio", "interests": ["health"]}
    first = client.put(f"/profiles/{user_id}", json=edit)
    assert first.status_code == 200
    assert first.json()["version"] == 2 and first.json()["skills"] == ["python", "sql"]

    same = client.put(f"/profiles/{user_id}", json=edit)
    assert same.json()["version"] == 2  # nothing changed, so cached verdicts stay valid

    second = client.put(f"/profiles/{user_id}", json={**edit, "hours_per_week": 12})
    assert second.json()["version"] == 3
    assert client.get(f"/profiles/{user_id}").json()["version"] == 3


def test_profile_version_cannot_be_set_by_the_caller(client: TestClient, user_id: str) -> None:
    response = client.put(f"/profiles/{user_id}", json={"team_size": 3, "version": 40, "user_id": "someone-else"})
    assert response.json()["version"] == 2 and response.json()["user_id"] == user_id


def test_profile_is_validated_with_student_profile(client: TestClient, user_id: str) -> None:
    assert client.put(f"/profiles/{user_id}", json={"hours_per_week": 500}).status_code == 422
    assert client.put(f"/profiles/{user_id}", json={"goal": "world_domination"}).status_code == 422
    assert client.get(f"/profiles/{user_id}").json()["version"] == 1  # a refused edit changes nothing


def test_profile_of_an_unknown_user_is_404(client: TestClient) -> None:
    assert client.get("/profiles/u_missing").status_code == 404
    assert client.put("/profiles/u_missing", json={"team_size": 2}).status_code == 404


def test_a_partial_profile_edit_keeps_the_other_fields(client: TestClient, user_id: str) -> None:
    client.put(f"/profiles/{user_id}", json={"skills": ["python"], "goal": "startup", "team_size": 3})
    edited = client.put(f"/profiles/{user_id}", json={"hours_per_week": 6}).json()
    assert (edited["skills"], edited["goal"], edited["team_size"], edited["hours_per_week"]) == (["python"], "startup", 3, 6)
    assert edited["version"] == 3
