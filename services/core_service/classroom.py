"""Account-bound study history, textbook lessons and read-only teacher analytics."""

import asyncio
import hashlib
import json
import secrets
from datetime import timedelta
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from services import studio
from services.core_service import books
from services.core_service import teacher_auth
from services.core_service.db.database import get_db_session
from services.core_service.db.models import (
    ExplanationLog,
    QuizSession,
    StudyPlan,
    User,
    WebAccount,
    WebLesson,
    utcnow,
)
from services.core_service.fsm import (
    get_or_create_user,
    register_quiz,
    verify_quiz_answer,
)
from services.core_service.rate_limiter import check_rate_limit
from services.ml_service.fallback_catalog import get_catalog_metaphor

router = APIRouter()
Demo = Literal["leo", "ira", "max", "aya", "me"]
BookID = Annotated[str, Field(pattern="^[a-f0-9]{32}$")]
DAYS = 14


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def password(value, salt):
    return hashlib.scrypt(
        value.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1
    ).hex()


class Credentials(BaseModel):
    login: str = Field(pattern=r"^[a-zA-Zа-яА-ЯёЁ0-9_-]{3,30}$")
    password: str = Field(min_length=8, max_length=128)


async def account(request):
    token = request.cookies.get("learn_session")
    if token:
        async with get_db_session() as db:
            return await db.scalar(
                select(WebAccount).where(
                    WebAccount.session_hash == digest(token),
                    WebAccount.expires > utcnow(),
                )
            )


def cookie(request, response, name, value):
    response.set_cookie(
        name,
        value,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=DAYS * 86400,
    )


class Enrollment(Credentials):
    grade: int = Field(ge=1, le=11)


class Preferences(BaseModel):
    grade: int = Field(ge=1, le=11)
    hobby: studio.Hobby
    subject: books.Subject


async def new_student(db, login, password_hash, grade):
    if login == teacher_auth.TEACHER_USER.lower():
        raise HTTPException(409, "Это логин учителя. Выбери другой псевдоним.")
    row = WebAccount(uid="web-" + uuid4().hex, login=login, password_hash=password_hash)
    db.add(row)
    db.add(User(max_user_id=row.uid, grade=grade, state="IDLE"))
    try:
        await db.flush()
    except IntegrityError:
        raise HTTPException(409, "Этот псевдоним уже занят.")
    return row


@router.post("/api/teacher/students", status_code=201)
async def enroll(data: Enrollment, teacher: str = Depends(teacher_auth.check_basic_auth)):
    salt = secrets.token_hex(16)
    check = salt + "." + await asyncio.to_thread(password, data.password, salt)
    async with get_db_session() as db:
        row = await new_student(db, data.login.lower(), check, data.grade)
        return {"login": row.login}


@router.post("/api/teacher/logout")
async def teacher_logout(request: Request, response: Response):
    await teacher_auth.end_session(request, response)
    response.delete_cookie(teacher_auth.COOKIE)
    response.set_cookie("teacher_signed_out", "1", httponly=True, samesite="strict",
                        secure=request.url.scheme == "https")
    return {"ok": True}


@router.post("/api/cabinet/auth/{action}")
async def authenticate(
    action: Literal["login", "register", "teacher"],
    data: Credentials,
    request: Request,
    response: Response,
):
    if (await check_rate_limit("account:" + request.client.host, limit_rpm=12))[0]:
        raise HTTPException(429, "Слишком много попыток. Подожди минуту.")
    login = data.login.lower()
    if action == "teacher" or (action == "login" and login == teacher_auth.TEACHER_USER.lower()):
        if not teacher_auth.valid_teacher(data.login, data.password):
            raise HTTPException(401, "Неверный логин или пароль учителя.")
        await teacher_auth.start_session(request, response)
        return {"role": "teacher"}
    async with get_db_session() as db:
        row = await db.scalar(select(WebAccount).where(WebAccount.login == login))
        salt = row.password_hash.split(".")[0] if row else secrets.token_hex(16)
        check = salt + "." + await asyncio.to_thread(password, data.password, salt)
        if action == "register":
            if row:
                raise HTTPException(409, "Этот псевдоним уже занят.")
            row = await new_student(db, login, check, 8)
        elif not row or not secrets.compare_digest(row.password_hash, check):
            raise HTTPException(401, "Неверный псевдоним или пароль.")
        token = secrets.token_urlsafe(32)
        row.session_hash = digest(token)
        row.expires = utcnow() + timedelta(days=DAYS)
        try:
            await db.commit()
        except IntegrityError:
            raise HTTPException(409, "Этот псевдоним уже занят.")
    cookie(request, response, "learn_session", token)
    return {"login": login, "role": "student"}


