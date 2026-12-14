import httpx
import pytest

import services.ml_service.llm_client as llm_client


class FakeResponse:
    def __init__(self, status_code=200, text=""):
        self.status_code = status_code
        self._text = text

    def json(self):
        return {"choices": [{"message": {"content": self._text}}]}


class FakeAsyncClient:
    def __init__(self, owner):
        self.owner = owner

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url, headers, json):
        self.owner["calls"].append({"url": url, "headers": headers, "json": json})
        if self.owner.get("error"):
            raise self.owner["error"]
        return FakeResponse(self.owner.get("status_code", 200), self.owner.get("text", ""))


@pytest.fixture
def llm_environment(monkeypatch):
    owner = {"calls": []}
    monkeypatch.setattr(llm_client, "DEMO_MODE", False)
    monkeypatch.setattr(llm_client, "LLM_API_KEY", "test-key")
    monkeypatch.setattr(llm_client, "LLM_BASE_URL", "http://llm.test/v1")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", lambda timeout: FakeAsyncClient(owner))
    monkeypatch.setattr(llm_client.rag_engine, "has_subject", lambda subject: True)
    monkeypatch.setattr(
        llm_client.rag_engine,
        "retrieve_records",
        lambda query, subject, k: [{
            "id": "algebra_p2_c1",
            "text": "Дискриминант квадратного уравнения: D = b² − 4ac.",
            "source": "algebra.pdf",
            "page_number": 2,
            "score": 4.2,
        }],
    )
    return owner


@pytest.mark.asyncio
async def test_llm_receives_mechanics_and_rag_in_one_call(llm_environment):
    llm_environment["text"] = "Мяч летит по параболе, а дискриминант определяет число пересечений."
    result = await llm_client.generate_explanation(
        "Квадратные уравнения", "Футбол", 7, "algebra"
    )

    assert result["source"] == "llm_with_rag"
    assert result["rag_hits"] == 1
    assert result["structural_bridge"]["mechanic_ids"] == ["football_ball_flight"]
    assert len(llm_environment["calls"]) == 1

    payload = llm_environment["calls"][0]["json"]
    assert payload["temperature"] == 0.2
    assert "АКАДЕМИЧЕСКИЙ КОНТЕКСТ ИЗ УЧЕБНИКА" in payload["messages"][1]["content"]
    assert "СТРУКТУРНЫЙ МОСТ" in payload["messages"][1]["content"]
    assert "football_ball_flight" in payload["messages"][1]["content"]
    assert "не придумывай механику хобби" in payload["messages"][0]["content"]


@pytest.mark.asyncio
async def test_ungrounded_llm_answer_falls_back(llm_environment):
    llm_environment["text"] = "Дискриминант — это b² − 4ac, без аналогии."
    result = await llm_client.generate_explanation(
        "Квадратные уравнения", "Футбол", 7, "algebra"
    )
    assert result["source"] == "fallback_catalog"
    assert result["structural_bridge"]["mechanic_ids"] == ["football_ball_flight"]
    assert len(llm_environment["calls"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["http_500", "timeout"])
async def test_llm_failures_preserve_contract(llm_environment, failure):
    if failure == "http_500":
        llm_environment["status_code"] = 500
    else:
        llm_environment["error"] = httpx.ReadTimeout("timeout")

    result = await llm_client.generate_explanation(
        "Квадратные уравнения", "Футбол", 7, "algebra"
    )
    assert result["source"] == "fallback_catalog"
    assert result["text"]
    assert result["quiz"]
    assert result["rag_hits"] == 1
    assert result["structural_bridge"]["structures"] == ["quadratic_trajectory"]


@pytest.mark.asyncio
async def test_demo_mode_uses_no_llm_or_rag(monkeypatch):
    async def no_sleep(_):
        return None

    def forbidden(*args, **kwargs):
        raise AssertionError("DEMO_MODE не должен вызывать RAG или HTTP")

    monkeypatch.setattr(llm_client, "DEMO_MODE", True)
    monkeypatch.setattr(llm_client, "LLM_API_KEY", "test-key")
    monkeypatch.setattr(llm_client.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", forbidden)
    monkeypatch.setattr(llm_client.rag_engine, "has_subject", forbidden)

    result = await llm_client.generate_explanation(
        "Квадратные уравнения", "Футбол", 7, "algebra"
    )
    assert result["source"] == "fallback_catalog"
    assert result["rag_hits"] == 0
    assert result["structural_bridge"]["mechanic_ids"] == ["football_ball_flight"]


@pytest.mark.asyncio
async def test_missing_api_key_uses_fallback_without_http(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("HTTP не должен вызываться без API key")

    monkeypatch.setattr(llm_client, "DEMO_MODE", False)
    monkeypatch.setattr(llm_client, "LLM_API_KEY", None)
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", forbidden)
    result = await llm_client.generate_explanation(
        "Квадратные уравнения", "Футбол", 7, "algebra"
    )
    assert result["source"] == "fallback_catalog"
    assert result["structural_bridge"]["has_catalog_example"] is True


@pytest.mark.asyncio
async def test_llm_without_rag_still_receives_mechanics(llm_environment, monkeypatch):
    monkeypatch.setattr(llm_client.rag_engine, "has_subject", lambda subject: False)
    llm_environment["text"] = "Мяч движется по параболе, а корни уравнения показывают уровень газона."
    result = await llm_client.generate_explanation(
        "Квадратные уравнения", "Футбол", 7, "unknown_subject"
    )
    assert result["source"] == "llm"
    assert result["rag_hits"] == 0
    prompt = llm_environment["calls"][0]["json"]["messages"][1]["content"]
    assert "СТРУКТУРНЫЙ МОСТ" in prompt
    assert "АКАДЕМИЧЕСКИЙ КОНТЕКСТ ИЗ УЧЕБНИКА" not in prompt
