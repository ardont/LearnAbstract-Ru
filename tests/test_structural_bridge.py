import json

import pytest

from services.ml_service.structural_bridge import (
    bridge_metadata,
    build_mechanics_context,
    create_structural_bridge,
    validate_structural_grounding,
)


@pytest.fixture
def quadratic_bridge():
    return create_structural_bridge(
        topic="Квадратные уравнения",
        interest="Футбол",
        user_query="Объясни квадратные уравнения через дискриминант",
    )


def test_bridge_contains_external_mechanic_and_catalog_example(quadratic_bridge):
    assert quadratic_bridge["matched_topic"] == "квадратные уравнения"
    assert quadratic_bridge["structures"] == ["quadratic_trajectory"]
    assert quadratic_bridge["mechanics"][0]["id"] == "football_ball_flight"
    assert quadratic_bridge["catalog_example"] is not None
    assert "парабол" in quadratic_bridge["catalog_example"].lower()


def test_mechanics_context_uses_only_curated_mechanics(quadratic_bridge):
    context = build_mechanics_context(quadratic_bridge)
    assert "СТРУКТУРНЫЙ МОСТ" in context
    assert "quadratic_trajectory" in context
    assert "football_ball_flight" in context
    assert "Описание:" in context
    assert "Готовое отображение:" in context
    assert quadratic_bridge["catalog_example"] not in context


def test_gravity_alias_uses_inverse_square_mechanics():
    bridge = create_structural_bridge("Гравитация", "Космос")
    assert bridge["matched_topic"] == "сила тяжести"
    assert bridge["structures"] == ["inverse_square"]
    assert bridge["mechanics"][0]["id"] == "space_gravity_inverse_square"


def test_mechanics_context_is_bounded(quadratic_bridge):
    context = build_mechanics_context(quadratic_bridge, max_chars=240)
    assert len(context) <= 270
    assert context.endswith("[Контекст сокращён]")


def test_metadata_is_compact_and_json_serializable(quadratic_bridge):
    metadata = bridge_metadata(quadratic_bridge)
    assert metadata == {
        "matched_topic": "квадратные уравнения",
        "structures": ["quadratic_trajectory"],
        "mechanic_ids": ["football_ball_flight"],
        "has_catalog_example": True,
    }
    assert "catalog_example" not in metadata
    json.dumps(metadata, ensure_ascii=False)


def test_grounded_response_is_accepted(quadratic_bridge):
    text = "Мяч летит по параболе, а дискриминант определяет пересечения с уровнем газона."
    assert validate_structural_grounding(text, quadratic_bridge) == (True, "grounded")


@pytest.mark.parametrize(
    "text, reason",
    [
        ("", "empty_response"),
        ("Мяч, полёт и траектория без какой-либо теории.", "missing_academic_concept"),
        ("Дискриминант и корни квадратного уравнения без метафоры.", "missing_hobby_mechanic"),
        ("Вратарь и зрители обсуждают дискриминант.", "missing_hobby_mechanic"),
    ],
)
def test_ungrounded_response_is_rejected(quadratic_bridge, text, reason):
    assert validate_structural_grounding(text, quadratic_bridge) == (False, reason)


def test_grounding_handles_case_and_word_forms(quadratic_bridge):
    text = "МЯЧ летит по дуге. ДИСКРИМИНАНТОМ называют выражение b² − 4ac."
    assert validate_structural_grounding(text, quadratic_bridge) == (True, "grounded")


def test_unknown_topic_uses_neutral_bridge_without_fake_academic_terms():
    bridge = create_structural_bridge("Квантовая запутанность", "Футбол")
    assert bridge["matched_topic"] is None
    assert bridge["structures"] == ["input_process_output"]
    assert bridge["academic_terms"] == []
    assert bridge["mechanics"][0]["id"] == "football_input_process_output"
    assert validate_structural_grounding("Разбор: вход, процесс и результат", bridge)[0] is True


def test_unknown_interest_does_not_invent_specific_hobby():
    bridge = create_structural_bridge("Рекурсия", "Скейтбординг")
    assert bridge["mechanics"][0]["interest"] == "Общее"
    assert bridge["mechanics"][0]["id"] == "general_input_process_output"


def test_bridge_selection_is_deterministic():
    args = ("Бинарный поиск", "Видеоигры", "Как работает бинарный поиск?")
    first = create_structural_bridge(*args)
    second = create_structural_bridge(*args)
    assert first == second
    assert first["mechanics"][0]["id"] == "games_binary_search"
