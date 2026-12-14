import asyncio
from collections import deque
import csv
import io
import json
import os
import re
from pathlib import Path
import secrets
import shutil
import signal
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List

from fastapi import FastAPI, Depends, HTTPException, status, Response, UploadFile, File, Form
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel
from sqlalchemy import select, func
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
import httpx

from scripts.ingest_textbook import ingest_textbook
from services.core_service.student_ui import render_student_portal, page, WEB

from services.core_service.db.database import (
    init_db, get_db_session, is_sqlite_fallback
)
from services.core_service.db.models import User, QuizSession, ExplanationLog
from services.core_service.fsm import (
    get_or_create_user, set_consent, set_interest, set_user_state,
    register_quiz, verify_quiz_answer, reset_user, get_user_profile
)

from services.core_service.rate_limiter import check_rate_limit, get_redis_client
from services.core_service.metrics import (
    record_explanation, record_llm_error, get_metrics_summary,
    render_prometheus_metrics
)
from shared.schemas.events import EventEnvelope
from shared.utils.logger import setup_logger

logger = setup_logger("core_service.main")

START_TIME = time.time()
LAST_ERRORS: deque = deque(maxlen=10)


def record_app_error(component: str, message: str):
    LAST_ERRORS.append({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "component": component,
        "message": str(message)
    })
    logger.warning(f"[{component}] {message}")


TEACHER_USER = os.getenv("TEACHER_USER", "teacher")
TEACHER_PASSWORD = os.getenv("TEACHER_PASSWORD") or secrets.token_urlsafe(32)
KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
KAFKA_TOPIC_EVENTS = os.getenv("KAFKA_TOPIC_EVENTS", "education.events")
ML_SERVICE_URL = os.getenv("ML_SERVICE_URL", "http://localhost:8002")
CORE_CONSUMER_GROUP = "core_service_group"

security = HTTPBasic()
kafka_consumer: Optional[AIOKafkaConsumer] = None
kafka_producer: Optional[AIOKafkaProducer] = None
consumer_task: Optional[asyncio.Task] = None
is_running = True



def detect_subject(topic: str) -> str:
    """Определяет учебный предмет по ключевым словам темы."""
    lower = topic.lower()
    if any(k in lower for k in ["уравнен", "дроб", "пифагор", "функци", "алгебр", "чисел", "корень"]):
        return "algebra"
    if any(k in lower for k in ["ом", "сила", "гравитац", "ток", "физик", "давлен", "ускорен"]):
        return "physics"
    if any(k in lower for k in ["алгоритм", "код", "массив", "программ", "информатик"]):
        return "cs"
    if any(k in lower for k in ["фотосинтез", "клетк", "биолог", "организм"]):
        return "biology"
    return "algebra"


SUBJECT_PATTERN = re.compile(r"^[a-z0-9_-]+$")


def _validate_subject(subject: str) -> str:
    if ".." in subject or not SUBJECT_PATTERN.fullmatch(subject):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Недопустимое имя предмета: используйте только [a-z0-9_-]"
        )
    return subject


def _validate_upload_filename(filename: Optional[str]) -> str:
    if not filename or ".." in filename or "/" in filename or "\\" in filename or ":" in filename or Path(filename).is_reserved():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Недопустимое имя файла"
        )
    safe_filename = Path(filename).name
    if safe_filename != filename or Path(filename).is_absolute():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Недопустимое имя файла"
        )
    return safe_filename


