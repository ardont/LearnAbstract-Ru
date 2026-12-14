import pytest

import scripts.ingest_textbook as ingest_module
from scripts.ingest_textbook import ingest_textbook, split_text_into_chunks


@pytest.mark.parametrize("chunk_size,chunk_overlap", [
    (0, 0),
    (-1, 0),
    (10, -1),
    (10, 10),
    (10, 11),
])
def test_chunker_rejects_invalid_parameters(chunk_size, chunk_overlap):
    with pytest.raises(ValueError):
        split_text_into_chunks("", chunk_size=chunk_size, chunk_overlap=chunk_overlap)


def test_long_word_is_not_split_and_text_is_not_lost():
    long_word = "абвгдежзиклмнопрстуфхцчшщ" * 3
    text = f"начало {long_word} завершение"

    chunks = split_text_into_chunks(text, chunk_size=20, chunk_overlap=5)

    assert sum(long_word in chunk for chunk in chunks) == 1
    assert "начало" in chunks[0]
    assert "завершение" in chunks[-1]
    assert " ".join(" ".join(chunks).split()) == " ".join(text.split())


@pytest.mark.parametrize("operator", ["=", "+", "-", "*", "/"])
def test_chunk_does_not_end_after_trailing_math_operator(operator):
    text = f"alpha beta gamma {operator} delta epsilon zeta eta theta"

    chunks = split_text_into_chunks(text, chunk_size=22, chunk_overlap=0)

    assert len(chunks) > 1
    assert all(not chunk.rstrip().endswith(operator) for chunk in chunks[:-1])
    assert " ".join(" ".join(chunks).split()) == " ".join(text.split())


@pytest.mark.parametrize("formula,closing", [
    (r"\(x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}\)", r"\)"),
    (r"\[D = b^2 - 4ac\]", r"\]"),
])
def test_parenthesized_latex_formulas_remain_intact(formula, closing):
    text = f"{'вводное пояснение ' * 4}{formula}{' заключительное пояснение' * 4}"

    chunks = split_text_into_chunks(text, chunk_size=40, chunk_overlap=10)

    assert any(formula in chunk for chunk in chunks)
    opening = formula[:2]
    assert all((opening not in chunk and closing not in chunk) or formula in chunk for chunk in chunks)


def test_zero_overlap_preserves_all_non_whitespace_text():
    text = " ".join(f"термин{i}" for i in range(100))

    chunks = split_text_into_chunks(text, chunk_size=31, chunk_overlap=0)

    assert " ".join(" ".join(chunks).split()) == text


def test_scanned_pdf_returns_zero_and_does_not_create_index(tmp_path, monkeypatch):
    pdf_path = tmp_path / "scan.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n% scanned fixture")

    class EmptyPage:
        def extract_text(self):
            return ""

    class FakeReader:
        is_encrypted = False
        pages = [EmptyPage(), EmptyPage()]

    monkeypatch.setattr(ingest_module, "PdfReader", lambda _: FakeReader())
    vector_dir = tmp_path / "vector_db"

    count = ingest_textbook(str(pdf_path), subject="algebra", vector_db_dir=str(vector_dir))

    assert count == 0
    assert not (vector_dir / "algebra" / "index.json").exists()
