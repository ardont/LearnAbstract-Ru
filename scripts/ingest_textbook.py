import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import List, Dict, Any, Tuple
from pypdf import PdfReader

# Принудительная установка UTF-8 для вывода в консоль Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.ml_service.rag_engine import _tokenize as tokenize


def get_formula_spans(text: str) -> List[Tuple[int, int]]:
    """Находит диапазоны математических формул, которые нельзя разрывать."""
    patterns = (
        r'\$\$.*?\$\$',
        r'\\begin\{[a-zA-Z0-9*]+\}.*?\\end\{[a-zA-Z0-9*]+\}',
        r'\\\(.*?\\\)',
        r'\\\[.*?\\\]',
        r'(?<!\$)\$(?!\$).*?(?<!\$)\$(?!\$)',
    )
    spans = []
    for pattern in patterns:
        spans.extend((m.start(), m.end()) for m in re.finditer(pattern, text, re.DOTALL))
    return sorted(spans, key=lambda x: x[0])


def split_text_into_chunks(text: str, chunk_size: int = 1000, chunk_overlap: int = 200) -> List[str]:
    """
    Разбивает текст на чанки по 1000 символов с overlap 200:
    - Защита формул ($...$, $$...$$, \\(...\\), \\[...\\], \\begin{...}).
    - Защита слов и математических выражений на границах чанков.
    - Приоритет границ: \\n\\n (абзац) -> \\n (строка) -> [.!?] (предложение) -> пробел.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size должен быть положительным")
    if chunk_overlap < 0:
        raise ValueError("chunk_overlap не может быть отрицательным")
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap должен быть меньше chunk_size")
    if not text or not text.strip():
        return []

    clean_text = text.strip()
    text_len = len(clean_text)

    if text_len <= chunk_size:
        return [clean_text]

    formula_spans = get_formula_spans(clean_text)
    math_operators = {"=", "+", "-", "*", "/"}

    def is_inside_formula(pos: int) -> bool:
        return any(s < pos < e for s, e in formula_spans)

    def is_inside_word(pos: int) -> bool:
        return (
            0 < pos < text_len
            and clean_text[pos - 1].isalnum()
            and clean_text[pos].isalnum()
        )

    def ends_with_operator(start: int, end: int) -> bool:
        prefix = clean_text[start:end].rstrip()
        return bool(prefix) and prefix[-1] in math_operators

    def is_safe_boundary(start: int, pos: int) -> bool:
        return (
            start < pos <= text_len
            and not is_inside_formula(pos)
            and not is_inside_word(pos)
            and not ends_with_operator(start, pos)
        )

    chunks = []
    start = 0
    boundary_patterns = (r'\n\n+', r'\n+', r'[\.\!\?]\s+', r'\s+')

    while start < text_len:
        if text_len - start <= chunk_size:
            chunk = clean_text[start:].strip()
            if chunk:
                chunks.append(chunk)
            break

        max_end = min(start + chunk_size, text_len)
        min_split = max(start + 1, max_end - (chunk_size - chunk_overlap))
        split_pos = -1

        for region_start in (min_split, start):
            for pattern in boundary_patterns:
                for m in re.finditer(pattern, clean_text[region_start:max_end]):
                    pos = region_start + m.end()
                    if is_safe_boundary(start, pos):
                        split_pos = pos
                if split_pos != -1:
                    break
            if split_pos != -1:
                break

        if split_pos == -1:
            split_pos = max_end
            for formula_start, formula_end in formula_spans:
                if formula_start < split_pos < formula_end:
                    split_pos = formula_start if formula_start > start else formula_end
                    break

        if is_inside_word(split_pos):
            word_start = split_pos
            while word_start > start and clean_text[word_start - 1].isalnum():
                word_start -= 1
            if word_start > start:
                split_pos = word_start
            else:
                while split_pos < text_len and clean_text[split_pos].isalnum():
                    split_pos += 1

        while split_pos > start and ends_with_operator(start, split_pos):
            prefix = clean_text[start:split_pos].rstrip()
            operator_pos = start + len(prefix) - 1
            if operator_pos > start:
                split_pos = operator_pos
                continue

            split_pos = -1
            for m in re.finditer(r'\s+', clean_text[operator_pos + 1:]):
                pos = operator_pos + 1 + m.end()
                if is_safe_boundary(start, pos):
                    split_pos = pos
                    break
            if split_pos == -1:
                split_pos = text_len
            break

        if split_pos <= start:
            split_pos = max_end
            while split_pos < text_len and is_inside_word(split_pos):
                split_pos += 1

        chunk = clean_text[start:split_pos].strip()
        if chunk:
            chunks.append(chunk)

        next_start = max(start + 1, split_pos - chunk_overlap)

        for formula_start, formula_end in formula_spans:
            if formula_start < next_start < formula_end:
                if formula_start >= start and split_pos - formula_start <= chunk_size:
                    next_start = formula_start
                else:
                    next_start = formula_end
                break

        if is_inside_word(next_start):
            word_start = next_start
            word_end = next_start
            while word_start > start and clean_text[word_start - 1].isalnum():
                word_start -= 1
            while word_end < text_len and clean_text[word_end].isalnum():
                word_end += 1
            if word_start >= start and split_pos - word_start <= chunk_size:
                next_start = word_start
            else:
                next_start = word_end

        while next_start < text_len and clean_text[next_start].isspace():
            next_start += 1

        if next_start <= start:
            next_start = split_pos

        start = next_start

    return chunks


def ingest_textbook(pdf_path: str, subject: str = "algebra", vector_db_dir: str = "./data/vector_db") -> int:
    """
    Загружает и индексирует учебник в векторную базу данных:
    1. Чтение PDF с постраничным извлечением текста.
    2. Проверка шифрования и детекция сканов.
    3. Чанкинг на 1000 символов с overlap 200, с сохранением page_number и chunk_id.
    4. Сохранение persistent индекса в data/vector_db/{subject}/index.json.
    """
    path = Path(pdf_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF файл не найден: {pdf_path}")

    print(f"📖 Чтение PDF: {pdf_path} (предмет: {subject})...")
    reader = PdfReader(str(path))

    if reader.is_encrypted:
        raise ValueError(f"PDF защищён паролем: {pdf_path}")

    items_list = []
    all_chunks = []
    chunk_counter = 0

    # Обрабатываем каждую страницу отдельно, чтобы точно знать page_number
    for page_idx, page in enumerate(reader.pages):
        page_num = page_idx + 1
        page_text = (page.extract_text() or "").strip()
        if not page_text:
            continue

        page_chunks = split_text_into_chunks(page_text, chunk_size=1000, chunk_overlap=200)
        for chunk in page_chunks:
            chunk_id = f"{subject}_p{page_num}_c{chunk_counter}"
            chunk_item = {
                "id": chunk_id,
                "text": chunk,
                "tokens": tokenize(chunk),
                "source": str(path.name),
                "subject": subject,
                "page_number": page_num,
                "char_count": len(chunk)
            }
            items_list.append(chunk_item)
            all_chunks.append(chunk)
            chunk_counter += 1

    if not all_chunks:
        print(f"⚠️ В PDF не найден текстовый слой, индекс не создан: {pdf_path}")
        return 0

    index_data = {
        "subject": subject,
        "source": str(path.name),
        "total_chunks": len(all_chunks),
        "chunks": all_chunks,
        "items": items_list
    }

    target_dir = Path(vector_db_dir) / subject.lower()
    target_dir.mkdir(parents=True, exist_ok=True)
    index_file = target_dir / "index.json"

    with open(index_file, "w", encoding="utf-8") as f:
        json.dump(index_data, f, ensure_ascii=False, indent=2)

    print(f"✅ Учебник успешно проиндексирован: {len(all_chunks)} чанков сохранено в {index_file}")
    return len(all_chunks)


def main():
    parser = argparse.ArgumentParser(description="Индексация школьных учебников в RAG")
    parser.add_argument("--pdf", type=str, default="tests/fixtures/sample_textbook.pdf", help="Путь к PDF файлу")
    parser.add_argument("--subject", type=str, default="algebra", help="Предмет (algebra, physics, cs, biology)")
    parser.add_argument("--out", type=str, default="./data/vector_db", help="Папка векторного индекса")

    args = parser.parse_args()
    try:
        count = ingest_textbook(args.pdf, subject=args.subject, vector_db_dir=args.out)
        print(f"Готово! Извлечено {count} фрагментов.")
    except Exception as e:
        print(f"❌ Ошибка индексации: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