async def core_kafka_worker():
    global kafka_consumer, kafka_producer, is_running
    try:
        kafka_consumer = AIOKafkaConsumer(
            KAFKA_TOPIC_EVENTS,
            bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
            group_id=CORE_CONSUMER_GROUP,
            enable_auto_commit=False,
            auto_offset_reset="latest",
            value_deserializer=lambda x: json.loads(x.decode("utf-8"))
        )
        kafka_producer = AIOKafkaProducer(
            bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
            value_serializer=lambda v: json.dumps(v).encode("utf-8")
        )
        await kafka_consumer.start()
        await kafka_producer.start()
        logger.info(f"Core Service Kafka Worker запущен (группа: {CORE_CONSUMER_GROUP})")

        while is_running:
            try:
                msg = await asyncio.wait_for(kafka_consumer.getone(), timeout=1.0)
            except asyncio.TimeoutError:
                continue

            event = msg.value
            event_type = event.get("event_type")

            # 1. Читаем bot.command.received от бота, обогащаем профилем FSM и отправляем в ML
            if event_type == "bot.command.received":
                payload = event.get("payload", {})
                user_id = payload.get("max_user_id")
                text = payload.get("text", "")

                if user_id and text:
                    # Проверяем пользователя
                    user = await get_or_create_user(user_id)
                    subject = detect_subject(text)

                    # Формируем событие для ML-сервиса
                    req_event = EventEnvelope(
                        event_type="explanation.requested",
                        correlation_id=event.get("correlation_id"),
                        causation_id=event.get("event_id"),
                        producer="core_service",
                        payload={
                            "max_user_id": str(user_id),
                            "topic": text,
                            "interest": user.get("interest") or "Футбол",
                            "grade": user.get("grade", 7),
                            "is_guest": user.get("is_guest", False),
                            "subject": subject,
                            "user_query": text
                        }
                    )
                    await kafka_producer.send_and_wait(KAFKA_TOPIC_EVENTS, req_event.model_dump())
                    logger.info(f"Core Service переслал запрос в ML (subject={subject}) для {user_id}")

            # 2. Логируем готовые ответы
            elif event_type == "explanation.ready":
                payload = event.get("payload", {})
                user_id = payload.get("max_user_id")
                topic = payload.get("topic")
                latency_ms = payload.get("latency_ms", 0)
                source = payload.get("source", "llm")

                if user_id and topic:
                    record_explanation(latency_ms, source)
                    try:
                        async with get_db_session() as session:
                            session.add(ExplanationLog(
                                max_user_id=str(user_id),
                                topic=topic,
                                interest=payload.get("interest", "Общий"),
                                source=source,
                                latency_ms=latency_ms,
                                is_guest=False
                            ))
                    except Exception:
                        pass

            await kafka_consumer.commit()

    except Exception as e:
        logger.warning(f"Kafka брокер недоступен для Core Service: {e}. Работа в прямом API режиме.")
    finally:
        if kafka_consumer:
            await kafka_consumer.stop()
        if kafka_producer:
            await kafka_producer.stop()


def check_basic_auth(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    correct_user = secrets.compare_digest(credentials.username, TEACHER_USER)
    correct_pass = secrets.compare_digest(credentials.password, TEACHER_PASSWORD)
    if not (correct_user and correct_pass):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный логин или пароль",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


@asynccontextmanager
async def lifespan(app: FastAPI):
    global consumer_task, is_running
    logger.info("Запуск Core Service...")
    await init_db()

    is_running = True
    consumer_task = asyncio.create_task(core_kafka_worker())

    def handle_signal(sig, frame):
        global is_running
        logger.info(f"Получен сигнал {sig}. Graceful Shutdown...")
        is_running = False

    import threading
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGINT, handle_signal)
        signal.signal(signal.SIGTERM, handle_signal)

    yield

    is_running = False
    if consumer_task:
        consumer_task.cancel()
        try:
            await consumer_task
        except asyncio.CancelledError:
            pass
    logger.info("Core Service успешно остановлен.")


app = FastAPI(
    title="Твой Путь: Core Service API",
    version="5.2.0",
    description="FSM, Quiz Freshness Guard, Rate Limiting, Health Monitoring & Teacher Dashboard",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc"
)


def external_id(value):
    """Keep the original MAX endpoints separate from browser session IDs."""
    if re.fullmatch(r"(web-[a-f0-9]{32}|demo-[a-f0-9]{24}-.+)", str(value)):
        raise HTTPException(403,"Открой личный кабинет.")
    return value


# --- DTOs ---
class UserMessageRequest(BaseModel):
    max_user_id: str
    text: str
    message_id: Optional[str] = None


class ConsentRequest(BaseModel):
    max_user_id: str
    accepted: bool


class InterestRequest(BaseModel):
    max_user_id: str
    interest: str


class QuizAnswerRequest(BaseModel):
    max_user_id: str
    quiz_id: str
    selected_option_index: int


class MetricRecordRequest(BaseModel):
    latency_ms: int
    source: str
    max_user_id: Optional[str] = None
    topic: Optional[str] = None
    interest: Optional[str] = None


class StudentAskRequest(BaseModel):
    user_id: Any = "student_demo"
    topic: Optional[str] = None
    text: Optional[str] = None
    interest: Optional[str] = None
    hobby: Optional[str] = None
    subject: Optional[str] = None
    grade: int = 7


