"""Portal integration checks with independent cookies and a temporary SQLite database."""

import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.core_service import books, main
from services.core_service.db import database
from services.core_service.rate_limiter import _memory_windows


@pytest.fixture
def portal(tmp_path, monkeypatch):
    address = f"sqlite+aiosqlite:///{tmp_path.as_posix()}/portal.db"
    monkeypatch.setattr(database, "POSTGRES_URL", address)
    monkeypatch.setattr(database, "SQLITE_URL", address)
    monkeypatch.setattr(database, "active_engine", None)
    monkeypatch.setattr(database, "active_session_maker", None)
    monkeypatch.setattr(books, "PRIVATE", tmp_path / "library")
    monkeypatch.setattr(books, "BOOK_INDEX", tmp_path / "missing.sqlite")
    monkeypatch.setattr("services.core_service.rate_limiter._redis_checked", True)
    _memory_windows.clear()
    client = TestClient(main.app)
    assert client.get("/api/cabinet").status_code == 200
    return client


def register(client, name):
    data = dict(login=name, password=secrets.token_urlsafe(16))
    assert client.post("/api/cabinet/auth/register", json=data).status_code == 200
    return data


def lesson(client, profile="me", key="quadratic_trajectory", **extra):
    r = books.READINGS[key]
    payload = dict(
        profile=profile,
        grade=8,
        hobby="Футбол",
        subject=r["subject"],
        mode="offline",
        text=r["question"],
        reading=key,
    )
    payload.update(extra)
    return client.post("/api/cabinet/lesson", json=payload)


def test_landing_pages(portal):
    for path in ["/", "/library", "/demo", "/student", "/class-demo", "/ui/design.css"]:
        assert portal.get(path, follow_redirects=False).status_code == 200
    for path in ["/teacher", "/api/teacher/overview", "/api/teacher/export_csv"]:
        assert portal.get(path).status_code == 401
    assert (
        portal.get(
            "/api/teacher/overview", auth=(main.TEACHER_USER, main.TEACHER_PASSWORD)
        ).json()
        == []
    )


def test_teacher_signin_roster_and_onboarding(portal):
    teacher = dict(login=main.TEACHER_USER, password=main.TEACHER_PASSWORD)
    auth = "/api/cabinet/auth/"
    roster = "/api/teacher/overview"
    setup = "/api/cabinet/me/onboarding"
    plan = dict(grade=6, hobby="Музыка", subject="physics")
    assert portal.post(setup, json=plan).status_code == 401
    assert portal.post(auth + "register", json=teacher).status_code == 409
    wrong = {**teacher, "password": "wrong-password"}
    assert portal.post(auth + "login", json=wrong).status_code == 401
    pupil = register(portal, "ученик")
    assert portal.get(roster).status_code == 401
    assert portal.post("/api/teacher/students", json={**pupil, "grade": 9}).status_code == 401
    assert portal.post(auth + "login", json=teacher).json()["role"] == "teacher"
    assert [r["name"] for r in portal.get(roster).json()] == ["ученик"]
    assert portal.get("/teacher").status_code == 200
    assert portal.get("/api/teacher/export_csv").status_code == 200
    assert portal.get("/api/cabinet").json()["login"] == pupil["login"]
    created = dict(login="Ученик_2", password=secrets.token_urlsafe(16), grade=9)
    assert portal.post("/api/teacher/students", json=created).status_code == 201
    assert portal.post("/api/teacher/students", json=created).status_code == 409
    rows = portal.get(roster).json()
    assert [r["name"] for r in rows] == ["ученик", "ученик_2"]
    assert rows[-1]["grade"] == 9 and rows[-1]["activity"] == []
    student = TestClient(main.app)
    assert student.post(auth + "login", json=created).status_code == 200
    history = "/api/cabinet/me/history"
    assert student.get(history).json()["onboarding"]
    assert student.post(setup, json={**plan, "grade": 12}).status_code == 422
    assert student.post(setup, json=plan).status_code == 200
    student.post("/api/cabinet/logout")
    student.post(auth + "login", json=created)
    saved = student.get(history).json()
    assert not saved["onboarding"] and all(saved[k] == v for k, v in plan.items())
    assert portal.get(roster).json()[-1]["interest"] == "Музыка"
    assert portal.get(history).json()["onboarding"]
    old = portal.cookies.get("learn_teacher")
    portal.post("/api/teacher/logout")
    portal.cookies.set("learn_teacher", old)
    assert portal.get(roster).status_code == 401
    assert portal.get("/api/cabinet").json()["login"] == pupil["login"]


