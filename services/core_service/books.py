"""Personal PDF collections and a versioned reading list for two guided lessons."""

import asyncio
import hashlib
import re
import sqlite3
from contextlib import closing
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException, UploadFile
from fastapi.responses import FileResponse, RedirectResponse

from scripts.ingest_textbook import ingest_textbook
from services.ml_service.rag_engine import RAGEngine

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = Path(os.getenv("LEARN_LIBRARY", ROOT / "data/private"))
PDF = ROOT / "data/elementary-algebra-2e.pdf"
BOOK_INDEX = PDF.with_suffix(".sqlite")
URL = "https://assets.openstax.org/oscms-prodcms/media/documents/elementary-algebra-2e_-_WEB.pdf"
SHA256 = "a250861ff5e945a63a0b90f8c8790a6ed73d9eb04675854824a3880073d0759e"
Subject = Literal["algebra", "geometry", "physics", "biology", "cs"]
PROFILES = {
    "leo": ("elementary-algebra-2e", "Elementary Algebra 2e"),
    "ira": ("prealgebra-2e", "Prealgebra 2e"),
    "max": ("contemporary-mathematics", "Contemporary Mathematics"),
    "aya": ("intermediate-algebra-2e", "Intermediate Algebra 2e"),
}


def book_path(owner):
    return ROOT / "data" / (PROFILES[owner][0] + ".pdf")


def book_link(owner):
    return "/books/openstax" if owner == "leo" else "/books/course/" + owner


def source_url(owner):
    return URL.replace("elementary-algebra-2e", PROFILES[owner][0])


READINGS = {
    "quadratic_trajectory": {
        "subject": "algebra",
        "section": "10.3",
        "page": 1121,
        "pdf": 1131,
        "text": "Знак дискриминанта показывает, сколько у квадратного уравнения действительных корней. В примере 10.28 для 2x² + 9x − 5 = 0 дискриминант равен 121.",
        "question": "Как дискриминант помогает найти корни уравнения 2x² + 9x − 5 = 0?",
        "steps": [
            "Сравниваем с ax² + bx + c = 0. Здесь a = 2, b = 9, c = −5.",
            "D = 9² − 4 · 2 · (−5) = 121. Число положительное, значит, действительных корней два.",
            "x = (−9 ± 11) / 4. Получаем 0,5 и −5. Подстановка каждого числа даёт ноль.",
        ],
        "formula": r"x_{1,2}=\frac{-b\pm\sqrt{b^2-4ac}}{2a}",
    },
    "pythagorean_distance": {
        "subject": "geometry",
        "section": "3.4",
        "page": 343,
        "pdf": 353,
        "text": "В прямоугольном треугольнике сумма квадратов катетов равна квадрату гипотенузы. В примере 3.39 даны катеты 3 и 4.",
        "question": "Как найти гипотенузу по теореме Пифагора, если катеты равны 3 и 4?",
        "steps": [
            "Проверяем, что между сторонами 3 и 4 прямой угол. Напротив него лежит гипотенуза.",
            "Складываем квадраты катетов. Получаем 3² + 4² = 9 + 16 = 25.",
            "Извлекаем корень из 25. Длина положительна, поэтому ответ равен 5.",
        ],
        "formula": r"c=\sqrt{a^2+b^2}=\sqrt{3^2+4^2}=5",
    },
}


def reading(key):
    r = READINGS[key]
    return dict(
        title=f"Elementary Algebra 2e · § {r['section']} · с. {r['page']}",
        url=f"/books/openstax#page={r['pdf']}",
        text=r["text"],
        attribution="Пересказ по OpenStax · Rice University · CC BY-NC-SA 4.0 · Access for free at openstax.org.",
    )