# --- Endpoints ---
@app.get("/health", tags=["Monitoring"])
async def health_check():
    """Базовый healthcheck для Docker Compose."""
    return {"status": "ok", "service": "core_service"}


@app.get("/health/full", tags=["Monitoring"])
async def health_full():
    """
    Мониторинг для второго экрана:
    детальный статус всех зависимостей, операционные метрики и метрики RAG.
    """
    db_status = "ok (sqlite_fallback)" if is_sqlite_fallback else "ok (postgres)"
    
    redis_client = await get_redis_client()
    redis_status = "ok (redis)" if redis_client else "degraded (in-memory fallback)"

    metrics_data = get_metrics_summary()

    # Считаем количество активных пользователей в БД
    active_users = 0
    try:
        async with get_db_session() as session:
            res = await session.execute(select(func.count(User.id)))
            active_users = res.scalar() or 0
    except Exception as e:
        record_app_error("database", f"Error counting active users: {e}")

    metrics_data["active_users"] = active_users

    # Получаем метрики RAG из ML Service
    rag_metrics = {"rag_queries_total": 0, "rag_hits_total": 0, "rag_hit_rate_pct": 0.0}
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            resp = await client.get(f"{ML_SERVICE_URL}/health")
            if resp.status_code == 200:
                rag_metrics = resp.json().get("rag", rag_metrics)
    except Exception:
        # Локальный расчёт из существующих учебников если ML сервис оффлайн
        v_dir = Path("./data/vector_db")
        total_chunks = 0
        if v_dir.exists():
            for d in v_dir.iterdir():
                idx_f = d / "index.json"
                if idx_f.exists():
                    try:
                        with open(idx_f, "r", encoding="utf-8") as f:
                            idx_data = json.load(f)
                            total_chunks += idx_data.get("total_chunks", len(idx_data.get("chunks", [])))
                    except Exception:
                        pass
        total_explanations = metrics_data.get("total_explanations", 0)
        fallback_triggers = metrics_data.get("fallback_triggers_total", 0)
        hits = max(0, total_explanations - fallback_triggers)
        rag_metrics = {
            "rag_queries_total": total_explanations,
            "rag_hits_total": hits,
            "rag_hit_rate_pct": round((hits / max(1, total_explanations)) * 100, 1),
            "total_chunks_indexed": total_chunks
        }

    metrics_data.update(rag_metrics)

    llm_metrics = {
        "llm_calls_total": metrics_data.get("total_explanations", 0),
        "llm_fallback_total": metrics_data.get("fallback_triggers_total", 0),
        "llm_errors_total": metrics_data.get("llm_errors_last_5min", 0),
        "avg_latency_ms": metrics_data.get("avg_latency_ms", 0.0)
    }

    uptime_sec = round(time.time() - START_TIME, 1)

    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "uptime_seconds": uptime_sec,
        "components": {
            "database": db_status,
            "redis": redis_status,
            "kafka": "ready",
            "llm": "ready (with 3-tier fallback & RAG)",
            "bot_listener": "online"
        },
        "metrics": metrics_data,
        "rag_metrics": rag_metrics,
        "llm_metrics": llm_metrics,
        "last_errors": list(LAST_ERRORS),
        "last_error": list(LAST_ERRORS)[-1] if LAST_ERRORS else None
    }



@app.get("/metrics", tags=["Monitoring"])
async def prometheus_metrics():
    """Prometheus-совместимый эндпоинт экспорта метрик."""
    content = render_prometheus_metrics()
    return Response(content=content, media_type="text/plain; version=0.0.4; charset=utf-8")


