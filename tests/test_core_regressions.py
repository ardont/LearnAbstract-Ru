import os
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.core_service import main
from services.core_service.db.database import init_db
from services.core_service.fsm import get_or_create_user, register_quiz, verify_quiz_answer
from services.core_service.student_ui import render_student_portal


@pytest.mark.asyncio
async def test_invalid_quiz_option_preserves_active_quiz():
    await init_db()
    user_id = f"test_invalid_option_{uuid.uuid4().hex}"
    quiz_id = str(uuid.uuid4())
    await get_or_create_user(user_id)
    await register_quiz(
        max_user_id=user_id,
        quiz_id=quiz_id,
        topic="Алгебра",
        question="Выбери ответ",
        options=["А", "Б", "В"],
        correct_option_index=1,
    )

    for invalid_option in (-1, 3):
        result = await verify_quiz_answer(user_id, quiz_id, invalid_option)
        assert result == {"status": "invalid_option", "is_correct": False}
        user = await get_or_create_user(user_id)
        assert user["current_quiz_id"] == quiz_id
        assert user["state"] == "QUIZ_ACTIVE"

    valid_result = await verify_quiz_answer(user_id, quiz_id, 1)
    assert valid_result["status"] == "ok"
    assert valid_result["is_correct"] is True


def test_student_quiz_ui_matches_ok_is_correct_contract():
    html = render_student_portal()
    start = html.index("async function submitQuizAnswer")
    end = html.index("function formatExplanation", start)
    quiz_js = html[start:end]

    assert "res.status === 'ok' && res.is_correct === true" in quiz_js
    assert "res.status === 'ok' && res.is_correct === false" in quiz_js
    assert "res.status === 'correct'" not in quiz_js
    assert "res.status === 'wrong'" not in quiz_js
    assert "res.message || 'Тест уже сдан.'" in quiz_js


@pytest.mark.asyncio
async def test_reindex_does_not_fallback_to_other_subject(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    textbooks_dir = tmp_path / "data" / "textbooks"
    textbooks_dir.mkdir(parents=True)
    (textbooks_dir / "algebra.pdf").write_bytes(b"%PDF-test")
    ingest = Mock(return_value=1)
    monkeypatch.setattr(main, "ingest_textbook", ingest)

    result = await main.reindex_textbook(main.TextbookActionRequest(subject="physics"))

    assert result["status"] == "error"
    assert "physics" in result["message"]
    ingest.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("subject", ["algebra", "physics", "cs", "biology"])
async def test_reindex_accepts_supported_subjects(tmp_path, monkeypatch, subject):
    monkeypatch.chdir(tmp_path)
    textbooks_dir = tmp_path / "data" / "textbooks"
    textbooks_dir.mkdir(parents=True)
    (textbooks_dir / f"{subject}.pdf").write_bytes(b"%PDF-test")
    ingest = Mock(return_value=2)
    monkeypatch.setattr(main, "ingest_textbook", ingest)

    result = await main.reindex_textbook(main.TextbookActionRequest(subject=subject))

    assert result["status"] == "ok"
    assert result["subject"] == subject
    ingest.assert_called_once()
    args, kwargs = ingest.call_args
    assert os.path.abspath(args[0]) == str(textbooks_dir / f"{subject}.pdf")
    assert kwargs == {"subject": subject, "vector_db_dir": "./data/vector_db"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "subject",
    ["../algebra", "/tmp/algebra", "..\\algebra", "algebra\\physics", "C:\\tmp\\algebra"],
)
async def test_reindex_and_delete_reject_unsafe_subjects(tmp_path, monkeypatch, subject):
    monkeypatch.chdir(tmp_path)
    ingest = Mock()
    rmtree = Mock()
    monkeypatch.setattr(main, "ingest_textbook", ingest)
    monkeypatch.setattr(main.shutil, "rmtree", rmtree)
    request = main.TextbookActionRequest(subject=subject)

    for endpoint in (main.reindex_textbook, main.delete_textbook):
        with pytest.raises(HTTPException) as exc_info:
            await endpoint(request)
        assert exc_info.value.status_code == 400

    ingest.assert_not_called()
    rmtree.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "subject",
    ["../algebra", "/tmp/algebra", "..\\algebra", "algebra\\physics", "C:\\tmp\\algebra"],
)
async def test_upload_rejects_unsafe_subject_before_reading(tmp_path, monkeypatch, subject):
    monkeypatch.chdir(tmp_path)
    ingest = Mock()
    monkeypatch.setattr(main, "ingest_textbook", ingest)
    upload = SimpleNamespace(filename="algebra.pdf", read=AsyncMock(return_value=b"%PDF-test"))

    with pytest.raises(HTTPException) as exc_info:
        await main.upload_textbook(file=upload, subject=subject)

    assert exc_info.value.status_code == 400
    upload.read.assert_not_awaited()
    ingest.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "filename",
    [
        "../algebra.pdf",
        "/tmp/algebra.pdf",
        "..\\algebra.pdf",
        "folder/algebra.pdf",
        "folder\\algebra.pdf",
        "C:\\tmp\\algebra.pdf",
        "algebra..pdf",
    ],
)
async def test_upload_rejects_unsafe_filename_before_reading(tmp_path, monkeypatch, filename):
    monkeypatch.chdir(tmp_path)
    ingest = Mock()
    monkeypatch.setattr(main, "ingest_textbook", ingest)
    upload = SimpleNamespace(filename=filename, read=AsyncMock(return_value=b"%PDF-test"))

    with pytest.raises(HTTPException) as exc_info:
        await main.upload_textbook(file=upload, subject="algebra")

    assert exc_info.value.status_code == 400
    upload.read.assert_not_awaited()
    ingest.assert_not_called()


@pytest.mark.asyncio
async def test_upload_accepts_safe_pdf_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    ingest = Mock(return_value=2)
    monkeypatch.setattr(main, "ingest_textbook", ingest)
    upload = SimpleNamespace(filename="algebra.pdf", read=AsyncMock(return_value=b"%PDF-test"))

    result = await main.upload_textbook(file=upload, subject="algebra")

    assert result["status"] == "ok"
    assert result["filename"] == "algebra.pdf"
    assert (tmp_path / "data" / "textbooks" / "algebra.pdf").read_bytes() == b"%PDF-test"
    ingest.assert_called_once()
