import pytest

from services.ml_service.fallback_catalog import FALLBACK_CATALOG, get_catalog_metaphor


HOBBIES = ("Футбол", "Баскетбол", "Видеоигры", "Музыка", "Космос")


def _entry_text(topic, hobby):
    entry = FALLBACK_CATALOG[topic][hobby]
    quiz = entry["quiz"]
    return "\n".join(
        [entry["text"], quiz["question"], *quiz["options"], quiz["explanation"]]
    )


@pytest.mark.parametrize(
    "topic",
    ["", "   ", "а", "??", "абракадабра", "совершенно неизвестная тема", None],
)
def test_matcher_rejects_empty_short_and_meaningless_topics(topic):
    assert get_catalog_metaphor(topic) is None


def test_matcher_preserves_normal_topic_substrings():
    result = get_catalog_metaphor("Объясни квадратные уравнения", "Футбол")

    assert result is not None
    assert result["topic"] == "квадратные уравнения"
    assert result["interest"] == "Футбол"


@pytest.mark.parametrize("interest", ["музыка", "МУЗЫКА", "Музыка"])
def test_matcher_matches_interest_case_insensitively(interest):
    result = get_catalog_metaphor("логарифмы", interest)

    assert result is not None
    assert result["interest"] == "Музыка"
    assert result["text"] == FALLBACK_CATALOG["логарифмы"]["Музыка"]["text"]


@pytest.mark.parametrize("interest", ["Шахматы", "football", "", None])
def test_matcher_does_not_replace_unknown_interest_with_football(interest):
    assert get_catalog_metaphor("квадратные уравнения", interest) is None


def test_quadratic_cosmos_uses_discriminant_and_local_ballistics():
    payload = _entry_text("квадратные уравнения", "Космос")

    assert "Дискриминант уравнения h(t) = 0: D = v₀² + 2gh₀" in payload
    assert "t = (v₀ + √D) / g" in payload
    assert "постоянном ускорении" in payload
    assert "баллистическая аппроксимация" in payload
    assert "Время возвращения: D" not in payload
    assert "параболической дугой Кеплера" not in payload


@pytest.mark.parametrize("hobby", ["Футбол", "Видеоигры"])
def test_quadratic_discriminant_does_not_guarantee_physical_events(hobby):
    payload = _entry_text("квадратные уравнения", hobby)

    assert "D > 0 означает два действительных корня" in payload
    assert "провер" in payload.lower()


def test_quadratic_music_is_neutral_geometry():
    payload = _entry_text("квадратные уравнения", "Музыка")

    assert "Параболический отражатель" in payload
    assert "геометри" in payload.lower()
    assert "плотность гармоник" not in payload


def test_pythagoras_music_uses_2d_euclidean_distance():
    payload = _entry_text("теорема пифагора", "Музыка")

    assert "d = √((x₂ - x₁)² + (y₂ - y₁)²)" in payload
    assert "2D-редакторе" in payload
    assert "d = √((3 - 0)² + (4 - 0)²) = √(9 + 16) = 5" in payload
    for old_error in ("R² = L² + R²", "A_direct", "дБ", "реверберац", "фазовых искажений"):
        assert old_error not in payload


def test_derivative_dps_has_consistent_negative_health_derivative():
    entry = FALLBACK_CATALOG["производная"]["Видеоигры"]
    quiz = entry["quiz"]
    correct_option = quiz["options"][quiz["correct_option_index"]]

    assert "DPS = -dHP/dt" in entry["text"]
    assert "-dHP/dt" in correct_option
    assert "DPS = -dHP/dt" in quiz["explanation"]


def test_logarithm_games_use_one_level_function_and_its_inverse():
    text = FALLBACK_CATALOG["логарифмы"]["Видеоигры"]["text"]

    assert text.count("Level = 10 · log₁₀(EXP + 1)") == 2
    assert "EXP = 10^(Level / 10) - 1" in text
    assert "Level = log₂(EXP / 100)" not in text


def test_logarithm_cosmos_distinguishes_specific_impulse_from_speed():
    payload = _entry_text("логарифмы", "Космос")

    assert "Δv = v_e · ln(m₀ / m₁)" in payload
    assert "v_e = I_sp · g₀" in payload
    assert "Δv = I_sp · ln" not in payload


@pytest.mark.parametrize("hobby", HOBBIES)
def test_average_acceleration_formula(hobby):
    payload = _entry_text("ускорение", hobby)

    assert "a_ср = Δv / Δt" in payload
    assert "a = (v - v₀) / t" not in payload


@pytest.mark.parametrize("hobby", HOBBIES)
def test_momentum_is_conserved_for_closed_system_as_vector_sum(hobby):
    payload = _entry_text("закон сохранения импульса", hobby)

    assert "замкнутой системы" in payload
    assert "векторная сумма" in payload
    assert "Σp⃗_до = Σp⃗_после" in payload


@pytest.mark.parametrize("hobby", HOBBIES)
def test_quicksort_average_and_worst_case_complexities(hobby):
    payload = _entry_text("сортировка", hobby)

    assert "QuickSort: средняя O(n log n), худшая O(n²)" in payload


@pytest.mark.parametrize("hobby", HOBBIES)
def test_binary_search_allows_duplicates(hobby):
    payload = _entry_text("бинарный поиск", hobby)

    assert "массив должен быть упорядочен" in payload
    assert "повторяющиеся элементы допускаются" in payload
    assert "строго отсортирован" not in payload