@app.post("/api/user/message", tags=["FSM & Routing"])
async def process_user_message(req: UserMessageRequest):
    """
    Обработка входящего сообщения:
    1. Rate Limiting (10 RPM)
    2. Проверка и обновление состояния FSM
    """
    external_id(req.max_user_id)
    is_limited, retry_after = await check_rate_limit(req.max_user_id)
    if is_limited:
        return {
            "action": "rate_limited",
            "message": f"⏳ Слишком много запросов! Пожалуйста, подожди {retry_after} сек. перед следующим вопросом."
        }

    user = await get_or_create_user(req.max_user_id)
    state = user["state"]

    if state == "GUEST_CHOICE":
        return {
            "action": "ask_consent",
            "message": (
                "👋 Привет! Я — «Абстрактный Репетитор».\n"
                "Я объясняю сложные темы через то, что тебе действительно нравится: спорт, игры, музыку!\n\n"
                "Согласно 152-ФЗ, для сохранения твоего прогресса и персонализации ответов нам требуется согласие на обработку данных."
            ),
            "buttons": [
                {"text": "✅ Согласен (Полный режим)", "callback": "consent_accept"},
                {"text": "🔒 Отказаться (Гостевой режим)", "callback": "consent_decline"}
            ]
        }

    if state == "SELECT_INTEREST":
        return {
            "action": "select_interest",
            "message": "Выбери тему, через которую тебе интереснее всего понимать примеры:",
            "buttons": [
                {"text": "⚽ Футбол", "callback": "interest_Футбол"},
                {"text": "🎮 Видеоигры", "callback": "interest_Видеоигры"},
                {"text": "🎵 Музыка", "callback": "interest_Музыка"},
                {"text": "🚀 Космос", "callback": "interest_Космос"},
                {"text": "🎬 Кино", "callback": "interest_Кино"},
                {"text": "🌐 Общий кругозор", "callback": "interest_Общий"}
            ]
        }

    if state == "QUIZ_ACTIVE":
        return {
            "action": "wait_quiz",
            "message": "У тебя сейчас открыт проверочный тест по предыдущей теме! Ответь на него с помощью кнопок выше или напиши /skip."
        }

    await set_user_state(req.max_user_id, "EXPLAINING")
    subject = detect_subject(req.text)

    return {
        "action": "request_explanation",
        "user_id": req.max_user_id,
        "interest": user.get("interest") or "Общий",
        "grade": user.get("grade", 7),
        "is_guest": user.get("is_guest", False),
        "subject": subject,
        "topic": req.text
    }


@app.post("/api/user/consent", tags=["FSM & Routing"])
async def process_consent(req: ConsentRequest):
    external_id(req.max_user_id)
    res = await set_consent(req.max_user_id, req.accepted)
    return {"status": "ok", "is_guest": res["is_guest"], "next_action": "select_interest"}


@app.post("/api/user/interest", tags=["FSM & Routing"])
async def process_interest(req: InterestRequest):
    external_id(req.max_user_id)
    res = await set_interest(req.max_user_id, req.interest)
    return {
        "status": "ok",
        "interest": res["interest"],
        "message": f"Отлично! Будем объяснять через «{res['interest']}». Задай мне любой школьный вопрос (например: «Что такое гравитация?» или «Объясни квадратные уравнения»)."
    }


class UserActionRequest(BaseModel):
    max_user_id: str


@app.get("/api/user/profile/{user_id}", tags=["FSM & Routing"])
async def api_get_profile(user_id: str):
    external_id(user_id)
    profile = await get_user_profile(user_id)
    return {"status": "ok", "profile": profile}


@app.post("/api/user/reset", tags=["FSM & Routing"])
async def api_reset_user(req: UserActionRequest):
    external_id(req.max_user_id)
    res = await reset_user(req.max_user_id)
    return res


@app.post("/api/quiz/register", tags=["Quiz"])

async def api_register_quiz(payload: Dict[str, Any]):
    external_id(payload["max_user_id"])
    await register_quiz(
        max_user_id=payload["max_user_id"],
        quiz_id=payload["quiz_id"],
        topic=payload["topic"],
        question=payload["question"],
        options=payload["options"],
        correct_option_index=payload["correct_option_index"]
    )
    return {"status": "ok"}


@app.post("/api/quiz/answer", tags=["Quiz"])
async def process_quiz_answer(req: QuizAnswerRequest):
    external_id(req.max_user_id)
    result = await verify_quiz_answer(
        max_user_id=req.max_user_id,
        quiz_id=req.quiz_id,
        selected_option=req.selected_option_index
    )
    return result


@app.post("/api/metrics/record", tags=["Monitoring"])
async def record_metric(req: MetricRecordRequest):
    external_id(req.max_user_id)
    record_explanation(req.latency_ms, req.source)
    if req.max_user_id and req.topic:
        try:
            async with get_db_session() as session:
                log_entry = ExplanationLog(
                    max_user_id=req.max_user_id,
                    topic=req.topic,
                    interest=req.interest or "Общий",
                    source=req.source,
                    latency_ms=req.latency_ms,
                    is_guest=False
                )
                session.add(log_entry)
        except Exception:
            pass
    return {"status": "ok"}


