from pathlib import Path

from scripts.ingest_textbook import ingest_textbook
from services.ml_service.rag_engine import RAGEngine


FIXTURE_PDF = Path(__file__).parent / "fixtures" / "sample_textbook.pdf"


def test_rag_retrieval_algebra(tmp_path):
    vector_dir = tmp_path / "vector_db"
    count = ingest_textbook(str(FIXTURE_PDF), subject="algebra", vector_db_dir=str(vector_dir))
    engine = RAGEngine(vector_dir)

    assert count > 0
    assert engine.has_subject("algebra") is True

    records = engine.retrieve_records("квадратные уравнения дискриминант формула", "algebra", k=2)
    assert 1 <= len(records) <= 2

    top = records[0]
    assert "квадратн" in top["text"].lower()
    assert "дискриминант" in top["text"].lower()
    assert "d = b^2 - 4ac" in top["text"].lower()
    assert top["source"] == FIXTURE_PDF.name
    assert top["page_number"] == 1
    assert top["score"] > 0
    assert engine.retrieve("квадратные уравнения", "algebra", k=1) == [
        engine.retrieve_records("квадратные уравнения", "algebra", k=1)[0]["text"]
    ]


def test_rag_graceful_degradation_missing_subject(tmp_path):
    engine = RAGEngine(tmp_path / "empty_vector_db")

    assert engine.has_subject("astronomy_unknown_subject") is False
    assert engine.retrieve("пульсары и квазары", "astronomy_unknown_subject", k=3) == []
