# legacy-to-fastapi

[![CI](https://github.com/4upokabra/legacy-to-fastapi/actions/workflows/ci.yml/badge.svg)](https://github.com/4upokabra/legacy-to-fastapi/actions/workflows/ci.yml)
[![Migration rehearsal](https://github.com/4upokabra/legacy-to-fastapi/actions/workflows/rehearsal.yml/badge.svg)](https://github.com/4upokabra/legacy-to-fastapi/actions/workflows/rehearsal.yml)

Перенос модуля рейтинга видео с Perl/Mojolicious на FastAPI без остановки продакшена, по шаблону **strangler fig**.

У легаси-модуля нет документации, есть только код 2014 года и комментарии вида `# ticket #4471`. По этому рейтингу партнёры сортируют ленты, поэтому задача «перенести один в один», а не «переписать красиво».

**Стек:** Perl 5 + Mojolicious (легаси), Python 3.12 + FastAPI + asyncpg (новый сервис), PostgreSQL, Nginx, pytest, Docker Compose, GitHub Actions.

## Как устроено

```mermaid
flowchart LR
    C[Клиенты] --> N[nginx<br/>routing.conf]
    N -->|legacy / доля %| L[Perl<br/>Mojolicious]
    N -->|new / доля %| F[FastAPI]
    N -. mirror: копия чтений .-> F
    F -. тот же as_of .-> L
    L --> DB[(Postgres<br/>videos, legacy_ratings)]
    F --> DB2[(ratings,<br/>shadow_mismatches)]
    F -. dual write .-> DB
```

Этапы:
1. **Golden master.** 1028 входов прогоняются через сам Perl-код, его выходы — эталон ([tests/golden/](tests/golden/)). CI на каждом изменении перегенерирует эталон Perl-ом.
2. **Порт.** [ratings/compat.py](ratings/compat.py) воспроизводит каждую странность и проходит все 1028 кейсов.
3. **Shadow.** Nginx отдаёт копию каждого чтения (`mirror`) в новый сервис. Тот спрашивает Perl с тем же `as_of`, сравнивает ответы по смыслу и пишет расхождения в `shadow_mismatches`.
4. **Canary.** Доля видео (хэш URI) уходит в новый сервис: 1% → 10% → 50% → 100%.
5. **Dual write.** Новая джоба пересчёта пишет в новую и старую схемы одной транзакцией. Скрипт сверки проверяет таблицы построчно.
6. **Откат одной командой**: `make rollback`, около 0.3 секунды.

Подробный план с критериями перехода, известными отличиями и чек-листом отката: **[docs/MIGRATION.md](docs/MIGRATION.md)**.

## Что нашлось в легаси-коде

| Поведение | Пример | Откуда |
|---|---|---|
| Строка в числовом контексте берёт числовой префикс | `"1,234"` → **1** просмотр, рейтинг −36.34 | колонка `views varchar` после CSV-импорта 2013 года |
| Отсечение вместо округления | `int(x * 100) / 100` | — |
| Лайков не больше, чем просмотров | 500 лайков при 10 просмотрах → 10 | `# bots` |
| Дизлайки весят вдвое, если их больше лайков | — | `# ticket #4471` |
| ×1.5 для видео младше 6 часов | граница 5.99 / 6 | `# fresh` |
| `promo_` не ниже 3, регистрозависимо, до расчёта tier | `PROMO_x` правило не получает | «письмо от M. 12.03.2015» |
| Падение на отрицательных просмотрах | `Can't take log of -4` → HTTP 500 | битые строки импорта |

Насколько важна точность порта (проверено на тех же 1026 кейсах):

| Наивное «улучшение» | Расхождений |
|---|---|
| `round()` вместо отсечения | **317** |
| «правильно» разобрать `"1,234"` как 1234 | **39** |

## Результаты репетиции

Workflow **Migration rehearsal** прогоняет всю миграцию на compose-стеке с 2000 видео ([docs/rehearsal/](docs/rehearsal/)):

| Проверка | Результат |
|---|---|
| Golden master | 1028 / 1028 кейсов совпадают с Perl |
| Shadow, 3000 запросов | 2975 совпадений, 25 известных отличий (500 → 422 на битых строках), **0 расхождений** |
| Canary 1% / 10% / 50% / 100% | 31 / 263 / 1333 / 3000 запросов на новом сервисе, ответы те же |
| Откат | **328 мс**, после него 500 из 500 запросов обслужил Perl |
| Сверка таблиц после пересчёта | 1980 = 1980 строк, **0 расхождений** |
| Сверка после dual write | 1980 = 1980 строк, **0 расхождений** |

## Запуск

```bash
docker compose up -d --build     # Postgres, Perl-сервис, FastAPI, nginx на :8080
docker compose run --rm seed     # 2000 видео с легаси-странностями

curl -i localhost:8080/rating/video_00042     # X-Route: legacy
make shadow                                   # + копия в новый сервис
make canary PERCENT=10
make new
make rollback                                 # всё обратно в Perl
python scripts/shadow_report.py
python scripts/reconcile.py
```

Полная репетиция: `make rehearsal` (нужны Docker и `pip install -e .`).

Тесты: `pip install -e ".[dev]" && make lint test`:
- 1028 golden-кейсов;
- разбор чисел как в Perl;
- API и shadow-сравнение с respx вместо легаси;
- интеграционные тесты на Postgres: dual write, возраст в целых часах.

Перегенерировать эталон из Perl: `make golden`.

## Что бы улучшил дальше

- **Записывать настоящий трафик** (access log) и прогонять его через golden master вместо синтетических входов: в проде встретятся комбинации, о которых никто не подумал.
- **Shadow для записи**: пересчёт в теневую таблицу по расписанию и автоматическая сверка, а не ручной запуск.
- **Флаг в конфиг-сервисе** (Unleash, LaunchDarkly) вместо перерендера nginx: процент по пользователю или партнёру и мгновенное выключение без доступа к серверу.
- **Алерт на shadow**: `shadow_checks_total{result="mismatch"} > 0` в Prometheus останавливает раскатку.
- **Исправить данные**, а не формулу: после миграции починить `views` в `videos` (колонка `bigint`) отдельным, видимым партнёрам изменением.

## К собесу

Как читать чужой код без документации, golden master, dual write, shadow traffic, откат без потери данных: [docs/INTERVIEW.md](docs/INTERVIEW.md).
