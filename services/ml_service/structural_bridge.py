import re
from typing import Any, Dict, List, Optional, Tuple

from services.ml_service.fallback_catalog import get_catalog_metaphor
from services.ml_service.mechanics_map import retrieve_mechanics
from services.ml_service.structure_classifier import classify_topic


def _normalize(text: str) -> str:
    normalized = (text or "").casefold().replace("ё", "е")
    normalized = re.sub(r"[^a-zа-я0-9()]+", " ", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def _contains_term(text: str, term: str) -> bool:
    normalized_text = _normalize(text)
    normalized_term = _normalize(term)
    if not normalized_term:
        return False
    if normalized_term in normalized_text:
        return True
    if " " not in normalized_term and normalized_term.isalpha() and len(normalized_term) >= 6:
        root = normalized_term[:max(5, int(len(normalized_term) * 0.75))]
        return any(word.startswith(root) for word in normalized_text.split())
    return False


def create_structural_bridge(
    topic: str,
    interest: str,
    user_query: Optional[str] = None,
) -> Dict[str, Any]:
    query = user_query or topic
    classification = classify_topic(f"{topic} {query}")
    mechanics = retrieve_mechanics(
        interest=interest,
        structures=classification["structures"],
        query=query,
        limit=2,
    )
    catalog_match = get_catalog_metaphor(query, interest)
    if catalog_match is None and query != topic:
        catalog_match = get_catalog_metaphor(topic, interest)

    return {
        "matched_topic": classification["matched_topic"],
        "structures": classification["structures"],
        "academic_terms": classification["academic_terms"],
        "mechanics": mechanics,
        "catalog_example": catalog_match["text"] if catalog_match else None,
    }


def bridge_metadata(bridge: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "matched_topic": bridge["matched_topic"],
        "structures": list(bridge["structures"]),
        "mechanic_ids": [mechanic["id"] for mechanic in bridge["mechanics"]],
        "has_catalog_example": bridge["catalog_example"] is not None,
    }


def build_mechanics_context(bridge: Dict[str, Any], max_chars: int = 3200) -> str:
    sections: List[str] = [
        "СТРУКТУРНЫЙ МОСТ — внешние проверенные данные, а не знания из весов модели.",
        f"Структуры темы: {', '.join(bridge['structures'])}.",
    ]
    for mechanic in bridge["mechanics"]:
        sections.append(
            f"Механика {mechanic['id']} ({mechanic['interest']}):\n"
            f"Описание: {mechanic['description']}\n"
            f"Готовое отображение: {mechanic['mapping']}"
        )
    context = "\n\n".join(sections)
    if len(context) <= max_chars:
        return context
    return context[:max_chars].rsplit("\n", 1)[0].strip() + "\n[Контекст сокращён]"


def validate_structural_grounding(text: str, bridge: Dict[str, Any]) -> Tuple[bool, str]:
    if not text or not text.strip():
        return False, "empty_response"

    source_terms = [
        keyword
        for mechanic in bridge["mechanics"]
        for keyword in mechanic["keywords"][:3]
    ]
    if not any(_contains_term(text, term) for term in source_terms):
        return False, "missing_hobby_mechanic"

    academic_terms = bridge["academic_terms"]
    if academic_terms and not any(_contains_term(text, term) for term in academic_terms):
        return False, "missing_academic_concept"

    return True, "grounded"


__all__ = [
    "bridge_metadata",
    "build_mechanics_context",
    "create_structural_bridge",
    "validate_structural_grounding",
]
