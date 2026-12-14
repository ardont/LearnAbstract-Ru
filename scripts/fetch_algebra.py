"""Cache and index the publisher's PDFs locally, verifying the four editions."""

import argparse
import hashlib
import sqlite3
from contextlib import closing

import httpx
from services.core_service.books import PROFILES, SHA256, book_path, source_url

EDITIONS = {
    "leo": (1290, SHA256),
    "ira": (1074, "1a58f63a28535d2a84659019103df32a0fb73db0bd14ce6e533a4dff307ca2cb"),
    "max": (1899, "300726c9820a8d0822c56e33582a44dffa47111147d64e9cb936b316c448ab38"),
    "aya": (1335, "54a4b28b2af8d2502ab1cf55dab33135c375ed8b5f3d24b504c68159e0851f55"),
}


def pages(pdf):
    try:
        import pymupdf
    except ImportError:
        from pypdf import PdfReader

        for page in PdfReader(pdf).pages:
            yield page.extract_text()
    else:
        with pymupdf.open(pdf) as doc:
            for page in doc:
                yield page.get_text()


def fetch(owner):
    pdf = book_path(owner)
    count, expected = EDITIONS[owner]
    target = pdf
    if not pdf.exists():
        target = pdf.with_suffix(".part")
        with httpx.stream(
            "GET", source_url(owner), timeout=120, follow_redirects=True
        ) as response:
            response.raise_for_status()
            with target.open("wb") as file:
                for block in response.iter_bytes():
                    file.write(block)
    with target.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != expected:
            raise SystemExit(
                "PDF не совпадает с проверенным изданием. Проверьте версию и номера страниц."
            )
    if target != pdf:
        target.replace(pdf)
    tmp = pdf.with_suffix(".tmp")
    with closing(sqlite3.connect(tmp)) as db, db:
        db.execute("DROP TABLE IF EXISTS pages")
        db.execute("CREATE VIRTUAL TABLE pages USING fts5(body)")
        for n, text in enumerate(pages(pdf), 1):
            db.execute(
                "INSERT INTO pages(rowid,body) VALUES(?,?)",
                (n, " ".join((text or "").split())),
            )
        if n != count:
            raise ValueError("Неполное извлечение книги")
    tmp.replace(pdf.with_suffix(".sqlite"))
    print(PROFILES[owner][1], "· SHA256 OK · страниц", count, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", choices=list(EDITIONS))
    args = parser.parse_args()
    for profile in [args.profile] if args.profile else EDITIONS:
        fetch(profile)
