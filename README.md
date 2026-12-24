<div align="center">

# act

**Голосовой AI-персонаж для Twitch-стрима и диалога с создателем**

[![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![uv](https://img.shields.io/badge/uv-package%20manager-DE5FE9)](https://docs.astral.sh/uv/)
[![Platform](https://img.shields.io/badge/Platform-Windows-0078D6?logo=windows&logoColor=white)](#)
[![Status](https://img.shields.io/badge/Status-MVP%20%2B%20STT-orange)](#)

</div>

---

**act** — экспериментальный голосовой AI-аватар. Он читает Twitch-чат, отвечает голосом через локальный TTS, управляет внешним аватаром по WebSocket и умеет слушать микрофон создателя: распознаёт речь, отвечает на неё и на время диалога ставит Twitch-чат на паузу.

> **Статус:** MVP «Twitch-чат → LLM → голос» + STT/Talk mode. Проект экспериментальный: часть интеграций требует ручной настройки, см. [Ограничения](#-ограничения).

## ✨ Возможности

- **Twitch-чат** — анонимное подключение по IRC over TLS, чтение канала `#OOOMkilled` (меняется в `adapters/chat/twitch.py`).
- **Фильтрация сообщений** — отсекает ботов, команды `!`, ссылки, спам, слишком короткие/длинные сообщения и реакции вроде `хаха`/`xd`.
- **Голосовой ввод (STT)** — микрофон → Silero VAD (собственный ONNX-раннер, **без `torch`**) → GigaAM-v3 (`onnx-asr`), русская речь. Фразы с «эм/э-э/ну/типа/короче/значит» на конце не отправляются сразу, а склеиваются со следующей частью.
- **Talk mode** — режим «слушаю только тебя»: включается командой `talk`, микрофон активен, новые сообщения Twitch игнорируются.
- **LLM-ответы** — потоковый запрос к Ollama (`gemma3:12b` по умолчанию) через `/api/chat`, короткая память диалога на 10 сообщений.
- **Прокси только для LLM** — опциональный `OLLAMA_PROXY` в `.env`; локальные сервисы (Redis, аватар, Twitch, STT, аудио) идут напрямую. Некорректный адрес прокси игнорируется с warning; при недоступном прокси на прогреве выполняется попытка подключиться напрямую.
- **Локальный TTS** — русский Silero TTS через ONNX Runtime, голос `xenia`, без GPU и без `torch`.
- **Вывод звука** — ресемплинг под частоту устройства, mono → stereo, вывод в **VB-Audio Hi-Fi Cable** (WASAPI) для OBS / VRChat / Discord.
- **Действия из ответа** — тег `[ACTION: tool arg]` в начале ответа LLM, реестр допустимых инструментов и `Executor`. Сейчас подключён `set_avatar` → WebSocket аватара (`happy`, `sad`, `angry`, `neutral`, `talking`).
- **Сервис субтитров** — отдельный `SubtitleService`: получает события начала/конца фразы от `TTSPlayer`, хранит текущий субтитр и отдаёт его подписчикам (`subscribe()`). Сейчас пишет события в DEBUG-лог; UI/WebSocket-рендерер можно подключить позже.
- **Пульт `remote`** — Redis pub/sub + терминал (`L/S/M/Q`, русская раскладка, `Ctrl+C` для выхода) и глобальные клавиши из любого окна: `Home`, `End`, `PgUp`, `PgDn`, AI-кнопка `vk 255`.
- **Redis опционален** — `act` работает без Redis; фоновый слушатель делает 5 попыток подключения с интервалом 3 секунды и после этого продолжает работу без пульта.
- **Логи** — Loguru, отдельный файл на каждый запуск в `logs/ГГГГ-ММ-ДД/`.

## 🧩 Как это работает

```mermaid
flowchart LR
    subgraph INPUT["Вход"]
        TW["Twitch-чат<br/>#OOOMkilled"]
        MIC["Микрофон<br/>создатель"]
    end

    TW --> TC["TwitchChat<br/>IRC + очередь"]
    TC --> FL["Фильтр"]
    FL --> BR["Brain<br/>промпт + контекст"]

    MIC --> VAD["Silero VAD ONNX<br/>без torch"]
    VAD --> STT["GigaAM-v3<br/>onnx-asr"]
    STT -->|"Talk mode"| BR

    BR <--> LLM["Ollama / Colab<br/>gemma3:12b"]
    BR -->|"предложения"| TTS["TTSPlayer"]
    TTS --> SI["Silero TTS<br/>ONNX, RU"]
    SI --> AO["AudioOutput"]
    AO --> VB["VB-Cable Input"]
    VB --> APP["OBS / VRChat / Discord"]

    BR -.->|"ACTION"| EX["Executor"]
    EX -.-> AV["Аватар<br/>WebSocket"]

    TTS -.->|"события фраз"| SUB["SubtitleService"]
    SUB -.-> UI["Будущий UI / OBS"]

    REM["remote.py<br/>терминал + Home/End/PgUp/PgDn/255"] --> RD[("Redis<br/>опционально")]
    RD --> CTRL["StreamController"]
    CTRL -.->|"talk / skip / mute / stop"| TTS
    CTRL -.-> STT
    CTRL -.-> BR
```

Подробное описание пайплайна — в [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md), схема — [`docs/pipeline.svg`](docs/pipeline.svg).

## 🚀 Быстрый старт

### Что нужно

| Компонент | Обязательно | Комментарий |
|---|---|---|
| Windows 10/11 | да | WASAPI, VB-Cable, `pycaw`, `msvcrt` |
| Python 3.14 | да | указан в `.python-version` |
| [uv](https://docs.astral.sh/uv/) | да | установка зависимостей и запуск |
| [VB-Audio Hi-Fi Cable](https://vb-audio.com/Cable/) | да | устройство `HI-FI CABLE INPUT` |
| Ollama в Google Colab | да | LLM + Cloudflare Tunnel |
| Микрофон | для STT | выбирается автоматически (устройство ввода по умолчанию) |
| Redis | нет | только для пульта `remote.py`; без него `act` работает |
| Клиент аватара | нет | WebSocket `ws://127.0.0.1:55402` |
| HTTP-прокси для Colab | нет | опционально: `OLLAMA_PROXY=http://127.0.0.1:10809` |

### 1. Установка

```powershell
git clone <URL-репозитория> act
cd act
uv sync
```

TTS и STT работают на ONNX Runtime, **`torch` не устанавливается**:

- VAD-модель `silero_vad.onnx` уже лежит в `src/act/core/stt/assets/`;
- GigaAM-v3 загружается через `onnx-asr` (при первом запуске может скачиваться).

> Запускайте команды из корня проекта: путь к ONNX-модели Silero в `config/tts.yaml` относительный.

### 2. Запуск LLM в Colab

1. Откройте [`google_colab.ipynb`](google_colab.ipynb) в Google Colab и выберите GPU (T4).
2. Выполните ячейки: установка Ollama → `ollama serve` → `ollama pull gemma3:12b` → FastAPI-прокси на `:11435` → Cloudflare Tunnel.
3. Скопируйте URL вида `https://....trycloudflare.com`.
4. Создайте `.env` в корне:

```env
OLLAMA_BASE_URL=https://....trycloudflare.com
# Если Colab доступен только через локальный HTTP-прокси (например, Happ :10809):
OLLAMA_PROXY=http://127.0.0.1:10809
```

Проверка туннеля: `https://....trycloudflare.com/api/tags` должен вернуть JSON со списком моделей.

### 3. Запуск act

```powershell
uv run act
```

Ожидаемый порядок в логе:

```text
TTS: выбран движок 'silero'
SileroEngine: загружен (silero_onnx, sr=48000)
TTSPlayer: запущен (engine=silero)
STTListener: готов (...)
Brain.start: Успешно
TwitchChat подключён, слушаю
```

Остановка — `Ctrl+C`, сервисы завершаются штатно.

### 4. STT, Talk mode и слова-связки

STT запускается вместе с приложением, но микрофон по умолчанию **выключен**. Включить прослушивание можно командой `talk`:

- в терминале пульта: клавиша `L`;
- глобально (пока запущен `remote.py`): `Home` или AI-кнопка ноутбука (`vk 255`);
- вручную в Redis: `PUBLISH act:control talk`.

Что происходит в Talk mode:

- микрофон выбирается автоматически (устройство ввода по умолчанию); при необходимости `mic_index` можно задать в `src/act/core/stt/listener.py`;
- Silero VAD ONNX выделяет речь (порог `0.55`, тишина `700 мс`) и ресемплит аудио в 16 кГц;
- GigaAM-v3 распознаёт русскую речь;
- если фраза заканчивается словом-связкой (`эм`, `э-э`, `э-э-э`, `мм`, `м-м`, `а-а`, `ну`, `типа`, `короче`, `значит`), она не отправляется сразу — ждём продолжения;
- знаки препинания в список слов не входят: хвостовая пунктуация от GigaAM отрезается отдельно перед проверкой;
- готовый склеенный промпт уходит в `Brain` с пометкой `source=creator`;
- новые сообщения Twitch игнорируются, пока Talk mode включён;
- при повторном нажатии микрофон выключается, текущий ответ договаривается, `act` возвращается к чату.

Ручная проверка STT:

```powershell
uv run python test_stt.py
```

Скрипт использует ту же логику VAD/hesitation и печатает итоговый промпт только после завершения фразы.

### 5. Пульт `remote` и горячие клавиши

Запустите Redis (опционально) и в отдельном терминале:

```powershell
uv run remote
```

Терминал пульта:

| Клавиша | Команда | Действие |
|---|---|---|
| `L` / `д` | `talk` | включить / выключить Talk mode (микрофон) |
| `S` / `ы` | `skip` | оборвать текущую фразу и очистить очередь TTS |
| `M` / `ь` | `mute` | выключить / включить звук |
| `Q` / `й` | `stop` | остановить / возобновить приём сообщений в LLM |
| `Ctrl+C` / `Esc` | — | выход из пульта (работает в терминале пульта) |

Глобальные клавиши (из любого окна, пока `remote.py` запущен):

| Клавиша / кнопка | Команда |
|---|---|
| `Home`, AI-кнопка ноутбука (`vk 255`) | `talk` |
| `End` | `skip` |
| `PageUp` | `mute` |
| `PageDown` | `stop` |

Особенности:

- `Ctrl+C` намеренно не является глобальной горячей клавишей — только выход из терминала пульта.
- AI-кнопка `vk 255` зависит от ноутбука/драйвера; если Windows не передаёт её в `pynput`, используйте `Home`.
- Для глобальных клавиш нужен `pynput` — он уже в зависимостях проекта.
- Redis нужен только для доставки команд. Если Redis нет, `act` запускает фоновый слушатель, делает **5 попыток с интервалом 3 секунды**, пишет warning и продолжает работать без пульта. Если Redis поднялся позже — перезапустите `act`.

Пример запуска Redis через Docker:

```powershell
docker run -d --name act-redis -p 127.0.0.1:6379:6379 --restart unless-stopped redis:7-alpine
```

### 6. Аватар (опционально)

`AvatarClient` подключается к WebSocket-клиенту аватара (по умолчанию `ws://127.0.0.1:55402?n=LatencyTest`). Если аватар не запущен, `act` продолжает работать — команды `set_avatar` просто некому отправить. Состояния: `happy`, `sad`, `angry`, `neutral`, `talking`.

## 🌐 Прокси для Colab

`OLLAMA_PROXY` используется **только** в `LLMClient` для запросов к Ollama. Twitch, Redis, WebSocket аватара, STT и аудио работают напрямую.

Поддерживаются только `http://` и `https://`. Значения `off`, `none`, `direct`, `0` или пустая строка отключают прокси. Некорректный формат (например, `127.0.0.1:10809` без схемы или `socks5://...`) логируется как warning и игнорируется. Если прокси недоступен при прогреве модели, выполняется одна попытка подключиться напрямую.

Если VPN (Happ и т.п.) включён в режиме TUN, он может перехватывать весь трафик Windows и ломать системный DNS, но `127.0.0.1`/`localhost` остаются доступны. Тогда удобно держать Happ в режиме локального HTTP-прокси (порт `10809`) и указывать его только в `OLLAMA_PROXY`.

## ⚙️ Конфигурация

| Что | Где |
|---|---|
| Характер персонажа и правила действий | `config/system.yaml` |
| TTS-движок, голос, аудиопараметры | `config/tts.yaml` |
| Адрес LLM | `.env` → `OLLAMA_BASE_URL` |
| Прокси только для LLM | `.env` → `OLLAMA_PROXY` (`off`/пусто — без прокси) |
| Модель LLM (`gemma3:12b`) | `src/act/services/brain.py` + `google_colab.ipynb` |
| Twitch-канал (`#OOOMkilled`) | `src/act/adapters/chat/twitch.py` → `CHAN` |
| Индекс микрофона, VAD-порог/тишина | `src/act/core/stt/listener.py` (микрофон по умолчанию — авто) |
| Путь к VAD-модели | `src/act/core/stt/vad.py` / env `SILERO_VAD_MODEL` |
| URL аватара | `src/act/adapters/avatar_ws.py` |
| URL и канал Redis | `src/act/adapters/redis_control.py`, `src/act/remote.py` |
| Горячие клавиши | `src/act/remote.py` |

## 🗂 Структура проекта

```text
act/
├─ src/act/
│  ├─ main.py                     точка входа
│  ├─ remote.py                   пульт: терминал + глобальные клавиши (pynput) + Redis
│  ├─ check_llm.py                ручная проверка связи с LLM
│  ├─ pipeline/
│  │  └─ stream_loop.py           сборка сервисов + главный цикл
│  ├─ adapters/
│  │  ├─ chat/twitch.py           Twitch IRC-клиент
│  │  ├─ avatar_ws.py             WebSocket-клиент аватара
│  │  └─ redis_control.py         приём команд из Redis (5 попыток, потом без пульта)
│  ├─ filter/filter_twitch_chat.py фильтр чата
│  ├─ services/
│  │  ├─ brain.py                 очередь, промпт, LLM → TTS/ACTION
│  │  ├─ tts_player.py            очередь фраз + события субтитров
│  │  └─ subtitles.py             SubtitleService
│  └─ core/
│     ├─ llm.py                   потоковый клиент Ollama + OLLAMA_PROXY
│     ├─ context.py               память диалога
│     ├─ controller.py            talk / mute / skip / stop
│     ├─ stt/
│     │  ├─ listener.py           STTListener: VAD + GigaAM + слова-связки
│     │  ├─ vad.py                Silero VAD ONNX без torch
│     │  └─ assets/silero_vad.onnx
│     ├─ audio/output.py          VB-Cable + ресемплинг
│     ├─ tools/                   реестр и исполнитель действий
│     ├─ tts/                     Silero / Kokoro / fallback
│     └─ setup_loguru.py          настройка логов
├─ config/                        system.yaml, tts.yaml
├─ docs/                          HOW_IT_WORKS.md, pipeline.svg
├─ packages/silero-tts-onnx/      вендорный Silero TTS (ONNX)
├─ google_colab.ipynb             Ollama + прокси + туннель
├─ test_stt.py                    ручной тест VAD + GigaAM + склейки фраз
├─ test_avatar.py                 ручной замер задержки аватара
├─ test_0.py                      старый ручной пульт (функции перенесены в remote.py)
├─ TODO.md                        аудит и бэклог
└─ pyproject.toml
```

## 🧪 Ручные проверки

Это не автотесты, а отдельные скрипты для отладки:

- **Только LLM:** `uv run python -m act.check_llm`. Если `.env` не подхватился, задайте вручную: `$env:OLLAMA_BASE_URL = "https://....trycloudflare.com"`.
- **Только STT:** `uv run python test_stt.py` — слушает микрофон, использует ту же VAD/hesitation-логику, печатает итоговый промпт.
- **Задержка аватара:** `uv run python test_avatar.py` — шлёт `talking`/`neutral` и меряет задержку (порт в скрипте может отличаться от `AvatarClient`).

## 🗺 Статус и роадмап

- [x] Чтение Twitch-чата и фильтрация
- [x] Потоковый LLM-ответ + контекст
- [x] Локальный Silero TTS + вывод в VB-Cable
- [x] Ветка `ACTION` + `Executor` + `set_avatar` через WebSocket
- [x] Сервис событий субтитров (`SubtitleService`)
- [x] Redis-пульт `talk / skip / mute / stop` (5 попыток, потом без пульта)
- [x] STT на Silero VAD ONNX + GigaAM-v3 без `torch`
- [x] Talk mode и склейка фраз со словами-связками (`эм`, `э-э`, `ну`…)
- [x] Пульт `remote.py`: терминал + глобальные клавиши, `Ctrl+C` в терминале
- [x] `OLLAMA_PROXY` только для LLM с валидацией и fallback напрямую
- [x] Логирование и штатная остановка
- [ ] Рендерер субтитров (консоль / окно / OBS / WebSocket)
- [ ] `play_sound` и другие действия
- [ ] Долговременная память и инициатива для режима компаньона
- [ ] Автопереподключение Twitch / аватара, повторные попытки LLM
- [ ] Автотесты и CI

## ⚠️ Ограничения

- **Только Windows**: аудио завязано на WASAPI/VB-Cable, пульт `remote.py` — на `msvcrt`.
- **STT работает через ONNX**: собственный Silero VAD ONNX-раннер `core/stt/vad.py` + `onnx-asr`/GigaAM-v3, `torch` в рантайме не нужен; распознаётся русская речь; микрофон выбирается автоматически.
- **Redis опционален, но без него нет пульта**: после 5 неудачных попыток (интервал 3 с) слушатель перестаёт пытаться; если Redis появится позже — нужен перезапуск `act`.
- **`Ctrl+C` в пульте** работает только когда активно окно терминала `remote.py`; AI-кнопка `vk 255` может не приходить в `pynput` на некоторых ноутбуках — тогда используйте `Home`.
- **Прокси только для LLM**: `OLLAMA_PROXY` действует лишь на `LLMClient`; при отключённом Happ прямой доступ к Colab может не работать из-за блокировок/DNS.
- **Talk mode**: при включении прерывается текущий ответ и очищается очередь TTS; новые сообщения Twitch игнорируются. Очередь Brain и старые сообщения требуют отдельной проверки (см. `TODO.md`).
- **Субтитры — пока события**: `SubtitleService` пишет их в DEBUG-лог и отдаёт подписчикам, готового окна/оверлея нет.
- **`play_sound` пока не реализован**: инструмент описан в промпте и реестре, но `Executor` умеет только `set_avatar`.
- **Ответы последовательные**: один ответ за раз, между ответами пауза 2 секунды; при переполнении очереди Brain старые сообщения отбрасываются.
- **Нет автопереподключения** у Twitch-клиента и аватара; при обрыве нужен перезапуск.
- **Colab-туннель**: URL меняется при каждом запуске Colab; модель `gemma3:12b` скачивается заново, если диск не сохранён.
- **Silero TTS — только русский**: латиница и эмодзи вырезаются при подготовке текста.
- **Автотестов пока нет**: ручные скрипты не заменяют pytest/CI; список известных проблем — в [`TODO.md`](TODO.md).

## 📚 Документация

- [Как устроен проект: пайплайн простыми словами](docs/HOW_IT_WORKS.md)
- [Визуальная схема пайплайна](docs/pipeline.svg)
- [Аудит, баги и бэклог](TODO.md)