def search_openstax(term, owner="leo"):
    index = BOOK_INDEX if owner == "leo" else book_path(owner).with_suffix(".sqlite")
    if not index.is_file():
        return []
    aliases = {
        "дискриминант": "discriminant",
        "пифагор": "pythagorean theorem",
        "квадратн": "quadratic equation",
        "линейн": "linear equation",
        "дроб": "fractions",
        "процент": "percent",
        "гипотенуз": "hypotenuse",
        "координат": "coordinate",
        "пропорц": "proportion",
        "парабол": "parabola",
        "вероятност": "probability",
        "катет": "hypotenuse",
        "наклон": "slope",
    }
    words = next((v for k, v in aliases.items() if k in term.lower()), term)
    tokens = re.findall("[a-zA-Z0-9]+", words)[:6]
    if not tokens:
        return []
    query = " AND ".join('"' + token + '"*' for token in tokens)
    with closing(sqlite3.connect(index)) as db:
        rows = db.execute(
            """SELECT rowid, snippet(pages,0,'','',' … ',32) FROM pages
            WHERE pages MATCH ? ORDER BY rank LIMIT 5""",
            (query,),
        ).fetchall()
    return [
        dict(
            title=f"{PROFILES[owner][1]} · PDF {n}",
            url=f"{book_link(owner)}#page={n}",
            text=excerpt,
            attribution="OpenStax · © Rice University · CC BY-NC-SA 4.0 · Access for free at openstax.org.",
        )
        for n, excerpt in rows
    ]


def open_book():
    if PDF.is_file() and PDF.stat().st_size == 56728705:
        return FileResponse(PDF, media_type="application/pdf")
    return RedirectResponse(URL)


def folder(uid):
    return PRIVATE / hashlib.sha256(uid.encode()).hexdigest()


def collection(uid):
    base = folder(uid)
    result = []
    for path in base.glob("*/index.json"):
        data = json.loads(path.read_text(encoding="utf8"))
        result.append(
            dict(
                id=path.parent.name,
                subject=data["subject"],
                name=data["source"],
                count=len(data["items"]),
            )
        )
    return result


def search(uid, book, text):
    base = folder(uid)
    if not (base / book / "index.json").is_file():
        raise HTTPException(404, "Книга больше недоступна.")
    records = RAGEngine(base).retrieve_records(text, book, k=2)
    return [
        dict(
            title=f"{hit['source']} · стр. {hit['page_number']}",
            text=hit["text"][:850],
            url=f"/api/cabinet/books/{book}#page={hit['page_number']}",
        )
        for hit in records
    ]


def _index(pdf, subject, target):
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        count = ingest_textbook(str(pdf), subject=subject, vector_db_dir=temp)
        if not count:
            raise ValueError("empty")
        os.replace(Path(temp) / subject / "index.json", target / "index.json")
    return count


async def upload(uid, subject, file: UploadFile):
    from services.core_service.main import _validate_upload_filename

    name = _validate_upload_filename(file.filename)
    if (
        not name.lower().endswith(".pdf")
        or ":" in name
        or Path(name).is_reserved()
        or len(name) > 140
    ):
        raise HTTPException(400, "Выбери PDF с коротким именем.")
    target = folder(uid) / uuid4().hex
    target.mkdir(parents=True)
    try:
        pdf = target / name
        with pdf.open("xb") as dest:
            while chunk := await file.read(1024 * 1024):
                if dest.tell() + len(chunk) > 100 * 1024 * 1024:
                    raise HTTPException(413, "Допустимый размер файла — до 100 МБ.")
                dest.write(chunk)
        await asyncio.to_thread(_index, pdf, subject, target)
        return collection(uid)
    except Exception as exc:
        shutil.rmtree(target, ignore_errors=True)
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(
            422, "Не удалось прочитать PDF. Проверь текстовый слой и защиту файла."
        ) from exc


async def manage(uid, book, action):
    base = folder(uid) / book
    if not (base / "index.json").is_file():
        raise HTTPException(404, "Книга не найдена.")
    if action == "delete":
        shutil.rmtree(base)
    else:
        data = json.loads((base / "index.json").read_text(encoding="utf8"))
        pdf = base / Path(data["source"]).name
        if action == "read":
            return FileResponse(
                pdf,
                media_type="application/pdf",
                headers={"X-Content-Type-Options": "nosniff"},
            )
        try:
            await asyncio.to_thread(_index, pdf, data["subject"], base)
        except Exception as exc:
            raise HTTPException(
                422, "Не удалось обновить индекс. Предыдущий индекс сохранён."
            ) from exc
    return collection(uid)
