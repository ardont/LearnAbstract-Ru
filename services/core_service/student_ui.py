"""Server-rendered frames with shared navigation and self-hosted assets."""

from pathlib import Path

WEB = Path(__file__).parent / "web"


def page(name: str) -> str:
    def read(file):
        return (WEB / file).read_text(encoding="utf-8")

    return (
        read("base.html")
        .replace("{{page}}", name)
        .replace("{{content}}", read(name + ".html"))
        .replace("{{quiz}}", read("quiz.js") if name == "student" else "")
    )


def render_student_portal() -> str:
    return page("student")
