from pathlib import Path

import pytest

from scripts.ingest_textbook import ingest_textbook
from services.ml_service.rag_engine import RAGEngine, _tokenize


FIXTURE_PDF = Path(__file__).parent / "fixtures" / "sample_textbook.pdf"


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    vector_dir = tmp_path_factory.mktemp("rag_quality") / "vector_db"
    count = ingest_textbook(str(FIXTURE_PDF), subject="algebra", vector_db_dir=str(vector_dir))
    assert count > 0
    return RAGEngine(vector_dir)


def test_russian_tokenization_and_stop_words():
    query = "что такое квадратные уравнения и как найти их дискриминант в школе"
    tokens = _tokenize(query)

    for stop in ["что", "как", "их", "в", "и"]:
        assert stop not in tokens
    assert any("квадратн" in token for token in tokens)
    assert any("уравнен" in token for token in tokens)
    assert any("дискриминант" in token for token in tokens)


def test_rag_topic_1_quadratic_equations(engine):
    results = engine.retrieve("квадратные уравнения", subject="algebra", k=3)

    assert results
    top = results[0].lower()
    assert "квадратн" in top
    assert "ax^2 + bx + c = 0" in top


def test_rag_topic_2_vieta_theorem(engine):
    results = engine.retrieve("теорема Виета сумма и произведение корней", subject="algebra", k=3)

    assert results
    top = results[0].lower()
    assert "теорема виета" in top
    assert "сумма корней" in top
    assert "x1 * x2 = q" in top


def test_rag_topic_3_parabola_and_graph(engine):
    results = engine.retrieve("график квадратичной функции парабола вершина", subject="algebra", k=3)

    assert results
    top = results[0].lower()
    assert "парабол" in top
    assert "вершина параболы" in top
    assert "x_0 = -b / (2a)" in top


def test_rag_topic_4_incomplete_equations(engine):
    results = engine.retrieve("неполные квадратные уравнения коэффициенты", subject="algebra", k=3)

    assert results
    top = results[0].lower()
    assert "квадратным уравнением" in top
    assert "a, b, c" in top
    assert "ax^2 + bx + c = 0" in top


def test_rag_topic_5_discriminant_formula(engine):
    results = engine.retrieve("формула дискриминанта b^2 - 4ac", subject="algebra", k=3)

    assert results
    top = results[0].lower()
    assert "дискриминант" in top
    assert "d = b^2 - 4ac" in top
    assert "sqrt(d)" in top