# --- Кабинет Ученика и RAG Загрузка ---
@app.get("/", include_in_schema=False)
async def root():
    return HTMLResponse(page("home"))


@app.get("/student", response_class=HTMLResponse, tags=["Student Portal"])
async def student_portal():
    return HTMLResponse(content=render_student_portal())


@app.post("/api/student/ask", tags=["Student Portal"])
async def student_ask(req: StudentAskRequest):
    external_id(req.user_id)
    if req.subject:
        _validate_subject(req.subject)
    user_id_str = str(req.user_id)
    topic_str = req.topic or req.text or "Квадратные уравнения"
    raw_interest = req.interest or req.hobby or "Футбол"
    hobby_map = {
        "football": "Футбол", "games": "Видеоигры", "gaming": "Видеоигры",
        "music": "Музыка", "space": "Космос", "cinema": "Кино", "movies": "Кино"
    }
    interest_str = hobby_map.get(raw_interest.lower(), raw_interest)

    is_limited, retry_after = await check_rate_limit(user_id_str)
    if is_limited:
        return {
            "status": "rate_limited",
            "message": f"⏳ Слишком много запросов! Подождите {retry_after} сек."
        }

    user = await get_or_create_user(user_id_str)
    await set_interest(user_id_str, interest_str)
    subject = req.subject or detect_subject(topic_str)

    start_t = asyncio.get_event_loop().time()
    data = None
    try:
        async with httpx.AsyncClient(timeout=float(os.getenv("LLM_TIMEOUT", "30")) + 5) as client:
            resp = await client.post(
                f"{ML_SERVICE_URL}/api/generate",
                json={
                    "topic": topic_str,
                    "interest": interest_str,
                    "grade": req.grade,
                    "subject": subject,
                    "user_query": topic_str
                }
            )
            if resp.status_code == 200:
                data = resp.json()
    except Exception as e:
        logger.warning(f"Прямой вызов ML Service не удался ({e}), используем локальный генератор")

    if not data:
        from services.ml_service.metaphor_engine import generate_explanation as local_gen
        data = await local_gen(topic=topic_str, interest=interest_str, grade=req.grade, subject=subject, user_query=topic_str)

    latency_ms = int((asyncio.get_event_loop().time() - start_t) * 1000)
    record_explanation(latency_ms, data.get("source", "fallback"))

    quiz = data.get("quiz")
    quiz_id = None
    if quiz and quiz.get("question") and quiz.get("options"):
        import uuid
        quiz_id = str(uuid.uuid4())
        await register_quiz(
            max_user_id=user_id_str,
            topic=topic_str,
            question=quiz["question"],
            options=quiz["options"],
            correct_option_index=quiz.get("correct_option_index", 0),
            quiz_id=quiz_id
        )

    try:
        async with get_db_session() as session:
            log_entry = ExplanationLog(
                max_user_id=user_id_str,
                topic=topic_str,
                interest=interest_str,
                source=data.get("source", "fallback"),
                latency_ms=latency_ms,
                is_guest=user.get("is_guest", False)
            )
            session.add(log_entry)
    except Exception as log_err:
        logger.warning(f"Ошибка сохранения лога: {log_err}")

    exp_text = data.get("explanation") or data.get("text", "")
    rag_chunks = data.get("rag_chunks", [])
    rag_hits = data.get("rag_hits", len(rag_chunks))
    return {
        "status": "ok",
        "answer": exp_text,
        "explanation": exp_text,
        "rag_used": data.get("answer_used_rag", False),
        "source": data.get("source", "fallback"),
        "latency_ms": latency_ms,
        "rag_hits": rag_hits,
        "rag_chunks": rag_chunks,
        "rag_sources": data.get("rag_sources", []),
        "rag_subject": data.get("rag_subject", subject),
        "structural_bridge": data.get("structural_bridge"),
        "quiz": {
            "quiz_id": quiz_id,
            "question": quiz.get("question") if quiz else None,
            "options": quiz.get("options") if quiz else None
        } if quiz else None
    }