@router.post("/api/cabinet/logout")
async def logout(request: Request, response: Response):
    row = await account(request)
    if row:
        async with get_db_session() as db:
            user = await db.get(WebAccount, row.uid)
            user.session_hash = None
    response.delete_cookie("learn_session")
    return {"ok": True}


def demo_prefix(request):
    key = request.cookies.get("learn_demo")
    if not key:
        raise HTTPException(401, "Обнови страницу, чтобы восстановить демосессию.")
    return "demo-" + digest(key)[:24] + "-"


async def identity(request, profile):
    if profile != "me":
        return demo_prefix(request) + profile
    row = await account(request)
    if not row:
        raise HTTPException(401, "Для личного кабинета нужно войти.")
    return row.uid


@router.get("/api/cabinet")
async def info(request: Request, response: Response):
    if not request.cookies.get("learn_demo"):
        cookie(request, response, "learn_demo", secrets.token_urlsafe(24))
    row = await account(request)
    response.headers["Cache-Control"] = "no-store"
    shelf = {
        key: dict(
            slug=slug,
            title=title,
            href=books.book_link(key),
            indexed=books.book_path(key).with_suffix(".sqlite").is_file(),
        )
        for key, (slug, title) in books.PROFILES.items()
    }
    return dict(
        login=row.login if row else None,
        profiles=studio.PROFILES,
        readings=books.READINGS,
        shelf=shelf,
    )


@router.get("/api/cabinet/openstax/search")
def find_text(term: str, owner: Literal["leo", "ira", "max", "aya"] = "leo"):
    return books.search_openstax(term[:160], owner)


@router.get("/books/course/{owner}")
def course_book(owner: Literal["leo", "ira", "max", "aya"]):
    path = books.book_path(owner)
    if path.is_file():
        return books.FileResponse(path, media_type="application/pdf")
    return books.RedirectResponse(books.source_url(owner))


@router.get("/books/openstax")
def textbook():
    return books.open_book()


@router.get("/api/cabinet/{profile}/books")
async def library(profile: Demo, request: Request):
    return books.collection(await identity(request, profile))


@router.post("/api/cabinet/{profile}/books")
async def upload(
    profile: Demo,
    request: Request,
    subject: books.Subject = Form(...),
    file: UploadFile = File(...),
):
    uid = await identity(request, profile)
    if (await check_rate_limit("pdf:" + uid, limit_rpm=5))[0]:
        raise HTTPException(429, "Достигнут лимит загрузок за минуту.")
    return await books.upload(uid, subject, file)


@router.get("/api/cabinet/books/{book}")
async def read_book(book: BookID, request: Request, profile: Demo):
    return await books.manage(await identity(request, profile), book, "read")


@router.post("/api/cabinet/{profile}/books/{book}/{action}")
async def manage(
    profile: Demo, book: BookID, action: Literal["delete", "reindex"], request: Request
):
    return await books.manage(await identity(request, profile), book, action)


@router.post("/api/cabinet/me/onboarding")
async def onboarding(data: Preferences, request: Request):
    uid = await identity(request, "me")
    async with get_db_session() as db:
        user = await db.scalar(select(User).where(User.max_user_id == uid))
        user.grade = data.grade
        user.interest = data.hobby
        await db.merge(StudyPlan(uid=uid, subject=data.subject))
    return {"ok": True}


