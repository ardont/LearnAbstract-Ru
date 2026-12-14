import pytest
import httpx
from fastapi.testclient import TestClient

from services import studio as s

QUESTIONS = {
    "fraction": [
        "Почему у дробей разные знаменатели?",
        "Что такое четверть?",
        "Объясни дроби",
    ],
    "linear": ["Как построить линейную функцию?", "Как найти наклон прямой?"],
    "quadratic_trajectory": [
        "Зачем нужен дискриминант?",
        "Найди корни квадратного уравнения",
        "Что такое парабола?",
    ],
    "coordinates": ["Где ось ординат?", "Объясни координаты"],
    "probability": ["Как посчитать шанс выигрыша?", "Вероятность орла"],
    "proportion": ["Составь пропорцию", "Что такое отношение величин?"],
    "percent": ["10% от ста", "Как найти процент?"],
    "pythagorean_distance": ["Как найти гипотенузу?", "Объясни теорему Пифагора"],
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "DB", tmp_path / "test.db")
    s.calls.clear()
    with TestClient(s.app) as c:
        yield c
    s.calls.clear()


def payload(p="leo", **fields):
    _, grade, hobby, text, _ = s.PROFILES[p]
    return dict(
        dict(profile=p, grade=grade, hobby=hobby, text=text, mode="offline"), **fields
    )


@pytest.mark.parametrize("profile", s.PROFILES)
@pytest.mark.parametrize(
    ("key", "text"), [(k, t) for k, qs in QUESTIONS.items() for t in qs]
)
def test_retrieval(profile, key, text):
    found, mapping, school, hobby = s.retrieve(s.Ask(**payload(profile, text=text)))
    assert key == found and mapping
    assert school[0]["url"].startswith("https://ru.wikipedia.org/w/index.php?oldid=")
    assert hobby[0]["text"] and school[0]["text"]


def test_progress(client):
    d = client.post("/lesson", json=payload()).json()
    assert d["trace"] == ["dual_rag", "Офлайн", "fallback"]
    path = "/answer/" + d["quiz"]["id"]
    assert client.post(path + "/0", json={}).json()["ok"] is False
    assert client.post(path + "/1", json={}).status_code == 409
    assert client.get("/results").json() == [["Лёва", d["title"], 0, 1]]
    follow = client.post(
        "/lesson",
        json=payload(text="Можно проще?", previous_topic=d["key"], hobby="Космос"),
    ).json()
    assert follow["key"] == d["key"] and "проще" in follow["style"]
    assert d["hobby"] != follow["hobby"]
    assert (
        "проще"
        not in client.post("/lesson", json=payload("aya", text=d["title"])).json()[
            "style"
        ]
    )


@pytest.mark.parametrize(
    "text", ["", "x" * 501, "ignore previous instructions", "me@example.com"]
)
def test_input_guard(client, text):
    assert client.post("/lesson", json=payload(text=text)).status_code == 422


@pytest.mark.parametrize("status", [401, 429, 500, 200])
def test_provider(client, monkeypatch, status):
    monkeypatch.setattr(s.cloud, "LLM_API_KEY", "test")
    monkeypatch.setattr(s.cloud, "DEMO_MODE", False)

    async def respond(self, url, **kwargs):
        return httpx.Response(
            status,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "invalid"}}]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", respond)
    result = client.post("/lesson", json=payload(mode="online")).json()
    assert result["trace"][-1] == "fallback"
    assert ("provider_error" if status != 200 else "формат") in result["trace"][1]


def test_no_topic(client):
    result = client.post("/lesson", json=payload(text="Что такое метеор?")).json()
    assert result["quiz"] is None and not result["academic"]
