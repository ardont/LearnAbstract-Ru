"""Fetch versioned extracts, preserving cached pages on HTTP errors."""

import json
from pathlib import Path
import httpx

INDEX = Path(__file__).resolve().parents[1] / "data/studio.json"
TITLES = {
    "Футбол": "Футбол",
    "Музыка": "Длительность (музыка)",
    "Видеоигры": "Видеоигра",
    "Космос": "Космическая скорость",
    "quadratic_trajectory": "Квадратное уравнение",
    "pythagorean_distance": "Теорема Пифагора",
    "fraction": "Обыкновенная дробь",
    "percent": "Процент",
    "linear": "Линейная функция",
    "probability": "Вероятность",
    "proportion": "Пропорция (математика)",
    "coordinates": "Декартова система координат",
}

if __name__ == "__main__":
    cache = json.loads(INDEX.read_text("utf8")) if INDEX.exists() else {}
    with httpx.Client(
        headers={
            "User-Agent": "LearnAbstract/1.0 (https://github.com/ardont/LearnAbstract-Ru)"
        },
        timeout=15,
    ) as client:
        for key, title in TITLES.items():
            try:
                response = client.get(
                    "https://ru.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "format": "json",
                        "prop": "extracts|info",
                        "exintro": 1,
                        "explaintext": 1,
                        "redirects": 1,
                        "titles": title,
                    },
                )
                response.raise_for_status()
                page = next(iter(response.json()["query"]["pages"].values()))
                if not page.get("extract", "").strip():
                    print("Missing", title)
                    continue
                cache[key] = dict(
                    title=page["title"],
                    text=page["extract"][:900],
                    url=f"https://ru.wikipedia.org/w/index.php?oldid={page['lastrevid']}",
                    attribution="Авторы Википедии · CC BY-SA 4.0 · фрагмент",
                )
                INDEX.write_text(
                    json.dumps(cache, ensure_ascii=False, indent=2), "utf8"
                )
            except (httpx.HTTPError, KeyError, ValueError) as error:
                print(title, error)
    print("Indexed", len(cache))