@router.get("/api/cabinet/{profile}/history")
async def history(profile: Demo, request: Request):
    from services.core_service.examples import examples

    uid = await identity(request, profile)
    async with get_db_session() as db:
        user = await db.scalar(select(User).where(User.max_user_id == uid))
        plan = await db.get(StudyPlan, uid) if profile == "me" else None
        lessons = (
            await db.scalars(
                select(WebLesson)
                .where(WebLesson.uid == uid)
                .order_by(WebLesson.id.desc())
                .limit(50)
            )
        ).all()
        quizzes = (
            await db.scalars(select(QuizSession).where(QuizSession.max_user_id == uid))
        ).all()
        answered = [q for q in quizzes if q.user_answer is not None]
        results = {
            q.quiz_id: dict(
                selected=q.user_answer, correct=q.correct_option_index, ok=q.is_correct
            )
            for q in answered
        }
        return dict(
            grade=user.grade if user else None,
            hobby=user.interest if user else None,
            subject=plan.subject if plan else None,
            onboarding=profile == "me" and not plan and not lessons and not answered,
            active=user.current_quiz_id if user else None,
            total=len(answered),
            correct=sum(bool(q.is_correct) for q in answered),
            samples=examples(profile) if profile != "me" else [],
            items=[
                dict(
                    json.loads(l.content), result=results.get(l.quiz_id), lesson_id=l.id
                )
                for l in lessons
            ],
        )


@router.delete("/api/cabinet/{profile}/history")
async def clear_history(profile: Demo, request: Request):
    uid = await identity(request, profile)
    async with get_db_session() as db:
        await db.execute(delete(WebLesson).where(WebLesson.uid == uid))
    return {"ok": True}


class Question(studio.Ask):
    profile: Demo
    subject: books.Subject
    book: BookID | None = None
    reading: Literal["quadratic_trajectory", "pythagorean_distance"] | None = None
    parent: int | None = None


@router.post("/api/cabinet/lesson")
async def teach(q: Question, request: Request):
    uid = await identity(request, q.profile)
    if (await check_rate_limit(uid))[0]:
        raise HTTPException(429, "Подожди минуту перед следующим вопросом.")
    key, _, _, _ = studio.retrieve(q)
    if q.reading and q.reading != key:
        raise HTTPException(422, "Этот вопрос относится к другой главе.")
    sources = []
    if q.book:
        sources = books.search(uid, q.book, q.text)
        for src in sources:
            src["url"] = src["url"].replace("#", f"?profile={q.profile}#")
        if not sources:
            raise HTTPException(
                422,
                "В этой книге совпадений нет. Попробуй ключевые слова из параграфа.",
            )
    elif key in books.READINGS:
        sources = [books.reading(key)]
        if books.BOOK_INDEX.is_file():
            sources += books.search_openstax(
                "discriminant"
                if key == "quadratic_trajectory"
                else "pythagorean theorem"
            )[:1]
    elif not key:
        for record in studio.cloud.rag_engine.retrieve_records(q.text, q.subject, k=2):
            sources.append(
                dict(
                    title=f"{record['source']} · стр. {record['page_number'] or '—'}",
                    text=record["text"][:800],
                )
            )
    if (
        not q.book
        and key
        and q.profile in books.PROFILES
        and q.profile != "leo"
        and not q.reading
    ):
        words = {
            "pythagorean_distance": "Pythagorean theorem",
            "quadratic_trajectory": "quadratic equation",
            "fraction": "fractions",
            "percent": "percent",
            "linear": "linear equation",
            "coordinates": "coordinate",
            "proportion": "proportion",
            "probability": "probability",
        }
        hits = books.search_openstax(words[key], q.profile)
        if hits:
            sources = hits[:1] + sources
    title = studio.LESSONS[key][1] if key else q.text[:160]
    parent = None
    async with get_db_session() as db:
        if q.parent:
            content = await db.scalar(
                select(WebLesson.content).where(
                    WebLesson.id == q.parent, WebLesson.uid == uid
                )
            )
            if content:
                previous = json.loads(content)
                if previous.get("book") == q.book:
                    parent = {
                        "question": previous["text"],
                        "answer": previous["answer"][:1200],
                    }
        prev = await db.scalar(
            select(QuizSession.is_correct)
            .where(
                QuizSession.max_user_id == uid,
                QuizSession.topic == title,
                QuizSession.answered_at.is_not(None),
            )
            .order_by(QuizSession.id.desc())
            .limit(1)
        )
    lesson = await studio.build_lesson(
        q,
        learner=uid,
        previous_result=prev,
        sources=sources,
        subject=q.subject,
        parent=parent,
    )
    if q.reading and "fallback" in lesson["trace"]:
        lesson["answer"] = books.READINGS[key]["text"]
        lesson["rule"] = studio.LESSONS[key][2]
    lesson.update(
        text=q.text,
        grade=q.grade,
        interest=q.hobby,
        subject=q.subject,
        book=q.book,
        reading=q.reading,
        seed=q.mode == "offline"
        and (
            q.reading is not None
            or (q.profile != "me" and q.text == studio.PROFILES[q.profile][3])
        ),
    )
    if key in books.READINGS and not q.book:
        lesson["guide"] = books.READINGS[key]
    quiz = lesson["quiz"]
    if quiz:
        correct = studio.LESSONS[key][5]
    else:
        catalog = get_catalog_metaphor(q.text, q.hobby)
        if catalog:
            if "fallback" in lesson["trace"]:
                lesson["answer"] = catalog["text"]
            question = catalog["quiz"]
            correct = question["correct_option_index"]
            quiz = lesson["quiz"] = dict(
                id=uuid4().hex,
                question=question["question"],
                options=question["options"],
            )
        elif sources and "fallback" in lesson["trace"]:
            lesson["answer"] = (
                "Облако недоступно. Открой найденный отрывок в источниках и сравни его с вопросом."
            )
    await get_or_create_user(uid)
    if quiz:
        await register_quiz(
            uid, quiz["id"], title, quiz["question"], quiz["options"], correct
        )
    async with get_db_session() as db:
        user = await db.scalar(select(User).where(User.max_user_id == uid))
        user.grade = q.grade
        user.interest = q.hobby
        user.is_guest = q.profile != "me"
        saved = WebLesson(
            uid=uid,
            content=json.dumps(lesson, ensure_ascii=False),
            quiz_id=quiz["id"] if quiz else None,
        )
        db.add(saved)
        await db.flush()
        lesson["lesson_id"] = saved.id
        db.add(
            ExplanationLog(
                max_user_id=uid,
                topic=title,
                interest=q.hobby,
                source=lesson["trace"][-1],
                latency_ms=round(lesson["seconds"] * 1000),
                is_guest=user.is_guest,
            )
        )
    return lesson


