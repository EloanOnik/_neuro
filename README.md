<div align="center">

# act

**AI-персонаж для Twitch-стрима: читает чат, отвечает голосом и управляет аватаром**

[![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![uv](https://img.shields.io/badge/uv-package%20manager-DE5FE9)](https://docs.astral.sh/uv/)
[![Platform](https://img.shields.io/badge/Platform-Windows-0078D6?logo=windows&logoColor=white)](#)
[![Status](https://img.shields.io/badge/Status-MVP-orange)](#)

</div>

---

**act** — экспериментальный голосовой AI-аватар для стрима. Он читает Twitch-чат, отправляет сообщения в LLM, озвучивает ответы локальным TTS, выводит звук в виртуальный аудиокабель и умеет отправлять команды внешнему аватару через WebSocket.

> **Статус:** MVP «текстовый чат → голос». STT и голосовой ввод в планах.

## ✨ Возможности

- **Twitch-чат** — анонимное подключение по IRC over TLS, чтение выбранного канала.
- **Фильтрация сообщений** — отсекает ботов, команды `!`, ссылки, спам, слишком короткие/длинные сообщения и реакции вроде `хаха`/`xd`.
- **LLM-ответы** — потоковый запрос к Ollama (`gemma3:12b` по умолчанию) через `/api/chat`, короткая память диалога на 10 сообщений.
- **Локальный TTS** — русский Silero TTS через ONNX Runtime, голос `xenia`, без GPU.
- **Вывод звука** — ресемплинг под частоту устройства, mono → stereo, вывод в **VB-Audio Hi-Fi Cable** (WASAPI) для OBS / VRChat / Discord.
- **Действия из ответа** — тег `[ACTION: tool arg]` в начале ответа LLM, реестр допустимых инструментов и `Executor`. Сейчас подключён `set_avatar` → WebSocket аватара (`happy`, `sad`, `angry`, `neutral`, `talking`).
- **Сервис субтитров** — отдельный `SubtitleService`: получает события начала/конца фразы от `TTSPlayer`, хранит текущий субтитр и отдаёт его подписчикам (`subscribe()`). Сейчас пишет события в DEBUG-лог; UI/WebSocket-рендерер можно подключить позже.
- **Удалённый пульт** — команды `skip`, `mute`, `stop` через Redis pub/sub и консольный пульт `remote`.
- **Логи** — Loguru, отдельный файл на каждый запуск в `logs/ГГГГ-ММ-ДД/`.

## 🧩 Как это работает

```mermaid
flowchart LR
    TW["Twitch-чат"] --> TC["TwitchChat<br/>IRC + очередь"]
    TC --> FL["Фильтр"]
    FL --> BR["Brain<br/>промпт + контекст"]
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

    REM["remote.py"] --> RD[("Redis")]
    RD --> CTRL["StreamController"]
    CTRL -.->|"skip / mute / stop"| TTS
```

Подробное описание пайплайна простыми словами — в [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md), схема — [`docs/pipeline.svg`](docs/pipeline.svg).

## 🚀 Быстрый старт

### Что нужно

| Компонент | Обязательно | Комментарий |
|---|---|---|
| Windows 10/11 | да | WASAPI, VB-Cable, `pycaw`, `msvcrt` |
| Python 3.14 | да | указан в `.python-version` |
| [uv](https://docs.astral.sh/uv/) | да | установка зависимостей и запуск |
| [VB-Audio Hi-Fi Cable](https://vb-audio.com/Cable/) | да | устройство `HI-FI CABLE INPUT` |
| Ollama в Google Colab | да | LLM + Cloudflare Tunnel |
| Redis | нет | только для удалённого пульта |
| Клиент аватара | нет | WebSocket `ws://127.0.0.1:55402` |

### 1. Установка

```powershell
git clone <URL-репозитория> act
cd act
uv sync
```

> Запускайте команды из корня проекта: путь к ONNX-модели Silero в `config/tts.yaml` сейчас относительный.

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
Brain.start: Успешно
TwitchChat подключён, слушаю
```

Остановка — `Ctrl+C`, сервисы завершаются штатно.

### 4. Удалённый пульт (опционально)

Запустите Redis на `localhost:6379` и в отдельном терминале:

```powershell
uv run remote
```

| Клавиша | Команда | Действие |
|---|---|---|
| `S` | `skip` | оборвать текущую фразу и очистить очередь TTS |
| `M` | `mute` | выключить / включить звук |
| `Q` | `stop` | остановить приём сообщений в LLM / возобновить |

> Сейчас `remote.py` использует `msvcrt` и надёжно работает в английской раскладке.

### 5. Аватар (опционально)

`AvatarClient` подключается к WebSocket-клиенту аватара (по умолчанию `ws://127.0.0.1:55402?n=LatencyTest`). Если аватар не запущен, `act` продолжает работать — команды `set_avatar` просто некому отправить. Состояния: `happy`, `sad`, `angry`, `neutral`, `talking`.

## ⚙️ Конфигурация

| Что | Где |
|---|---|
| Характер персонажа и правила действий | `config/system.yaml` |
| TTS-движок, голос, аудиопараметры | `config/tts.yaml` |
| Адрес LLM | `.env` → `OLLAMA_BASE_URL` |
| Модель LLM (`gemma3:12b`) | `src/act/services/brain.py` + `google_colab.ipynb` |
| Twitch-канал (`#onikeloyan`) | `src/act/adapters/chat/twitch.py` → `CHAN` |
| URL аватара | `src/act/adapters/avatar_ws.py` |
| URL и канал Redis | `src/act/adapters/redis_control.py`, `src/act/remote.py` |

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
│     ├─ controller.py            mute / skip / stop
│     ├─ audio/output.py          VB-Cable + ресемплинг
│     ├─ tools/                   реестр и исполнитель действий
│     ├─ tts/                     Silero / Kokoro / fallback
│     └─ setup_loguru.py          настройка логов
├─ config/                        system.yaml, tts.yaml
├─ docs/                          HOW_IT_WORKS.md, pipeline.svg
├─ packages/silero-tts-onnx/      вендорный Silero TTS
├─ google_colab.ipynb             Ollama + прокси + туннель
├─ TODO.md                        аудит и бэклог
└─ pyproject.toml
```

## 🧪 Проверка только LLM

```powershell
uv run python -m act.check_llm
```

> Если `.env` не загрузился автоматически, задайте переменную вручную:
> `$env:OLLAMA_BASE_URL = "https://....trycloudflare.com"`

## 🗺 Статус и роадмап

- [x] Чтение Twitch-чата и фильтрация
- [x] Потоковый LLM-ответ + контекст
- [x] Локальный Silero TTS + вывод в VB-Cable
- [x] Ветка `ACTION` + `Executor` + `set_avatar` через WebSocket
- [x] Сервис событий субтитров (`SubtitleService`)
- [x] Redis-пульт `skip / mute / stop`
- [x] Логирование и штатная остановка
- [ ] **STT и голосовой ввод** — следующий шаг
- [ ] Рендерер субтитров (консоль / окно / OBS / WebSocket)
- [ ] `play_sound` и другие действия
- [ ] Долговременная память и инициатива для режима компаньона
- [ ] Автопереподключение Twitch / Redis / аватара, ретраи LLM
- [ ] Тесты и CI

## ⚠️ Ограничения

- **Только Windows**: аудио завязано на WASAPI/VB-Cable, пульт — на `msvcrt`.
- **Нет STT**: сейчас `act` только слушает Twitch-текст; голосового ввода с микрофона пока нет.
- **Субтитры — пока события**: `SubtitleService` пишет их в DEBUG-лог и отдаёт подписчикам, готового окна/оверлея нет.
- **`play_sound` пока не реализован**: инструмент описан в промпте и реестре, но `Executor` умеет только `set_avatar`.
- **Ответы последовательные**: одна фраза за раз, между ответами пауза 2 секунды; при переполнении очереди Brain старые сообщения отбрасываются.
- **Нет автопереподключения** у Twitch-клиента, Redis-пульта и аватара; при обрыве нужен перезапуск.
- **Colab-туннель**: URL меняется при каждом запуске Colab; модель `gemma3:12b` скачивается заново, если диск не сохранён.
- **Silero — только русский**: латиница и эмодзи вырезаются при подготовке текста.
- **Тестов пока нет**: проект развивается как эксперимент, список известных проблем и долга — в [`TODO.md`](TODO.md).

## 📚 Документация

- [Как устроен проект: весь пайплайн простыми словами](docs/HOW_IT_WORKS.md)
- [Визуальная схема пайплайна](docs/pipeline.svg)
- [Аудит, баги и бэклог](TODO.md)
