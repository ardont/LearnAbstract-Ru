from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import services.core_service.main as core_main
import services.ml_service.llm_client as llm_client
import services.ml_service.main as ml_main
from tests.test_kafka_regressions import make_event, make_kafka_mocks
from tests.test_llm_structural_grounding import llm_environment


@pytest.mark.asyncio
async def test_llm_response_contains_pdf_sources_and_real_rag_usage(llm_environment):
    llm_environment["text"] = "Мяч летит по параболе, а дискриминант показывает число корней."
    result = await llm_client.generate_explanation(
        "Квадратные уравнения", "Футбол", 7, "algebra"
    )
    assert result["answer_used_rag"] is True
    assert result["rag_sources"] == [{
        "id": "algebra_p2_c1",
        "source": "algebra.pdf",
        "page_number": 2,
        "score": 4.2,
    }]


@pytest.mark.asyncio
async def test_fallback_does_not_claim_rag_was_used(llm_environment):
    llm_environment["status_code"] = 500
    result = await llm_client.generate_explanation(
        "Квадратные уравнения", "Футбол", 7, "algebra"
    )
    assert result["source"] == "fallback_catalog"
    assert result["rag_hits"] == 1
    assert result["answer_used_rag"] is False
    assert result["rag_sources"][0]["page_number"] == 2


class FakeMLResponse:
    status_code = 200

    def json(self):
        return {
            "text": "Безопасный ответ",
            "source": "fallback_catalog",
            "quiz": None,
            "rag_chunks": ["Фрагмент"],
            "rag_hits": 1,
            "rag_sources": [{"source": "algebra.pdf", "page_number": 7}],
            "answer_used_rag": False,
            "rag_subject": "algebra",
            "structural_bridge": {"mechanic_ids": ["football_ball_flight"]},
        }


class FakeCoreMLClient:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, *args, **kwargs):
        return FakeMLResponse()


@pytest.mark.asyncio
async def test_core_preserves_structural_metadata_and_does_not_mark_fallback_as_rag(monkeypatch):
    monkeypatch.setattr(core_main, "check_rate_limit", AsyncMock(return_value=(False, 0)))
    monkeypatch.setattr(core_main, "get_or_create_user", AsyncMock(return_value={"is_guest": False}))
    monkeypatch.setattr(core_main, "set_interest", AsyncMock())
    monkeypatch.setattr(core_main, "record_explanation", MagicMock())
    monkeypatch.setattr(core_main.httpx, "AsyncClient", lambda timeout: FakeCoreMLClient())

    @asynccontextmanager
    async def fake_session():
        yield SimpleNamespace(add=MagicMock())

    monkeypatch.setattr(core_main, "get_db_session", fake_session)
    request = core_main.StudentAskRequest(
        user_id="contract_user", topic="Квадратные уравнения", interest="Футбол", grade=7
    )
    result = await core_main.student_ask(request)

    assert result["rag_used"] is False
    assert result["rag_hits"] == 1
    assert result["rag_sources"][0]["page_number"] == 7
    assert result["structural_bridge"]["mechanic_ids"] == ["football_ball_flight"]


@pytest.mark.asyncio
async def test_kafka_ready_preserves_structural_and_rag_metadata():
    event = make_event()
    consumer, producer = make_kafka_mocks(event)
    generated = {
        "text": "Ответ",
        "source": "llm_with_rag",
        "latency_ms": 12,
        "quiz": None,
        "structural_bridge": {"mechanic_ids": ["football_diagonal_pass"]},
        "rag_sources": [{"source": "algebra.pdf", "page_number": 3}],
        "answer_used_rag": True,
    }
    ml_main.is_running = True
    try:
        with patch.object(ml_main, "AIOKafkaConsumer", return_value=consumer), \
                patch.object(ml_main, "AIOKafkaProducer", return_value=producer), \
                patch.object(ml_main, "generate_explanation", new=AsyncMock(return_value=generated)):
            await ml_main.kafka_worker()
    finally:
        ml_main.is_running = True

    payload = producer.send_and_wait.await_args.args[1]["payload"]
    assert payload["structural_bridge"] == generated["structural_bridge"]
    assert payload["rag_sources"] == generated["rag_sources"]
    assert payload["answer_used_rag"] is True
    consumer.commit.assert_awaited_once()
