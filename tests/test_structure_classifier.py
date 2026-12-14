import pytest

from services.ml_service.structure_classifier import classify_topic


TOPICS = [
    ("квадратные уравнения", "quadratic_trajectory"),
    ("теорема пифагора", "pythagorean_distance"),
    ("производная", "rate_of_change"),
    ("логарифмы", "inverse_operation"),
    ("тригонометрия", "periodicity"),
    ("вероятность", "counting_uncertainty"),
    ("закон ома", "ratio_resistance"),
    ("сила тяжести", "inverse_square"),
    ("ускорение", "acceleration"),
    ("кинетическая энергия", "quadratic_energy"),
    ("закон сохранения импульса", "conservation"),
    ("алгоритмы", "sequence"),
    ("сортировка", "ordering"),
    ("бинарный поиск", "partitioning_search"),
    ("рекурсия", "self_reference"),
    ("сложность o(n)", "growth_complexity"),
    ("фотосинтез", "energy_conversion"),
    ("клетка", "modular_system"),
    ("днк", "information_encoding"),
    ("эволюция", "variation_selection"),
]


@pytest.mark.parametrize("topic, structure", TOPICS)
def test_all_catalog_topics(topic, structure):
    expected = classify_topic(topic)
    assert expected["matched_topic"] == topic
    assert expected["structures"] == [structure]
    assert expected["academic_terms"]
    assert all(isinstance(term, str) and term for term in expected["academic_terms"])

    question = classify_topic(f"Объясни, пожалуйста, что такое {topic.upper()}?")
    assert question == expected


@pytest.mark.parametrize(
    "question, matched_topic",
    [
        ("Как решить квадратное уравнение?", "квадратные уравнения"),
        ("Докажи теорему Пифагора", "теорема пифагора"),
        ("Чему равна производной?", "производная"),
        ("Расскажи про двоичный поиск", "бинарный поиск"),
        ("Объясни закон сохранения импульса", "закон сохранения импульса"),
        ("Что означает O ( N ) в сложности?", "сложность o(n)"),
    ],
)
def test_question_forms(question, matched_topic):
    assert classify_topic(question)["matched_topic"] == matched_topic


@pytest.mark.parametrize("topic", ["", "   ", "квантовая запутанность", "история древнего мира", None])
def test_unknown_topic(topic):
    assert classify_topic(topic) == {
        "structures": ["input_process_output"],
        "academic_terms": [],
        "matched_topic": None,
    }


def test_structures_are_unique_for_catalog_topics():
    structures = [classify_topic(topic)["structures"][0] for topic, _ in TOPICS]
    assert len(structures) == len(set(structures)) == 20


def test_classification_is_deterministic_and_returns_independent_lists():
    first = classify_topic("Что такое клетка?")
    second = classify_topic("ЧТО ТАКОЕ КЛЕТКА?")
    assert first == second

    first["structures"].append("unexpected")
    first["academic_terms"].append("unexpected")
    assert second == classify_topic("клетка")
    assert "unexpected" not in second["structures"]
    assert "unexpected" not in second["academic_terms"]