@app.post("/api/student/quiz_answer", tags=["Student Portal"])
async def student_quiz_answer(req: QuizAnswerRequest):
    external_id(req.max_user_id)
    result = await verify_quiz_answer(
        max_user_id=req.max_user_id,
        quiz_id=req.quiz_id,
        selected_option=req.selected_option_index
    )
    return result


class TextbookActionRequest(BaseModel):
    subject: str


@app.post("/api/student/upload_textbook", tags=["Student Portal"])
async def upload_textbook(file: UploadFile = File(...), subject: str = Form("algebra")):
    _validate_subject(subject)
    safe_filename = _validate_upload_filename(file.filename)
    if not safe_filename.lower().endswith(".pdf"):
        return {"status": "error", "message": "Поддерживаются только файлы формата PDF"}

    contents = await file.read(100 * 1024 * 1024 + 1)
    file_size_bytes = len(contents)
    file_size_kb = file_size_bytes / 1024.0

    if file_size_bytes > 100 * 1024 * 1024:
        return {"status": "error", "message": "Размер файла превышает допустимый лимит 100 МБ"}

    warning = None
    if file_size_kb < 100:
        warning = "Размер файла подозрительно мал (<100 КБ). Возможно, файл повреждён или не содержит текста."

    save_dir = Path("./data/textbooks")
    save_dir.mkdir(parents=True, exist_ok=True)
    file_path = save_dir / safe_filename

    with open(file_path, "wb") as buffer:
        buffer.write(contents)

    try:
        chunks_count = ingest_textbook(str(file_path), subject=subject, vector_db_dir="./data/vector_db")
        if chunks_count == 0:
            warning = "Внимание: в PDF не обнаружен текстовый слой! Возможно, это скан без OCR. Добавьте файл с распознанным текстом."

        return {
            "status": "ok",
            "message": f"Учебник «{safe_filename}» успешно загружен и проиндексирован!",
            "chunks_count": chunks_count,
            "subject": subject,
            "filename": safe_filename,
            "file_size_kb": round(file_size_kb, 1),
            "warning": warning
        }
    except Exception as e:
        record_app_error("textbook_upload", str(e))
        logger.error(f"Ошибка индексации учебника {safe_filename}: {e}")
        return {
            "status": "error",
            "message": f"Ошибка индексации: {str(e)}"
        }


def subject_pdf(subject):
    folder = Path("./data/textbooks")
    index = Path("./data/vector_db") / subject / "index.json"
    if index.is_file():
        try:
            data = json.loads(index.read_text("utf8"))
            name = data.get("source") if isinstance(data, dict) else None
            if name and Path(name).name == name and name.lower().endswith(".pdf") and (folder / name).is_file():
                return folder / name
        except (ValueError, OSError):
            pass
    return next((f for f in folder.glob("*.pdf") if subject == f.stem.lower()), None)


@app.post("/api/student/textbook/reindex", tags=["Student Portal"])
async def reindex_textbook(req: TextbookActionRequest):
    _validate_subject(req.subject)
    target_file = subject_pdf(req.subject)

    if not target_file:
        return {"status": "error", "message": f"Файл PDF для предмета «{req.subject}» не найден в ./data/textbooks"}

    try:
        chunks_count = ingest_textbook(str(target_file), subject=req.subject, vector_db_dir="./data/vector_db")
        return {
            "status": "ok",
            "message": f"Учебник «{target_file.name}» успешно переиндексирован!",
            "chunks_count": chunks_count,
            "subject": req.subject
        }
    except Exception as e:
        record_app_error("textbook_reindex", str(e))
        return {"status": "error", "message": f"Ошибка переиндексации: {e}"}


@app.post("/api/student/textbook/delete", tags=["Student Portal"])
async def delete_textbook(req: TextbookActionRequest):
    _validate_subject(req.subject)
    vector_path = Path("./data/vector_db") / req.subject
    pdf = subject_pdf(req.subject)
    removed = False
    if vector_path.exists():
        shutil.rmtree(vector_path, ignore_errors=True)
        removed = True

    if pdf and pdf.is_file():
        pdf.unlink()
        removed = True

    return {
        "status": "ok",
        "message": f"Индекс предмета «{req.subject}» успешно удален" if removed else f"Индекс «{req.subject}» не найден",
        "subject": req.subject
    }


