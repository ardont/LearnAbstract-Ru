import os
import time
import asyncio
from typing import Dict, Any, Optional, List
import httpx
from services.ml_service.metaphor_engine import get_metaphor
from services.ml_service.guardrails import check_guardrails, OutputGuardrails
from services.ml_service.rag_engine import rag_engine
from services.ml_service.structural_bridge import (
    bridge_metadata,
    build_mechanics_context,
    create_structural_bridge,
    validate_structural_grounding,
)
from shared.utils.text_formatter import latex_to_unicode
from shared.utils.logger import setup_logger

logger = setup_logger("ml_service.llm_client")

DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() in ("true", "1", "yes")
LLM_API_KEY = os.getenv("LLM_API_KEY")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-chat")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "30.0"))


async def generate_explanation(
    topic: str,
    interest: str = "Футбол",
    grade: int = 7,
    subject: Optional[str] = None,
    user_query: Optional[str] = None
) -> Dict[str, Any]:
    """Вербализует внешнее отображение темы и хобби, сохраняя fallback при любом сбое."""
    start_time = time.time()
    query_text = user_query or topic

    is_safe, safety_msg = check_guardrails(query_text)
    if not is_safe:
        return {
            "text": safety_msg,
            "source": "guardrails",
            "latency_ms": int((time.time() - start_time) * 1000),
            "quiz": None,
            "rag_hits": 0,
            "rag_chunks": [],
            "rag_sources": [],
            "answer_used_rag": False,
            "structural_bridge": None
        }

    bridge = create_structural_bridge(topic, interest, query_text)
    metadata = bridge_metadata(bridge)

    if DEMO_MODE or not LLM_API_KEY:
        if DEMO_MODE:
            logger.info(f"[DEMO_MODE=true] Мгновенный переход к Fallback по теме «{topic}» (RAG не опрашивается)")
        else:
            logger.info(f"LLM_API_KEY не задан. Автономный Fallback для темы «{topic}»")

        await asyncio.sleep(0.18)
        result = get_metaphor(topic, interest, grade)
        result["latency_ms"] = int((time.time() - start_time) * 1000)
        result["rag_chunks"] = []
        result["rag_hits"] = 0
        result["rag_sources"] = []
        result["answer_used_rag"] = False
        result["rag_subject"] = subject or "none"
        result["structural_bridge"] = metadata
        return result

    context_chunks: List[str] = []
    rag_sources: List[Dict[str, Any]] = []
    effective_subject = subject or "algebra"
    if subject and rag_engine.has_subject(subject):
        rag_t0 = time.time()
        try:
            records = rag_engine.retrieve_records(query_text, subject, k=3)
            context_chunks = [record["text"] for record in records]
            rag_sources = [
                {
                    "id": record.get("id"),
                    "source": record.get("source"),
                    "page_number": record.get("page_number"),
                    "score": record.get("score")
                }
                for record in records
            ]
            rag_ms = int((time.time() - rag_t0) * 1000)
            logger.info(f"RAG retrieve: subject={subject}, k=3, hits={len(context_chunks)}, latency_ms={rag_ms}")
        except Exception as e:
            logger.warning(f"Ошибка RAG при извлечении контекста: {e}. Продолжение без контекста.")
            context_chunks = []
            rag_sources = []
    elif not subject:
        logger.info("Предмет не задан. Генерация LLM без RAG-контекста.")

    context_block = ""
    if context_chunks:
        context_block = (
            "\n\nАКАДЕМИЧЕСКИЙ КОНТЕКСТ ИЗ УЧЕБНИКА:\n"
            + "\n---\n".join(context_chunks)
            + "\n\n"
        )

    system_prompt = (
        f"Ты — опытный репетитор для школьника {grade} класса. "
        f"Объясни тему «{topic}» через сферу «{interest}». "
        "Модель должна только вербализовать готовый STRUCTURAL BRIDGE: не придумывай механику хобби, "
        "новые факты или причинные связи вне переданного контекста. "
        "Используй академические факты из учебника, а описание и отображение механики — из MECHANICS_CONTEXT. "
        "Свяжи элементы явно и корректно, сохрани формулы. Не используй токсичные выражения и опасные примеры. "
        "Уложись в 1200 символов. Назови ограничение аналогии."
    )
    mechanics_context = build_mechanics_context(bridge)
    user_prompt = f"Вопрос ученика: {query_text}{context_block}\n{mechanics_context}"

    try:
        async with httpx.AsyncClient(timeout=LLM_TIMEOUT) as client:
            resp = await client.post(
                f"{LLM_BASE_URL}/chat/completions",
                headers={
                    "Authorization": f"Bearer {LLM_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": LLM_MODEL,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt}
                    ],
                    "temperature": 0.2
                }
            )

            if resp.status_code == 200:
                data = resp.json()
                raw_text = data["choices"][0]["message"]["content"]
                is_valid, reason = OutputGuardrails.validate(raw_text)
                if not is_valid:
                    logger.warning(f"OutputGuardrails заблокировал ответ модели ({reason}). Подмена на безопасный Fallback...")
                else:
                    is_grounded, grounding_reason = validate_structural_grounding(raw_text, bridge)
                    if not is_grounded:
                        logger.warning(f"Structural Grounding отклонил ответ модели ({grounding_reason}). Переход на Fallback...")
                    else:
                        clean_text = latex_to_unicode(raw_text)
                        meta_fallback = get_metaphor(topic, interest, grade)
                        return {
                            "text": clean_text,
                            "source": "llm_with_rag" if context_chunks else "llm",
                            "latency_ms": int((time.time() - start_time) * 1000),
                            "quiz": meta_fallback.get("quiz"),
                            "rag_chunks": context_chunks,
                            "rag_hits": len(context_chunks),
                            "rag_sources": rag_sources,
                            "answer_used_rag": bool(context_chunks),
                            "rag_subject": effective_subject,
                            "structural_bridge": metadata
                        }
            else:
                logger.warning(f"LLM API вернул статус {resp.status_code}. Переход на Fallback...")

    except Exception as e:
        logger.warning(f"Ошибка обращения к LLM ({e}). Автоматический переход на 3-уровневый Fallback...")

    fallback_res = get_metaphor(topic, interest, grade)
    fallback_res["latency_ms"] = int((time.time() - start_time) * 1000)
    fallback_res["rag_chunks"] = context_chunks
    fallback_res["rag_hits"] = len(context_chunks)
    fallback_res["rag_sources"] = rag_sources
    fallback_res["answer_used_rag"] = False
    fallback_res["rag_subject"] = effective_subject
    fallback_res["structural_bridge"] = metadata
    return fallback_res
