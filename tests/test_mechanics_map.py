import pytest

import services.ml_service.mechanics_map as mechanics_module
from services.ml_service.mechanics_map import MECHANICS_MAP, retrieve_mechanics


HOBBIES = ["Футбол", "Баскетбол", "Видеоигры", "Музыка", "Космос"]
REQUIRED_FIELDS = {
    "id", "interest", "structures", "description", "mapping", "grounding_terms", "keywords"
}
CATALOG_STRUCTURES = {
    "quadratic_trajectory", "pythagorean_distance", "rate_of_change", "inverse_operation",
    "periodicity", "counting_uncertainty", "ratio_resistance", "inverse_square",
    "acceleration", "quadratic_energy", "conservation", "sequence", "ordering",
    "partitioning_search", "self_reference", "growth_complexity", "energy_conversion",
    "modular_system", "information_encoding", "variation_selection",
}


def test_mechanics_integrity_and_unique_ids():
    assert MECHANICS_MAP
    ids = [record["id"] for record in MECHANICS_MAP]
    assert len(ids) == len(set(ids))

    for record in MECHANICS_MAP:
        assert set(record) == REQUIRED_FIELDS
        assert isinstance(record["id"], str) and record["id"]
        assert record["interest"] in HOBBIES + ["Общее"]
        assert isinstance(record["structures"], list) and record["structures"]
        assert len(record["structures"]) == len(set(record["structures"]))
        assert set(record["structures"]) <= CATALOG_STRUCTURES | {"input_process_output"}
        assert isinstance(record["description"], str) and len(record["description"]) >= 40
        assert isinstance(record["mapping"], str) and len(record["mapping"]) >= 40
        assert record["grounding_terms"] and all(record["grounding_terms"])
        assert record["keywords"] and all(record["keywords"])


def test_every_hobby_has_specific_and_neutral_mechanics():
    for hobby in HOBBIES:
        records = [record for record in MECHANICS_MAP if record["interest"] == hobby]
        assert any(record["structures"] == ["input_process_output"] for record in records)
        assert any(record["structures"] != ["input_process_output"] for record in records)


def test_all_catalog_structures_have_a_grounded_mechanic():
    available = {
        structure
        for record in MECHANICS_MAP
        for structure in record["structures"]
        if structure != "input_process_output"
    }
    assert available == CATALOG_STRUCTURES


@pytest.mark.parametrize(
    "interest, structure, expected_id",
    [
        ("Футбол", "quadratic_trajectory", "football_ball_flight"),
        ("Баскетбол", "counting_uncertainty", "basketball_free_throw_uncertainty"),
        ("Видеоигры", "self_reference", "games_recursive_scene"),
        ("Музыка", "periodicity", "music_rhythm_period"),
        ("Космос", "inverse_square", "space_gravity_inverse_square"),
    ],
)
def test_relevant_known_pairs(interest, structure, expected_id):
    result = retrieve_mechanics(interest, [structure], limit=5)
    assert result
    assert result[0]["id"] == expected_id
    assert result[0]["interest"] == interest
    assert structure in result[0]["structures"]


def test_structure_score_precedes_keyword_score_then_id(monkeypatch):
    custom_map = [
        {"id": "z_high", "interest": "Футбол", "structures": ["a", "b"], "description": "d", "mapping": "m", "grounding_terms": ["g"], "keywords": []},
        {"id": "b_keyword", "interest": "Футбол", "structures": ["a"], "description": "d", "mapping": "m", "grounding_terms": ["g"], "keywords": ["цель"]},
        {"id": "a_keyword", "interest": "Футбол", "structures": ["a"], "description": "d", "mapping": "m", "grounding_terms": ["g"], "keywords": ["цель"]},
        {"id": "c_plain", "interest": "Футбол", "structures": ["a"], "description": "d", "mapping": "m", "grounding_terms": ["g"], "keywords": []},
        {"id": "a_plain", "interest": "Футбол", "structures": ["a"], "description": "d", "mapping": "m", "grounding_terms": ["g"], "keywords": []},
    ]
    monkeypatch.setattr(mechanics_module, "MECHANICS_MAP", custom_map)

    result = retrieve_mechanics("Футбол", ["a", "b"], "цель", limit=10)
    assert [record["id"] for record in result] == [
        "z_high", "a_keyword", "b_keyword", "a_plain", "c_plain"
    ]


def test_keyword_match_can_retrieve_specific_mechanic_without_structure():
    result = retrieve_mechanics("Видеоигры", [], "Как работает бинарный поиск?", limit=2)
    assert [record["id"] for record in result] == ["games_binary_search"]


def test_no_match_returns_only_neutral_mechanic():
    result = retrieve_mechanics("Футбол", ["unknown_structure"], "абракадабра", limit=5)
    assert [record["id"] for record in result] == ["football_input_process_output"]
    assert result[0]["structures"] == ["input_process_output"]


@pytest.mark.parametrize("limit", [0, -1, -100])
def test_non_positive_limit(limit):
    assert retrieve_mechanics("Футбол", ["sequence"], limit=limit) == []


def test_positive_limit_and_stability():
    structures = ["quadratic_trajectory", "pythagorean_distance", "rate_of_change", "acceleration"]
    first = retrieve_mechanics("фУтБоЛ", structures, limit=2)
    second = retrieve_mechanics("Футбол", list(reversed(structures)), limit=2)
    assert len(first) == 2
    assert first == second
    assert [record["id"] for record in first] == [
        "football_sprint_change", "football_ball_flight"
    ]


def test_returned_records_are_independent_copies():
    first = retrieve_mechanics("Музыка", ["periodicity"], limit=1)
    original_id = first[0]["id"]
    first[0]["id"] = "changed"
    first[0]["structures"].append("changed")
    first[0]["keywords"].append("changed")

    second = retrieve_mechanics("Музыка", ["periodicity"], limit=1)
    assert second[0]["id"] == original_id
    assert "changed" not in second[0]["structures"]
    assert "changed" not in second[0]["keywords"]


def test_unknown_interest_uses_safe_general_mechanic():
    result = retrieve_mechanics("Неизвестное хобби", ["self_reference"], "рекурсия")
    assert [record["id"] for record in result] == ["general_input_process_output"]
    assert result[0]["interest"] == "Общее"
    assert result[0]["structures"] == ["input_process_output"]