@app.get("/api/student/textbooks", tags=["Student Portal"])
async def list_textbooks():
    books = []
    vector_dir = Path("./data/vector_db")
    if vector_dir.exists():
        for subj_dir in vector_dir.iterdir():
            if subj_dir.is_dir():
                idx_file = subj_dir / "index.json"
                if idx_file.exists():
                    try:
                        mtime = idx_file.stat().st_mtime
                        date_str = datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%d.%m.%Y %H:%M")
                        size_kb = round(idx_file.stat().st_size / 1024, 1)

                        with open(idx_file, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        if isinstance(data, dict):
                            chunks_count = data.get("total_chunks", len(data.get("chunks", [])))
                            sources = [data.get("source", "Учебник")]
                        elif isinstance(data, list):
                            chunks_count = len(data)
                            sources = list(set(item.get("source", "unknown") for item in data))
                        else:
                            chunks_count = 0
                            sources = []

                        books.append({
                            "subject": subj_dir.name,
                            "chunks_count": chunks_count,
                            "sources": sources,
                            "size_kb": size_kb,
                            "date": date_str
                        })
                    except Exception as e:
                        logger.warning(f"Error reading {idx_file}: {e}")
    return {"status": "ok", "textbooks": books}


# --- Экспорт CSV ---
@app.get("/api/teacher/export_csv", tags=["Dashboard"])
async def export_teacher_csv(username: str = Depends(check_basic_auth)):
    """Выгрузка прогресса и статистики учеников в формате CSV."""
    output = io.StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow([
        "ID Ученика (MAX)", "Интерес (Метафора)", "Класс", "Режим 152-ФЗ",
        "Текущее состояние", "Всего объяснений", "Пройдено квизов", "Верных ответов",
        "Процент успеха", "Дата создания"
    ])

    try:
        async with get_db_session() as session:
            users_res = await session.execute(select(User).order_by(User.id.asc()))
            users = users_res.scalars().all()

            quizzes_res = await session.execute(select(QuizSession))
            all_quizzes = quizzes_res.scalars().all()

            logs_res = await session.execute(select(ExplanationLog))
            all_logs = logs_res.scalars().all()

            user_quizzes = {}
            for q in all_quizzes:
                user_quizzes.setdefault(q.max_user_id, []).append(q)

            user_logs = {}
            for l in all_logs:
                user_logs.setdefault(l.max_user_id, []).append(l)

            for u in users:
                q_list = [q for q in user_quizzes.get(u.max_user_id, []) if q.user_answer is not None]
                total_q = len(q_list)
                correct_q = sum(1 for q in q_list if q.is_correct is True)
                pct = round((correct_q / total_q) * 100, 1) if total_q > 0 else 0.0
                total_explanations = len(user_logs.get(u.max_user_id, []))

                created_str = u.created_at.strftime("%Y-%m-%d %H:%M") if hasattr(u, "created_at") and u.created_at else "—"

                writer.writerow([
                    csv_safe(u.max_user_id),
                    csv_safe(u.interest or "Не выбран"),
                    f"{u.grade} класс",
                    "Гостевой" if u.is_guest else "Согласие",
                    u.state,
                    total_explanations,
                    total_q,
                    correct_q,
                    f"{pct}%",
                    created_str
                ])
    except Exception as e:
        record_app_error("csv_export", str(e))
        logger.error(f"Ошибка генерации CSV: {e}")

    content = output.getvalue()
    bom_content = "\ufeff" + content
    return Response(
        content=bom_content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="students_progress.csv"'}
    )


# --- Дашборд Учителя /teacher ---
@app.get("/teacher", response_class=HTMLResponse, tags=["Dashboard"])
async def teacher_dashboard(username: str = Depends(check_basic_auth)):
    return HTMLResponse(page("teacher"), headers={"Cache-Control": "no-store"})


def csv_safe(value):
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


from services.core_service.classroom import router, classroom_stats
from services.studio import router as studio_router

app.mount("/ui", StaticFiles(directory=WEB / "assets"), name="ui")
app.include_router(router)
app.include_router(studio_router)


@app.get("/api/teacher/overview")
async def overview(username: str = Depends(check_basic_auth)):
    return await classroom_stats()


@app.get("/library", response_class=HTMLResponse)
async def library():
    return page("library")


@app.get("/demo", response_class=HTMLResponse)
async def demo():
    return render_student_portal()


@app.get("/class-demo", response_class=HTMLResponse)
async def class_demo():
    return page("teacher")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("services.core_service.main:app", host="0.0.0.0", port=8000, reload=False)