@router.post("/api/cabinet/{profile}/answer/{quiz_id}/{option}")
async def answer(profile: Demo, quiz_id: str, option: int, request: Request):
    return await verify_quiz_answer(await identity(request, profile), quiz_id, option)


async def classroom_stats(prefix=None):
    async with get_db_session() as db:

        async def rows(model):
            query = select(model).order_by(model.id)
            if prefix:
                query = query.where(model.max_user_id.startswith(prefix))
            return (await db.scalars(query)).all()

        users = await rows(User)
        names = (
            {}
            if prefix
            else {a.uid: a.login for a in (await db.scalars(select(WebAccount))).all()}
        )

        def label(uid):
            if uid.startswith("demo-"):
                return studio.PROFILES.get(uid.split("-")[-1], ["Демо"])[0]
            return names.get(uid, uid)

        people = {
            u.max_user_id: dict(
                id=u.id,
                name=label(u.max_user_id),
                grade=u.grade,
                interest=u.interest,
                demo=u.max_user_id.startswith("demo-"),
                web=u.max_user_id in names,
                state=u.state,
                activity=[],
                quizzes=[],
            )
            for u in users
        }
        for entry in await rows(ExplanationLog):
            if entry.max_user_id in people:
                people[entry.max_user_id]["activity"].append(
                    [entry.created_at.isoformat() + "Z", entry.topic]
                )
        for quiz in await rows(QuizSession):
            if quiz.max_user_id in people and quiz.answered_at:
                people[quiz.max_user_id]["quizzes"].append(
                    [quiz.answered_at.isoformat() + "Z", quiz.topic, quiz.is_correct]
                )
        return list(people.values())


@router.get("/api/cabinet/demo/overview")
async def demo_stats(request: Request):
    return await classroom_stats(demo_prefix(request))
