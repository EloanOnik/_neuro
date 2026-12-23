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

> **Статус:** MVP «Twitch-чат → LLM → голос» + STT в режиме диалога с создателем. Проект экспериментальный: часть интеграций требует ручной настройки, см. [Ограничения](#-ограничения).

## ✨ Возможности

- **Twitch-чат** — анонимное подключение по IRC over TLS, чтение выбранного канала.
- **Фильтрация сообщений** — отсекает ботов, команды `!`, ссылки, спам, слишком короткие/длинные сообщения и реакции вроде `хаха`/`xd`.
- **Голосовой ввод (STT)** — микрофон → Silero VAD → GigaAM-v3 (`onnx-asr`), русская речь, склейка фраз с незаконченными словами-паразитами («эм», «мм», «ну» и т.п.).
- **Talk mode** — отдельный режим «слушаю только тебя»: по команде с пульта или горячей клавише включается микрофон, Twitch-чат игнорируется, накопленная очередь чата сбрасывается.
- **LLM-ответы** — потоковый запрос к Ollama (`gemma3:12b` по умолчанию) через `/api/chat`, короткая память диалога на 10 сообщений.
- **Локальный TTS** — русский Silero TTS через ONNX Runtime, голос `xenia`, без GPU.
- **Вывод звука** — ресемплинг под частоту устройства, mono → stereo, вывод в **VB-Audio Hi-Fi Cable** (WASAPI) для OBS / VRChat / Discord.
- **Действия из ответа** — тег `[ACTION: tool arg]` в начале ответа LLM, реестр допустимых инструментов и `Executor`. Сейчас подключён `set_avatar` → WebSocket аватара (`happy`, `sad`, `angry`, `neutral`, `talking`).
- **Сервис субтитров** — отдельный `SubtitleService`: получает события начала/конца фразы от `TTSPlayer`, хранит текущий субтитр и отдаёт его подписчикам (`subscribe()`). Сейчас пишет события в DEBUG-лог; UI/WebSocket-рендерер можно подключить позже.
- **Удалённый пульт** — Redis pub/sub + консольный `remote.py` (`L` talk, `S` skip, `M` mute, `Q` stop/resume).
- **Глобальные горячие клавиши** — `test_0.py` на `pynput`: AI-кнопка / Home / кнопка «назад» на мыши → Talk mode, End → Skip и т.д.
- **Логи** — Loguru, отдельный файл на каждый запуск в `logs/ГГГГ-ММ-ДД/`.

## 🧩 Как это работает

```mermaid
flowchart LR
    subgraph INPUT["Вход"]
        TW["Twitch-чат"]
        MIC["Микрофон<br/>создатель"]
    end

    TW --> TC["TwitchChat<br/>IRC + очередь"]
    TC --> FL["Фильтр"]
    FL --> BR["Brain<br/>промпт + контекст"]

    MIC --> VAD["Silero VAD"]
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

    REM["remote.py / hotkeys"] --> RD[("Redis")]
    RD --> CTRL["StreamController"]
    CTRL -.->|"talk / skip / mute / stop"| TTS
    CTRL -.-> STT
    CTRL -.-> BR
```

Подробное описание базового пайплайна — в [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md), схема — [`docs/pipeline.svg`](docs/pipeline.svg).

## 🚀 Быстрый старт

### Что нужно

| Компонент | Обязательно | Комментарий |
|---|---|---|
| Windows 10/11 | да | WASAPI, VB-Cable, `pycaw`, `msvcrt` |
| Python 3.14 | да | указан в `.python-version` |
| [uv](https://docs.astral.sh/uv/) | да | установка зависимостей и запуск |
| [VB-Audio Hi-Fi Cable](https://vb-audio.com/Cable/) | да | устройство `HI-FI CABLE INPUT` |
| Ollama в Google Colab | да | LLM + Cloudflare Tunnel |
| Микрофон | для STT | индекс устройства сейчас задаётся в `listener.py` (по умолчанию `19`) |
| `onnx-asr` | для STT | **сейчас не указан в `pyproject.toml`**, установите отдельно |
| Redis | нет | для пульта `remote.py` и горячих клавиш `test_0.py` |
| Клиент аватара | нет | WebSocket `ws://127.0.0.1:55402` |

### 1. Установка

```powershell
git clone <URL-репозитория> act
cd act
uv sync
```

STT-зависимость, которой пока нет в `pyproject.toml`:

```powershell
uv add onnx-asr
```

> Без `onnx-asr` `uv run act` упадёт на импорте `act.core.stt.listener`, даже если Talk mode не используется.
> Запускайте команды из корня проекта: путь к ONNX-модели Silero в `config/tts.yaml` относительный.

При первом запуске STT скачаются/загрузятся модели Silero VAD и GigaAM-v3 (`gigaam-v3-e2e-rnnt`), поэтому старт может занять время.

### 2. Запуск LLM в Colab

1. Откройте [`google_colab.ipynb`](google_colab.ipynb) в Google Colab и выберите GPU (T4).
2. Выполните ячейки по порядку: установка Ollama → `ollama serve` → `ollama pull gemma3:12b` → FastAPI-прокси на `:11435` → Cloudflare Tunnel.
3. Скопируйте выданный URL вида `https://....trycloudflare.com`.
4. Создайте `.env` в корне проекта:

```env
OLLAMA_BASE_URL=https://....trycloudflare.com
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

### 4. STT и Talk mode

STT запускается вместе с приложением, но микрофон по умолчанию **выключен**. Включить прослушивание можно командой `talk`:

- с консольного пульта: клавиша `L`;
- с глобальных горячих клавиш: AI-кнопка ноутбука / `Home` / кнопка «назад» на мыши (`test_0.py`);
- вручную в Redis: `PUBLISH act:control talk`.

Что происходит в Talk mode:

- Silero VAD выделяет речь (порог `0.55`, тишина `700 мс`) и ресемплит аудио в 16 кГц;
- GigaAM-v3 распознаёт русскую речь;
- если фраза заканчивается на «эм/мм/ну/типа/короче/значит», она не отправляется сразу — слушаем продолжение;
- готовый промпт уходит в `Brain` с пометкой `source=creator`, очередь Twitch-чата очищается;
- входящие сообщения Twitch игнорируются, пока Talk mode включён;
- при повторном нажатии микрофон выключается, текущий ответ договаривается, и `act` возвращается к чату.

Индекс микрофона по умолчанию — `19` (встроенный микрофон WASAPI, 48 кГц, 2 канала). Поменяйте `mic_index` в `src/act/core/stt/listener.py` под своё устройство.

### 5. Удалённый пульт (опционально)

Запустите Redis на `localhost:6379` и в отдельном терминале:

```powershell
uv run remote
```

| Клавиша `remote.py` | Команда в Redis | Действие |
|---|---|---|
| `L` | `talk` | включить / выключить Talk mode (микрофон) |
| `S` | `skip` | оборвать текущую фразу и очистить очередь TTS |
| `M` | `mute` | выключить / включить звук |
| `Q` | `stop` | остановить приём сообщений в LLM / возобновить |

> Сейчас `remote.py` использует `msvcrt` и надёжно работает в английской раскладке.

#### Глобальные горячие клавиши (`test_0.py`)

Альтернатива консольному пульту — отдельный скрипт с `pynput` и Redis:

```powershell
uv run test_0.py
```

| Клавиша / кнопка | Команда |
|---|---|
| AI-кнопка ноутбука (`vk 255`), `Home`, мышь «назад» (X1) | `talk` |
| `End`, мышь «вперёд» (X2) | `skip` |
| `PageUp` | `mute` |
| `PageDown` | `stop` |

Для запуска нужны Redis и пакет `pynput` (указан в inline-зависимостях скрипта).

### 6. Аватар (опционально)

`AvatarClient` подключается к WebSocket-клиенту аватара (по умолчанию `ws://127.0.0.1:55402?n=LatencyTest`). Если аватар не запущен, `act` продолжает работать — команды `set_avatar` просто некому отправить. Состояния: `happy`, `sad`, `angry`, `neutral`, `talking`.

## ⚙️ Конфигурация

| Что | Где |
|---|---|
| Характер персонажа и правила действий | `config/system.yaml` |
| TTS-движок, голос, аудиопараметры | `config/tts.yaml` |
| Адрес LLM | `.env` → `OLLAMA_BASE_URL` |
| Модель LLM (`gemma3:12b`) | `src/act/services/brain.py` + `google_colab.ipynb` |
| Twitch-канал (`#onikeloyan`) | `src/act/adapters/chat/twitch.py` → `CHAN` |
| Индекс микрофона и VAD-параметры | `src/act/core/stt/listener.py` |
| URL аватара | `src/act/adapters/avatar_ws.py` |
| URL и канал Redis | `src/act/adapters/redis_control.py`, `src/act/remote.py` |
| Горячие клавиши | `test_0.py` |

## 🗂 Структура проекта

```text
act/
├─ src/act/
│  ├─ main.py                     точка входа
│  ├─ remote.py                   консольный Redis-пульт
│  ├─ check_llm.py                ручная проверка связи с LLM
│  ├─ pipeline/
│  │  └─ stream_loop.py           сборка сервисов + главный цикл
│  ├─ adapters/
│  │  ├─ chat/twitch.py           Twitch IRC-клиент
│  │  ├─ avatar_ws.py             WebSocket-клиент аватара
│  │  └─ redis_control.py         приём команд из Redis
│  ├─ filter/filter_twitch_chat.py фильтр чата
│  ├─ services/
│  │  ├─ brain.py                 очередь, промпт, LLM → TTS/ACTION
│  │  ├─ tts_player.py            очередь фраз + события субтитров
│  │  └─ subtitles.py             SubtitleService
│  └─ core/
│     ├─ llm.py                   потоковый клиент Ollama
│     ├─ context.py               память диалога
│     ├─ controller.py            talk / mute / skip / stop
│     ├─ stt/listener.py          Silero VAD + GigaAM-v3 (STT)
│     ├─ audio/output.py          VB-Cable + ресемплинг
│     ├─ tools/                   реестр и исполнитель действий
│     ├─ tts/                     Silero / Kokoro / fallback
│     └─ setup_loguru.py          настройка логов
├─ config/                        system.yaml, tts.yaml
├─ docs/                          HOW_IT_WORKS.md, pipeline.svg
├─ packages/silero-tts-onnx/      вендорный Silero TTS
├─ google_colab.ipynb             Ollama + прокси + туннель
├─ test_0.py                      глобальные горячие клавиши
├─ test_stt.py                    отдельный ручной тест VAD + GigaAM
├─ test_avatar.py                 ручной замер задержки аватара
├─ TODO.md                        аудит и бэклог
└─ pyproject.toml
```

## 🧪 Ручные проверки

Это не автотесты, а отдельные скрипты для отладки:

- **Только LLM:** `uv run python -m act.check_llm`. Если `.env` не подхватился, задайте вручную: `$env:OLLAMA_BASE_URL = "https://....trycloudflare.com"`.
- **Только STT:** `uv run test_stt.py` — слушает микрофон и печатает распознанные фразы (индекс микрофона и модель задаются в скрипте).
- **Задержка аватара:** `uv run python test_avatar.py` — шлёт `talking`/`neutral` и меряет задержку (порт в скрипте может отличаться от `AvatarClient`).

## 🗺 Статус и роадмап

- [x] Чтение Twitch-чата и фильтрация
- [x] Потоковый LLM-ответ + контекст
- [x] Локальный Silero TTS + вывод в VB-Cable
- [x] Ветка `ACTION` + `Executor` + `set_avatar` через WebSocket
- [x] Сервис событий субтитров (`SubtitleService`)
- [x] Redis-пульт `talk / skip / mute / stop`
- [x] STT на Silero VAD + GigaAM-v3 и Talk mode
- [x] Глобальные горячие клавиши (`test_0.py`)
- [x] Логирование и штатная остановка
- [ ] Рендерер субтитров (консоль / окно / OBS / WebSocket)
- [ ] `play_sound` и другие действия
- [ ] Долговременная память и инициатива для режима компаньона
- [ ] Автопереподключение Twitch / Redis / аватара, ретраи LLM
- [ ] Автотесты и CI

## ⚠️ Ограничения

- **Только Windows**: аудио завязано на WASAPI/VB-Cable, пульт `remote.py` — на `msvcrt`.
- **STT требует ручной настройки**: `onnx-asr` пока не добавлен в `pyproject.toml` (в зависимостях указан `faster-whisper`, но фактический код использует `onnx-asr`/GigaAM); индекс микрофона `19` зашит в `listener.py`; распознавание русской речи.
- **Talk mode и чат**: при включении Talk mode текущий ответ зрителю прерывается, очередь Brain очищается; сообщения Twitch в это время игнорируются.
- **Субтитры — пока события**: `SubtitleService` пишет их в DEBUG-лог и отдаёт подписчикам, готового окна/оверлея нет.
- **`play_sound` пока не реализован**: инструмент описан в промпте и реестре, но `Executor` умеет только `set_avatar`.
- **Ответы последовательные**: один ответ за раз, между ответами пауза 2 секунды; при переполнении очереди Brain старые сообщения отбрасываются.
- **Нет автопереподключения** у Twitch-клиента, Redis-пульта и аватара; при обрыве нужен перезапуск.
- **Colab-туннель**: URL меняется при каждом запуске Colab; модель `gemma3:12b` скачивается заново, если диск не сохранён.
- **Silero — только русский**: латиница и эмодзи вырезаются при подготовке текста.
- **Тестов пока нет**: ручные скрипты не заменяют автотесты; аудит и список известных проблем — в [`TODO.md`](TODO.md).

## 📚 Документация

- [Как устроен проект: базовый пайплайн простыми словами](docs/HOW_IT_WORKS.md)
- [Визуальная схема пайплайна](docs/pipeline.svg)
- [Аудит, баги и бэклог](TODO.md)