def test_private_history_quiz_and_sessions(portal):
    assert lesson(portal).status_code == 401
    account = register(portal, "первый")
    d = lesson(portal).json()
    assert d["academic"][0]["url"].endswith("page=1131")
    assert len(d["guide"]["steps"]) == 3
    path = "/api/cabinet/me/answer/" + d["quiz"]["id"] + "/1"
    other = TestClient(main.app)
    register(other, "второй")
    assert other.get("/api/cabinet/me/history").json()["items"] == []
    assert other.post(path, json={}).json()["status"] == "stale"
    assert portal.post(path, json={}).json()["is_correct"]
    assert portal.post(path, json={}).json()["status"] == "stale"
    portal.post("/api/cabinet/logout")
    assert portal.get("/api/cabinet/me/history").status_code == 401
    assert (
        portal.post(
            "/api/cabinet/auth/login", json=dict(account, password="invalid-pass")
        ).status_code
        == 401
    )
    assert portal.post("/api/cabinet/auth/login", json=account).status_code == 200
    before = portal.get("/api/cabinet/me/history").json()
    assert before["correct"] == before["total"] == 1
    assert "сложнее" in lesson(portal).json()["style"]
    assert portal.delete("/api/cabinet/me/history").status_code == 200
    after = portal.get("/api/cabinet/me/history").json()
    assert after["items"] == [] and after["total"] == 1


def test_demo_isolation(portal):
    d = lesson(portal, "aya", "pythagorean_distance").json()
    assert d["academic"][0]["url"].endswith("page=353")
    assert portal.get("/api/cabinet/leo/history").json()["items"] == []
    assert portal.get("/api/cabinet/demo/overview").json()[0]["quizzes"] == []
    other = TestClient(main.app)
    other.get("/api/cabinet")
    assert other.get("/api/cabinet/demo/overview").json() == []
    assert other.get("/api/cabinet/aya/history").json()["items"] == []
    assert (
        portal.post(f"/api/cabinet/aya/answer/{d['quiz']['id']}/1").json()["is_correct"]
        is False
    )
    assert "проще" in lesson(portal, "aya", "pythagorean_distance").json()["style"]


def test_pdf_access_and_lifecycle(portal):
    register(portal, "reader")
    path = "/api/cabinet/me/books"
    file = Path(__file__).parent / "fixtures/sample_textbook.pdf"
    data = dict(subject="algebra")
    assert (
        portal.post(path, files={"file": ("a.pdf", b"bad")}, data=data).status_code
        == 422
    )
    book = portal.post(
        path, files={"file": ("book.pdf", file.read_bytes())}, data=data
    ).json()[0]
    key = book["id"]
    result = lesson(portal, book=key, reading=None).json()
    ref = result["academic"][0]
    assert "book.pdf" in ref["title"] and "#page=" in ref["url"]
    other = TestClient(main.app)
    register(other, "second-reader")
    assert other.get(ref["url"]).status_code == 404
    assert other.post(path + "/" + key + "/delete").status_code == 404
    assert lesson(other, book=key, reading=None).status_code == 404
    assert portal.get(ref["url"]).content == file.read_bytes()
    assert portal.post(path + "/" + key + "/reindex").status_code == 200
    assert portal.post(path + "/" + key + "/delete").json() == []
    assert portal.get(ref["url"]).status_code == 404


def test_reject_foreign_identity(portal):
    uid = "web-" + "a" * 32
    assert portal.get("/api/user/profile/" + uid).status_code == 403
    assert (
        portal.post(
            "/api/student/ask", json={"user_id": uid, "text": "Дроби"}
        ).status_code
        == 403
    )
    assert portal.post("/api/student/ask", json={"subject": "../"}).status_code == 400
