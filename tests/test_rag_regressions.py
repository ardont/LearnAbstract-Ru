import json

import pytest

import services.ml_service.rag_engine as rag_module
from services.ml_service.rag_engine import RAGEngine, _tokenize


def make_engine(tmp_path, items, subject="algebra"):
    vector_dir = tmp_path / "vector_db"
    subject_dir = vector_dir / subject
    subject_dir.mkdir(parents=True)
    (subject_dir / "index.json").write_text(
        json.dumps({"items": items}, ensure_ascii=False),
        encoding="utf-8",
    )
    return RAGEngine(vector_dir)


@pytest.mark.parametrize("forms", [
    ("квадратный", "квадратного", "квадратных"),
    ("корень", "корня", "корни", "корней"),
    ("дискриминант", "дискриминанта"),
    ("теорема", "теоремы"),
    ("график", "графика"),
])
def test_fallback_stemmer_unifies_word_forms(monkeypatch, forms):
    monkeypatch.setattr(rag_module, "_morph", None)

    tokenized_forms = [_tokenize(form) for form in forms]

    assert all(len(tokens) == 1 for tokens in tokenized_forms)
    assert len({tokens[0] for tokens in tokenized_forms}) == 1


def test_single_formula_variables_are_searchable_and_stop_words_are_filtered(monkeypatch):
    monkeypatch.setattr(rag_module, "_morph", None)

    tokens = _tokenize("D = b^2 - 4ac и x + 1")

    assert tokens == ["d", "b", "4ac", "x"]
    assert "и" not in tokens


def test_bm25_ranks_all_rare_term_documents_above_common_only_document(tmp_path):
    items = [
        {"id": "alpha", "text": "общий альфа"},
        {"id": "beta", "text": "общий бета"},
        {"id": "gamma", "text": "общий гамма"},
        {"id": "delta", "text": "общий дельта"},
        {"id": "common", "text": "общий посторонний"},
    ]
    engine = make_engine(tmp_path, items)

    records = engine.retrieve_records("общий альфа бета гамма дельта", "algebra", k=10)

    assert [record["id"] for record in records[:4]] == ["alpha", "beta", "gamma", "delta"]
    assert [record["id"] for record in records] == ["alpha", "beta", "gamma", "delta", "common"]
    assert records[0]["score"] > records[-1]["score"]
    assert engine.retrieve("дельта", "algebra", k=1) == ["общий дельта"]


@pytest.mark.parametrize("k", [-1, 0])
def test_retrieve_rejects_non_positive_k(tmp_path, k):
    engine = make_engine(tmp_path, [{"text": "общий альфа"}])

    assert engine.retrieve("общий", "algebra", k=k) == []
    assert engine.retrieve_records("общий", "algebra", k=k) == []


def test_retrieve_large_k_returns_every_matching_document_and_delegates(tmp_path):
    items = [
        {"id": str(i), "text": f"общий термин{i}"}
        for i in range(5)
    ]
    engine = make_engine(tmp_path, items)

    records = engine.retrieve_records("общий", "algebra", k=100)

    assert len(records) == 5
    assert engine.retrieve("общий", "algebra", k=100) == [record["text"] for record in records]


def test_retrieve_records_preserves_metadata_and_bm25_scores(tmp_path):
    items = [
        {"id": "short", "text": "дискриминант d = b^2 - 4ac", "source": "algebra.pdf", "page_number": 7},
        {"id": "long", "text": "дискриминант и длинное постороннее пояснение", "source": "other.pdf", "page_number": 8},
    ]
    engine = make_engine(tmp_path, items)

    records = engine.retrieve_records("d b дискриминант", "algebra", k=2)

    assert records[0]["id"] == "short"
    assert records[0]["source"] == "algebra.pdf"
    assert records[0]["page_number"] == 7
    assert set(records[0]) == {"text", "id", "source", "page_number", "score"}
    assert all(record["score"] > 0 for record in records)
    assert records[0]["score"] >= records[1]["score"]


def test_irrelevant_query_returns_no_documents(tmp_path):
    engine = make_engine(tmp_path, [{"text": "квадратное уравнение и дискриминант"}])

    assert engine.retrieve("пульсары квазары", "algebra", k=3) == []
    assert engine.retrieve_records("пульсары квазары", "algebra", k=3) == []


def test_missing_index_is_not_a_subject(tmp_path):
    engine = RAGEngine(tmp_path / "vector_db")

    assert not engine.has_subject("algebra")
    assert engine.retrieve("алгебра", "algebra") == []


@pytest.mark.parametrize("contents", [
    "[]",
    '{"items": []}',
    '{"items": "invalid"}',
    '{"items": [{"text": ""}]}',
    "{not valid json",
])
def test_invalid_or_corrupt_index_is_not_a_subject(tmp_path, contents):
    subject_dir = tmp_path / "vector_db" / "algebra"
    subject_dir.mkdir(parents=True)
    (subject_dir / "index.json").write_text(contents, encoding="utf-8")
    engine = RAGEngine(tmp_path / "vector_db")

    assert not engine.has_subject("algebra")
    assert engine.retrieve("алгебра", "algebra") == []
