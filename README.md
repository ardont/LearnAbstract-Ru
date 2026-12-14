# LearnAbstract

**Сложное становится понятным, когда объясняют на твоём языке.**

Почему мяч летит по дуге? Сколько восьмых в такте? Школьнику часто проще начать с интересного вопроса, чем с определения. LearnAbstract связывает его вопрос с учебным материалом, показывает модель и предлагает проверить себя.

[Как провести демонстрацию](DEMO_GUIDE.md) · [Документация](docs/README.md) · [Локальный запуск](#запуск) · [Стенд предыдущей версии](https://learnabstract.89.125.169.180.sslip.io:9443/)

![Кабинет ученика с графиком и чатом](screenshots/student.png)

## Один урок с двух сторон

Ученик меняет класс и увлечение, сравнивает разбор с первоисточником и видит, где ошибся. Репетитор учитывает предыдущий вопрос и результат последней попытки. В режиме сравнения один и тот же вопрос уходит модели с материалами и без них.

Учитель видит активность, ответы и темы, к которым стоит вернуться. В расчёт точности входят только сданные задания. На снимке показаны действия демонстрационных профилей.

![Кабинет преподавателя](screenshots/teacher.png)

| От учебника до практики | |
| --- | --- |
| [![Пример из учебника](screenshots/lesson.png)](screenshots/lesson.png) | [![Проверка ответа](screenshots/quiz.png)](screenshots/quiz.png) |
| Разбор по шагам и формулы | Задание с обратной связью |
| [![Источники](screenshots/sources.png)](screenshots/sources.png) | [![Библиотека](screenshots/library.png)](screenshots/library.png) |
| Фрагменты и ссылки на страницы | Поиск по книгам и загрузка PDF |

[Выбор профиля](screenshots/profiles.png) · [Музыкальные дроби](screenshots/music.png) · [Тёмная тема](screenshots/student-dark.png) · [Мобильный экран](screenshots/mobile.png)

## Как устроен урок

```mermaid
flowchart LR
  Web[Кабинет ученика] --> Core[FastAPI Core]
  MAX[Бот MAX] --> Core
  Core --> Studio[Учебная сессия]
  Core --> Kafka --> ML[ML Service]
  Core -->|HTTP| ML
  Studio --> A[Учебники и статьи]
  Studio --> B[Интересы и механики]
  A --> Context[Контекст урока]
  B --> Context
  Context --> Model[Облачная модель]
  Model --> Lesson[Разбор и тренажёр]
  Studio -->|Офлайн| Lesson
  Lesson --> Quiz[Проверка через FSM]
  Quiz --> DB[(PostgreSQL или SQLite)]
  DB --> Teacher[Кабинет учителя и CSV]
```

- **Интерфейс** · HTML, CSS, JavaScript, SVG, KaTeX, markdown-it, Lucide и Onest. Шрифты, иконки и рендереры хранятся локально.
- **Сервер** · Python 3.11, FastAPI, SQLAlchemy, PostgreSQL, SQLite, Redis, Kafka и HTTPX.
- **Поиск** · pypdf, BM25 для загруженных PDF, SQLite FTS5 для книг OpenStax. Увлечения и учебные материалы подбираются отдельно.
- **Проверка** · восемь интерактивных моделей, тематические задания и контроль актуальности попытки. Для свободного вопроса упражнение доступно при совпадении с темой.

## Запуск

В PowerShell из папки, где хотите разместить проект, выполните команды ниже. Для уже открытой рабочей копии начните с создания окружения.

```powershell
git clone --branch codex/premium-classrooms https://github.com/ardont/LearnAbstract-Ru.git
Set-Location LearnAbstract-Ru
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

В локальном `.env` задайте свой `TEACHER_USER` и новый `TEACHER_PASSWORD` для входа в кабинет преподавателя. Для генерации настройте `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_TIMEOUT` и `DEMO_MODE=false`. Не добавляйте ключи в Git. Без ключа доступны локальные разборы и тренажёры.

```powershell
.\.venv\Scripts\python.exe -m scripts.fetch_algebra
.\.venv\Scripts\python.exe -m uvicorn services.core_service.main:app --host 127.0.0.1 --port 8765
```

Первая команда скачивает четыре книги от издателя, проверяет SHA-256 и создаёт локальные поисковые индексы. Загрузка занимает около 308 МБ. Для быстрого старта эту команду можно пропустить. Тогда в библиотеке сохранятся ссылки на оригиналы и подготовленные задания. Выборочная загрузка доступна через `--profile leo`, `ira`, `max` или `aya`.

Откройте [главную](http://127.0.0.1:8765/), [уроки](http://127.0.0.1:8765/student), [библиотеку](http://127.0.0.1:8765/library), [демокласс](http://127.0.0.1:8765/class-demo) или [кабинет учителя](http://127.0.0.1:8765/teacher).

Сервер использует локальную SQLite при недоступности PostgreSQL. Отдельная конфигурация `docker compose -f compose.studio.yml up --build` запускает веб-приложение с именованным томом. Основной `docker-compose.yml` содержит инфраструктуру для сервисов. Подробности приведены в [описании архитектуры](docs/02_architecture_overview.md).

## Репозиторий

| Каталог | Содержимое |
| --- | --- |
| [services/core_service](services/core_service) | API, кабинеты, сессии, библиотека и аналитика |
| [services/ml_service](services/ml_service) | Поиск, аналогии, клиент модели и проверки |
| [services/bot_service](services/bot_service) | Интеграция MAX |
| [shared](shared) | Контракты событий и общие функции |
| [scripts](scripts) | Подготовка материалов и эксперименты |
| [tests](tests) | Регрессионные и интеграционные проверки |

## Проверка

```powershell
$env:DEMO_MODE = 'true'
$env:DATABASE_URL = 'sqlite+aiosqlite:///./checks.db'
$env:SQLITE_URL = $env:DATABASE_URL
.\.venv\Scripts\python.exe -m pytest -q tests -rs
```

Для сетевого теста нужен Kafka. Проводите проверку в отдельном терминале и с тестовой БД. [Протокол демонстрации и ограничения](DEMO_GUIDE.md) описывают рабочие сценарии и границы текущей версии.

## Команда и лицензии

Firstapp · Элиза Акмаева — продукт и аналитика, Рамис Хайрутдинов — веб-приложение и MAX, Сергей Шибаев — ML и поиск, Наталья Семенова — методика обучения.

Код опубликован под [MIT](LICENSE). У встроенных библиотек и шрифтов [собственные лицензии](services/core_service/web/assets). Книги [OpenStax](https://openstax.org/) загружаются напрямую у издателя. © Rice University, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Пересказы материалов книг в уроках распространяются на тех же условиях. Access for free at openstax.org. У фрагментов Википедии в [индексе](data/studio.json) указаны редакции и атрибуция.
