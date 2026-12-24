# act: как работает проект

> Документ для человека, который не открывал код. Сначала — «чёрный ящик»: что подаём на вход и что получаем на выходе. Потом — что происходит внутри, по шагам.
>
> Визуальная схема: **[pipeline.svg](pipeline.svg)** (открывается в браузере и на GitHub).
>
> Состояние кода: **24.12.2026**, коммит `a7a7351` + текущие изменения (`config/system.yaml`, `adapters/redis_control.py`, `core/llm.py`). Пользовательская инструкция — **[README.md](../README.md)**, список известных проблем и планов — **[TODO.md](../TODO.md)**.

---

## 1. В двух словах

**act** — озвученный персонаж для стрима и голосовой собеседник для создателя. Программа:

1. слушает Twitch-чат;
2. отбрасывает мусор;
3. отправляет сообщения в языковую модель (LLM) через Ollama/Colab;
4. получает ответ потоком;
5. режет ответ на предложения и озвучивает их локальным Silero TTS;
6. отдаёт звук в виртуальный аудиокабель;
7. умеет выполнять действия из ответа LLM (`set_avatar` → WebSocket аватара);
8. умеет слушать микрофон создателя: Silero VAD ONNX → GigaAM-v3 → LLM → голос (**Talk mode**);
9. принимает команды пульта: терминал `remote.py`, глобальные клавиши `Home/End/PgUp/PgDn/vk 255` и Redis pub/sub (опционально).

Дальше OBS, VRChat, Discord или другая программа берут звук из кабеля как **микрофон** — зрители слышат голос персонажа.

```text
Twitch-чат → фильтр → Brain → Ollama (Colab) → предложения → Silero TTS → VB-Cable → OBS/VRChat
   вход                                              └─ [ACTION: ...] → реестр → Executor → Avatar WS

Микрофон → Silero VAD ONNX → GigaAM-v3 → Brain (Talk mode)
remote.py (терминал + Home/End/PgUp/PgDn/255) → Redis (опционально) → StreamController → STT / TTS / Brain
```

> **Про `torch`:** рантайм полностью torch-free. TTS — вендорный `silero-onnx-tts`, STT — `onnx-asr` (GigaAM-v3), VAD — собственный раннер `core/stt/vad.py` на `onnxruntime` с моделью `core/stt/assets/silero_vad.onnx`.

---

## 2. Чёрный ящик: входы и выходы

### 2.1. Что подаётся на вход

| Вход | Пример | Где задаётся | Обязателен |
|---|---|---|---|
| Сообщения из Twitch-чата | `[vasya]: привет, Ая!` | канал зашит в коде: `#OOOMkilled` (`TwitchChat.CHAN`) | да |
| Речь создателя с микрофона | «Ая, как дела?» | выбирается автоматически (`sd.default.device[0]`), можно задать `mic_index` в `listener.py` | нет, только в Talk mode |
| Характер и инструкции | «Ты — Ая, стримерша-вайфу…» | `config/system.yaml` | да |
| Движок и голос TTS | `silero`, голос `xenia` | `config/tts.yaml` | да |
| Адрес LLM | `https://xxx.trycloudflare.com` | `.env` → `OLLAMA_BASE_URL` | да |
| Прокси только для LLM | `http://127.0.0.1:10809` | `.env` → `OLLAMA_PROXY` (`off`/пусто — напрямую) | нет |
| Модель TTS | ONNX-файлы Silero | `tts_models/silero_onnx/` | да |
| Модель LLM | `gemma3:12b` | скачивается в Google Colab | да |
| VAD-модель | `silero_vad.onnx` | `src/act/core/stt/assets/` или env `SILERO_VAD_MODEL` | для STT |
| Модель STT | GigaAM-v3 (`gigaam-v3-e2e-rnnt`) | загружается через `onnx_asr` | для STT |
| Виртуальный кабель | VB-Audio Hi-Fi Cable | установлен в Windows | да |
| Аватар | WebSocket `ws://127.0.0.1:55402?n=LatencyTest` | `adapters/avatar_ws.py` | нет |
| Redis-пульт | `redis://localhost:6379`, канал `act:control` | `adapters/redis_control.py`, `remote.py` | нет |

### 2.2. Что получается на выходе

| Выход | Формат | Куда попадает |
|---|---|---|
| Голос персонажа | PCM `float32`, stereo, частота кабеля (обычно 48 кГц) | VB-Cable Input; приложение читает выход кабеля (CABLE Output / Hi-Fi Cable Output) |
| Текст ответа LLM | токены и предложения | консоль (`print`) + лог (DEBUG) |
| Распознанная речь создателя | строка | лог `STT -> полный промпт: ...`, затем `Brain.enqueue(source="creator")` |
| Память диалога | 10 последних сообщений | RAM, `ChatContext` |
| Команды аватару | JSON `stateEvents` через `nodes:`-сообщение WebSocket | внешний клиент аватара |
| События субтитров | строка / `None` | `SubtitleService`: DEBUG-лог + подписчики `subscribe()` |
| Логи запуска | UTF-8 | `logs/ГГГГ-ММ-ДД/run_ЧЧ-ММ-СС.log` |

### 2.3. Чего проект **не** делает

- не пишет сообщения обратно в Twitch-чат;
- не рисует аватар и не двигает губы (липсинк — в TODO); только отправляет строковое состояние;
- не воспроизводит `play_sound` — инструмент есть в промпте/реестре, но не в `Executor`;
- не имеет готового окна/оверлея субтитров — только сервис событий;
- не имеет отдельных `pause`/`resume` из старого ТЗ; есть `talk`, `mute`, `skip`, `stop`;
- не хранит историю между запусками;
- не обслуживает несколько Twitch-каналов;
- не работает без Windows (WASAPI, VB-Cable, `pycaw`, `msvcrt`, `pynput`);
- не имеет автотестов и CI (есть ручные скрипты `test_stt.py`, `test_avatar.py`, `test_0.py`).

---

## 3. Общая схема

![Схема пайплайна act](pipeline.svg)

Та же схема текстом:

```mermaid
flowchart LR
    subgraph EXT["Внешний мир"]
        TW["Twitch-чат<br/>#OOOMkilled"]
        MIC["Микрофон создателя"]
        RM["remote.py<br/>терминал + Home/End/PgUp/PgDn/255"]
        AV["Клиент аватара<br/>ws://127.0.0.1:55402"]
    end

    subgraph PC["Ваш ПК (Windows)"]
        TC["TwitchChat<br/>IRC-поток + queue.Queue"]
        FL["FilterTwitchChat"]
        VAD["Silero VAD ONNX<br/>core/stt/vad.py"]
        STT["GigaAM-v3<br/>onnx-asr"]
        BR["Brain<br/>очередь ≤ 10<br/>промпт + контекст"]
        SB["Сборка предложений"]
        AC["ACTION-ветка<br/>registry → Executor"]
        CT["ChatContext<br/>10 сообщений"]
        TP["TTSPlayer<br/>очередь фраз ≤ 10"]
        SUB["SubtitleService"]
        SI["Silero TTS ONNX<br/>вендорный пакет"]
        AO["AudioOutput"]
        VB["VB-Cable Input"]
        CTRL["StreamController<br/>talk / mute / skip / stop"]
        RD["Redis-адаптер<br/>5 попыток → работа без пульта"]
        LG["Логи"]
    end

    subgraph CLOUD["Google Colab (GPU)"]
        TU["Cloudflare Tunnel"]
        PX["FastAPI-прокси :11435"]
        OL["Ollama :11434<br/>gemma3:12b"]
    end

    APP["OBS / VRChat / Discord"]

    TW --> TC --> FL --> BR
    MIC --> VAD --> STT -->|"source=creator"| BR
    BR <--> CT
    BR -->|"prompt"| TU --> PX --> OL
    OL -->|"NDJSON"| PX --> TU --> BR
    BR --> SB --> TP --> SI --> AO --> VB --> APP
    BR -.->|"[ACTION: tool arg]"| AC -.->|"stateEvents"| AV
    TP -.->|"события фраз"| SUB
    RM --> RD --> CTRL
    CTRL -.-> TP
    CTRL -.-> STT
    CTRL -.-> BR
    BR -.-> LG
    TP -.-> LG
    TC -.-> LG
```

### 3.1. Сообщение и голосовая команда — по шагам

#### Шаг 1. Twitch-чат

Twitch присылает строку:

```text
:vasya!vasya@vasya.tmi.twitch.tv PRIVMSG #OOOMkilled :Привет, Ая! Как дела?
```

`TwitchChat` ловит её `MESSAGE_REGEX`, превращает в `[vasya]: Привет, Ая! Как дела?` и кладёт в `queue.Queue`. Канал `#OOOMkilled` зашит в `TwitchChat.CHAN`; авторизация анонимная (`justinfan84732`). Автопереподключения нет.

**Файл:** `src/act/adapters/chat/twitch.py`

#### Шаг 2. Запуск и главный цикл

`main.py` загружает `.env` (от текущего каталога), настраивает Loguru, создаёт `StreamLoop`, вызывает `start()` и `run()`.

Порядок `StreamLoop.start()`:

1. `TTSConfig.load(config/tts.yaml)`, `AudioOutput`, `build_engine()` → `SileroEngine`;
2. `SubtitleService`, `TTSPlayer` (+ callbacks субтитров), `await tts.start()` — поиск VB-Cable, загрузка Silero, очередь;
3. `STTListener(on_prompt=self._on_creator_prompt)` и `await asyncio.to_thread(stt.start, loop)`:
   - загружается `SileroVADOnnx()` из `core/stt/vad.py` (модель `core/stt/assets/silero_vad.onnx`, `onnxruntime`);
   - загружается `onnx_asr.load_model("gigaam-v3-e2e-rnnt")`;
   - поднимаются daemon-потоки `STT-VAD` и `STT-Worker`;
   - выбирается микрофон (явный `mic_index` или устройство ввода по умолчанию), настраивается `sd.InputStream` (блок ~32 мс, 16 кГц после ресемплинга);
   - микрофон по умолчанию выключен (`muted=True`);
4. `StreamController(tts, stt=stt)` и фоновая задача `listen_control_commands(controller)` — **не блокирует** запуск;
5. `AvatarClient().start()` (ошибка подключения не критична), `Executor(avatar)`;
6. `Brain(tts_player, controller, executor).start()` — прогрев LLM, очередь Brain, воркер;
7. `TwitchChat().start()` и фильтр.

`StreamLoop.run()` берёт строки из `TwitchChat.message_queue` через `asyncio.to_thread(..., timeout=2)`. Если `controller.talk_mode` включён — строка Twitch игнорируется. Иначе фильтр → `Brain.enqueue(source="twitch")`.

**Файлы:** `src/act/main.py`, `src/act/pipeline/stream_loop.py`

#### Шаг 3. Фильтр

`FilterTwitchChat.filter_one()` выбрасывает:

- ботов (`nightbot`, `streamelements`, `moobot`, `fossabot`, `wizebot`);
- команды `!`;
- ссылки с `http://`, `https://`, `www.`;
- длину < 3 или > 300;
- строки без букв/цифр;
- смех/реакции (`xd`, `хаха`, `lul`, `???`, `)))`);
- слова из `banned_words`.

В `StreamLoop.start()` фильтр создаётся с `banned_words=[]`, а `filter/words.txt` не читается — банворды сейчас отключены.

**Файл:** `src/act/filter/filter_twitch_chat.py`

#### Шаг 4. Очередь Brain

`Brain.enqueue()` кладёт в `asyncio.Queue` (max 10):

```python
{
    "user": "vasya",
    "text": "Привет, Ая! Как дела?",
    "meta": {"source": "twitch"},
    "ts": 1764250000.0,
}
```

Правила:

- если `controller.is_stopped` — игнор;
- если `controller.talk_mode` и источник не `creator` — игнор;
- если `source="creator"` (STT) — очередь Brain очищается, чтобы ответить сразу;
- если очередь переполнена — очищается целиком и добавляется новое сообщение;
- в лог пишется `logger.debug(...)`.

**Файл:** `src/act/services/brain.py`

#### Шаг 5. Промпт и контекст

```python
[
    {"role": "system", "content": "Ты — Ая, стримерша-вайфу..."},
    # последние 10 сообщений контекста
    {"role": "user", "content": "vasya: ..."},
    {"role": "assistant", "content": "..."},
    # текущее
    {"role": "user", "content": "vasya: Привет, Ая! Как дела?"},
    # для голоса создателя:
    # {"role": "user", "content": "Создатель: ..."}
]
```

`ChatContext` — `deque(maxlen=10)` отдельных сообщений. Имя пользователя санитизируется (без переводов строк, до 32 символов), текст сообщения вставляется как есть. В `config/system.yaml` добавлено указание, что с создателем персонаж может общаться более дерзко/жёстко шутить.

**Файлы:** `services/brain.py`, `core/context.py`, `config/system.yaml`

#### Шаг 6. LLM и прокси

`LLMClient` отправляет `POST {OLLAMA_BASE_URL}/api/chat` с `model=gemma3:12b`, `stream=true`, `keep_alive=30m`. Ответ — NDJSON-поток, из `message.content` получаются токены.

Прокси задаётся в `.env` переменной `OLLAMA_PROXY` и применяется **только** к `httpx.AsyncClient` внутри `LLMClient`:

- пусто / `off` / `none` / `direct` / `0` → работаем напрямую;
- некорректный формат (без `http://`/`https://`, например `socks5://...` или `127.0.0.1:10809`) → warning в лог, прокси игнорируется;
- если прокси недоступен при `load_stream_model()`, пишется warning, клиент пересоздаётся без прокси, выполняется одна попытка напрямую;
- Twitch, Redis, WebSocket аватара, STT и аудио прокси не используют.

**Файл:** `src/act/core/llm.py`

#### Шаг 7. Токены → предложения и ACTION

Brain копит токены в буфер. Когда буфер кончается на `.`, `!` или `?` и в нём есть что-то кроме пунктуации — фраза уходит в `TTSPlayer.speak()`, буфер очищается. В конце потока остаток тоже отправляется.

**Ветка действий.** Если ответ начинается с `[ACTION: <инструмент> <аргумент>]`:

- `_ACTION_RE` захватывает содержимое скобок, `_try_extract_action()` делит через `split(maxsplit=1)` на `tool` и `arg`;
- битый тег логируется и отклоняется;
- `registry.validate()` сверяет с `TOOLS`: `set_avatar` (`happy/sad/angry/neutral/talking`, fast) и `play_sound` (`laugh/wow/sigh/applause`, governed);
- `Executor.execute()` умеет только `set_avatar` (и ветки `set_expression`/`set_state`) → `AvatarClient.set_state()`, который шлёт `"nodes:" + json({"event":"payload","type":"stateEvents","id":"mini","payload":{"event":"set","state":arg}})`; `play_sound` пишет warning «неизвестный tool»;
- задача Executor создаётся через `asyncio.create_task` без хранения ссылки/отмены при shutdown;
- полный ответ (с тегом) сохраняется в `ChatContext`.

**Файлы:** `services/brain.py`, `core/tools/registry.py`, `core/tools/executor.py`, `adapters/avatar_ws.py`

#### Шаг 8. STT, VAD и Talk mode

STT запускается при старте `act`, но микрофон выключен до команды `talk`.

**VAD без torch:** `src/act/core/stt/vad.py`:

- `SileroVADOnnx` загружает `core/stt/assets/silero_vad.onnx` через `onnxruntime` (CPU, 1 inter/intra thread), хранит состояние `(2, 1, 128)` и контекст `(1, 64)`;
- на один чанк 16 кГц — 512 сэмплов; вход модели `input` = context + chunk, `state`, `sr`;
- `VADIterator` повторяет логику Silero: `threshold=0.55`, `neg_threshold = max(threshold-0.15, 0.01)`, `min_silence_duration_ms=700`, `speech_pad_ms=30`, состояния `triggered/temp_end/current_sample/last_speech_end`, возвращает `{"start": ...}`/`{"end": ...}`/`None`;
- если модель не найдена, ошибка подсказывает положить файл в `assets/` или задать `SILERO_VAD_MODEL`.

**Поток обработки микрофона:**

1. `_audio_callback` складывает чанки `float32` в `_raw_queue`, если `_running` и не `muted`;
2. `_vad_worker`:
   - усредняет стерео в mono и ресемплит в 16 кГц через `resample_poly` с `gcd` (поддерживает 44.1 кГц и 48 кГц);
   - держит `pre_buffer` 15 чанков (~480 мс) до начала речи;
   - при `start` копит `audio_buffer`, при `end` отправляет фразу в `_phrase_queue`, если длина > 0.4 с; сбрасывает VAD;
3. `_stt_worker`:
   - `onnx_asr` GigaAM-v3 распознаёт русский текст;
   - `strip_hesitation()` убирает слово-связку в конце (вместе с хвостовой пунктуацией), `is_hesitation()` проверяет окончание;
   - список слов: `эм`, `ээ`, `э-э`, `э-э-э`, `мм`, `м-м`, `а-а`, `ну`, `типа`, `короче`, `значит`; знаки препинания в regex слов **не входят** — `.,!?…` отрезаются перед проверкой;
   - если фраза заканчивается словом-связкой — кусок кладётся в `pending_parts` и отправка ждёт продолжения;
   - иначе куски склеиваются, и `_emit_prompt` через `loop.call_soon_threadsafe` вызывает `StreamLoop._on_creator_prompt` → `Brain.enqueue(user="Создатель", ..., meta={"source": "creator", "priority": True})`.

**Talk mode** (`StreamController.toggle_talk()`):

- `talk_mode` переключается командой `talk`; вызывает `stt.set_active(talk_mode)` (`muted = not active`);
- при включении: лог «TALK MODE: ВКЛ», пытается очистить очередь Brain (`if self.brain is not None`), отменяет `current_task`, вызывает `tts_player._clear_queue()`;
- при выключении: микрофон в муте, текущий ответ не прерывается;
- `StreamLoop.run()` игнорирует новые сообщения Twitch, пока `talk_mode=True`.

**Известные ограничения:** `controller.brain` нигде не присваивается в `StreamLoop.start()`, поэтому очистка очереди Brain в `toggle_talk()` не срабатывает; `_process_queue()` не проверяет `talk_mode`, поэтому уже накопленные сообщения чата могут обрабатываться; потоки `_vad_worker`/`_stt_worker` ждут на `queue.get()` и не будятся при `stop()`; нет подавления эха TTS в микрофон.

**Файлы:** `core/stt/vad.py`, `core/stt/listener.py`, `core/controller.py`, `pipeline/stream_loop.py`, `services/brain.py`

#### Шаг 9. TTS, очередь и субтитры

`TTSPlayer.speak()` кладёт фразу в `asyncio.Queue` (max 10). `_process_queue()` берёт по одной, вызывает `engine.synthesize(text)`, затем `output.play()`. Между фразами — пауза 0.3 с при непустой очереди.

Silero `_prepare_ru_text`: цифры → слова (`num2words`), удаление не-кириллицы и пунктуации кроме `.,!?;:-—`, схлопывание повторов. Путь `tts_models/silero_onnx` относительный от cwd. Результат `(np.ndarray float32, 48000)`.

**События субтитров:**

- `TTSPlayer.__init__` принимает `on_phrase_started(text)`, `on_phrase_finished(text)`, `on_clear()`;
- `_emit(callback, text=None)` вызывает `callback()` для `on_clear` и `callback(text)` для фраз; awaitable оборачивает в задачу и кладёт в `_bg_tasks` (без наблюдения исключений/отмены при `stop()`);
- `on_phrase_started` вызывается **до** `output.play()` (на практике чуть раньше реального звука, так как Silero синтезирует внутри `play`);
- `on_phrase_finished` вызывается в `finally`, если `started=True`;
- `skip()` вызывает `_clear_queue()`, `output.abort()` и `_emit(on_clear)` (теперь без TypeError);
- `SubtitleService`: хранит `self.text`, пишет `[SUBTITLE SHOW]`, `[SUBTITLE HIDE]`, `[SUBTITLE CLEAR]` в DEBUG и уведомляет подписчиков `subscribe()`. Готового UI/оверлея нет.

**Файлы:** `services/tts_player.py`, `services/subtitles.py`, `core/tts/silero_engine.py`

#### Шаг 10. Аудиовыход

`AudioOutput.play()`:

1. получает чанки `(audio, sample_rate)`;
2. ресемплит под частоту устройства (`resample_poly`);
3. mono → stereo (`column_stack`);
4. пишет в поток `_AudioWriter` → `sounddevice.OutputStream` на `HI-FI CABLE INPUT` (WASAPI).

`mute`/`set_volume(0)` обнуляет сэмплы в `_AudioWriter` и пытается менять громкость через `pycaw`. `abort()` сбрасывает буфер PortAudio. На каждую фразу создаётся новый `OutputStream`/поток.

**Файл:** `core/audio/output.py` (известные проблемы: потеря `PortAudioError`, формат `%s/%d` в Loguru, игнор `device_index`, и т.д.).

#### Шаг 11. VB-Cable

```text
act → VB-Cable Input → Windows → приложение читает VB-Cable Output → «микрофон» персонажа
```

В OBS/VRChat/Discord выбирается выход кабеля (`CABLE Output` / `Hi-Fi Cable Output`).

#### Шаг 12. Память и пауза

После ответа Brain добавляет пару сообщений в `ChatContext`, ждёт `tts_player.wait_until_done()` (`q.join()`) и спит 2 секунды. Ответы последовательные; при переполнении очередь Brain очищается.

#### Шаг 13. Пульт `remote`, Redis и горячие клавиши

`StreamLoop.start()` создаёт `StreamController` и фоновую задачу `listen_control_commands(controller)` (`redis.asyncio`, канал `act:control`, `redis://localhost:6379`). Задача **не блокирует** основной цикл.

Подключение к Redis:

- до **5 попыток** с паузой **3 секунды**;
- при успехе лог `Redis-пульт подключен`, счётчик попыток сбрасывается; при последующем обрыве снова до 5 попыток;
- после 5 неудач warning `Redis-пульт недоступен после 5 попыток. Продолжаю работу без пульта.` и задача завершается;
- если Redis появился позже — перезапускать `act` вручную;
- ошибки отдельной команды логируются и не убивают слушатель; `pubsub`/клиент закрываются в `finally`.

Команды Redis: `talk`, `skip`, `mute`, `stop`.

`src/act/remote.py` (`uv run remote`):

- **терминал:** `L/д` → talk, `S/ы` → skip, `M/ь` → mute, `Q/й` → stop; `Ctrl+C`/`Esc` завершают пульт (используется `msvcrt.getwch()`, поэтому работает русская раскладка);
- **глобально из любого окна** (`pynput`, пока процесс `remote` запущен): `Home` → talk, `End` → skip, `PgUp` → mute, `PgDn` → stop, AI-кнопка ноутбука `vk 255` → talk;
- клавиши `F8`–`F11` и мышь не используются;
- `Ctrl+C` намеренно не глобальная клавиша — только выход из терминала;
- `publish()` защищён lock, имеет cooldown 0.25 с и ловит `redis.RedisError` с понятным сообщением;
- если `pynput` недоступен, пульт работает только в терминале и пишет предупреждение.

**Файлы:** `adapters/redis_control.py`, `core/controller.py`, `remote.py`

#### Шаг 14. Логи

Консоль — INFO+, файл — DEBUG, `logs/ГГГГ-ММ-ДД/run_ЧЧ-ММ-СС.log`. Часть сообщений (`Brain._process_queue`, токены LLM, ошибки Twitch и часть аудио) всё ещё печатается через `print` и в файл не попадает.

---

## 4. Кто за что отвечает

| Этап | Файл | Вход | Выход | Что важно |
|---|---|---|---|---|
| Точка входа | `main.py` | — | запуск/остановка `StreamLoop` | `load_dotenv()` от cwd |
| Оркестратор | `pipeline/stream_loop.py` | конфиг | сервисы + главный цикл | STT запускается всегда, микрофон выключен |
| Twitch | `adapters/chat/twitch.py` | IRC | `[user]: text` | канал `#OOOMkilled`; без reconnect |
| Фильтр | `filter/filter_twitch_chat.py` | строка | `ChatMessage`/`None` | `words.txt` не подключён |
| VAD | `core/stt/vad.py` | 16 кГц чанки | вероятность/события | `SileroVADOnnx` + `VADIterator`, без torch |
| STT | `core/stt/listener.py` | микрофон | `Brain.enqueue(source="creator")` | GigaAM-v3, слова-связки, авто-микрофон |
| Управление | `core/controller.py` | команды пульта | talk/mute/skip/stop | `controller.brain` не присваивается |
| Redis | `adapters/redis_control.py` | pub/sub | вызовы controller | 5 попыток × 3 с, потом выход |
| Пульт | `remote.py` | терминал + `pynput` | Redis commands | `getwch`, Home/End/PgUp/PgDn/255 |
| Brain | `services/brain.py` | сообщения/STT | промпт, TTS, action | очередь max 10; creator очищает очередь |
| Контекст | `core/context.py` | сообщения | история | 10 сообщений, RAM |
| LLM | `core/llm.py` | prompt | токены | `OLLAMA_PROXY` только здесь; fallback direct на прогреве |
| Инструменты | `core/tools/registry.py`, `executor.py` | tool/arg | Avatar WS | `play_sound` не реализован |
| Аватар | `adapters/avatar_ws.py` | состояние | `stateEvents` | URL `55402`; reconnect нет |
| TTS-плеер | `services/tts_player.py` | фразы | синтез + события | max 10; callbacks субтитров |
| Субтитры | `services/subtitles.py` | события | текст подписчикам | DEBUG-лог, UI нет |
| TTS | `core/tts/silero_engine.py` | текст | `(float32, 48000)` | путь от cwd |
| Аудио | `core/audio/output.py` | чанки | PCM в VB-Cable | ресемплинг, stereo, pycaw |
| Проверка LLM | `check_llm.py` | env | один ответ | не вызывает `load_dotenv()` |

### 4.1. Контракты данных

| Данные | Кто создаёт | Кто потребляет | Форма |
|---|---|---|---|
| строка чата | TwitchChat | StreamLoop | `[user]: text` |
| `ChatMessage` | фильтр | StreamLoop/Brain | `user`, `text` |
| payload | StreamLoop | Brain | `user`, `text`, `meta`, `ts` |
| STT prompt | STTListener | Brain | `str`, `meta={"source":"creator","priority":True}` |
| prompt | Brain | LLMClient | list of role/content |
| token | LLMClient | Brain | `str` |
| action | LLM | Brain → registry → Executor | `[ACTION: tool arg]` |
| avatar msg | AvatarClient | аватар | `nodes:` + JSON `stateEvents` |
| Redis cmd | remote.py | StreamController | `talk/skip/mute/stop` |
| subtitle event | TTSPlayer | SubtitleService | `str` / `None` |
| audio chunk | TTS engine | AudioOutput | `(np.ndarray, int)` |

---

## 5. Очереди, потоки и время

```text
Twitch (поток) → queue.Queue (без лимита)
  └─ StreamLoop.run: фильтр
        └─ Brain.queue max 10
              └─ LLM (по одному запросу)
                    ├─ TTS.queue max 10 → Silero → AudioWriter.queue → VB-Cable
                    └─ ACTION → отдельная задача → Executor → Avatar WS

Микрофон (PortAudio callback) → _raw_queue → VAD-поток → _phrase_queue → STT-поток
  → loop.call_soon_threadsafe → Brain.enqueue(source="creator")

remote.py (терминал + pynput) → Redis → StreamController
  → STT.set_active / TTSPlayer / Brain
```

- **Один ответ за раз**: Brain ждёт TTS (`q.join`) + 2 с.
- **STT-потоки блокируются на `queue.get()`** и не будятся при `stop()` (daemon-потоки остаются до выхода процесса).
- **Redis-задача** живёт отдельно: 5 попыток с паузой 3 с, потом завершается; основной цикл не зависит.
- **`skip`** отменяет `current_task` Brain и очищает очередь TTS (текущий синтез в `to_thread` не отменяется).
- **Остановка `Ctrl+C`**: останавливает Brain (выгрузка LLM), TTS, Twitch, STT, аватар, отменяет Redis-задачу.

---

## 6. Внешние системы

### 6.1. Twitch

- IRC over TLS: `irc.chat.twitch.tv:6697`, анонимный `justinfan84732`.
- Канал: `#OOOMkilled` (`TwitchChat.CHAN`).
- Отвечает на `PING`; автопереподключения нет; ошибки идут в stdout.

### 6.2. Ollama в Colab

1. `google_colab.ipynb`: установить Ollama, `ollama serve`, `ollama pull gemma3:12b`, FastAPI-прокси `:11435`, Cloudflare Tunnel.
2. Получить URL `https://....trycloudflare.com`, записать в `.env`:

```env
OLLAMA_BASE_URL=https://....trycloudflare.com
```

- URL меняется после перезапуска Colab; модель без сохранённого диска скачивается заново.
- Прогрев до 180 с; `keep_alive=30m`.
- Публичный туннель без аутентификации; не публиковать надолго.
- Если сеть/ISP ломает DNS для `trycloudflare.com`, можно указать локальный HTTP-прокси: `OLLAMA_PROXY=http://127.0.0.1:10809`. Он применяется только к `LLMClient`; `off`/`none`/`direct`/пусто — напрямую; невалидный URL игнорируется; при недоступном прокси на прогреве — одна попытка напрямую.

### 6.3. VB-Cable

`find_vbcable_devices()` ищет WASAPI-устройство с `HI-FI CABLE INPUT` и `max_output_channels >= target_ch`. Если не найдено — `TTSPlayer.start()` падает `VB-Cable не найден`. `device_index` из `config/tts.yaml` фактически игнорируется; `target_sr` перезаписывается частотой устройства.

### 6.4. Микрофон, VAD и STT

- Микрофон по умолчанию — `sd.default.device[0]`; явный `mic_index` можно задать в `listener.py`. Если указанный индекс — выход, выбирается вход по умолчанию / первый входной.
- Частота и каналы берутся из устройства; поток ресемплится в 16 кГц через `gcd` (44.1/48 кГц → 16 кГц).
- VAD — `core/stt/vad.py`, модель `assets/silero_vad.onnx` (2.2 МБ, лежит в репозитории, `.gitignore` содержит исключение). Можно переопределить через `SILERO_VAD_MODEL`.
- `threshold=0.55`, `min_silence_duration_ms=700`, `speech_pad_ms=30`, pre-buffer 15 чанков (~480 мс), минимальная длина фразы 0.4 с.
- GigaAM-v3 (`gigaam-v3-e2e-rnnt`) через `onnx-asr≥0.13.0` (уже в зависимостях); скачивание модели при первом запуске.
- Слова-связки в конце: `эм`, `ээ`, `э-э`, `э-э-э`, `мм`, `м-м`, `а-а`, `ну`, `типа`, `короче`, `значит`. Пунктуация от GigaAM отрезается до проверки; в regex слов её нет.
- `torch` и `silero-vad` из зависимостей удалены; в `.venv` `torch` отсутствует.

### 6.5. Аватар

`AvatarClient` подключается к `ws://127.0.0.1:55402?n=LatencyTest`, ждёт приветствие до 2 с. Если аватар не запущен — `_ws=None`, `act` работает, `set_avatar` не отправляется (Executor всё равно пишет `ACTION execute`). Состояния: `happy`, `sad`, `angry`, `neutral`, `talking`. Автопереподключения нет; после ошибки отправки сокет сбрасывается, но `start()` сам не вызывается.

### 6.6. Redis и `remote.py`

- Redis URL/канал: `redis://localhost:6379`, `act:control` (зашиты в `redis_control.py`/`remote.py`).
- `act` слушает Redis в фоне: 5 попыток × 3 с; после неудач продолжает без пульта; если Redis появился позже — нужен перезапуск `act`.
- `uv run remote`: терминал (`L/S/M/Q`, русская раскладка, `Ctrl+C`/`Esc` — выход) + глобальные клавиши (`Home`, `End`, `PgUp`, `PgDn`, AI-кнопка `vk 255`), `pynput` в зависимостях.
- `test_0.py` — старый ручной пульт, функции перенесены в `remote.py`; файл оставлен как легаси.
- AI-кнопка `vk 255` зависит от ноутбука/драйвера; если Windows не отдаёт её в `pynput`, используйте `Home`.

### 6.7. Happ / внешний VPN

Happ (`happ-xray`) может работать как TUN-маршрут по умолчанию и перехватывать DNS/весь трафик Windows, хотя `127.0.0.1`/`localhost` остаются доступны. Наш код использует `OLLAMA_PROXY` только в `LLMClient`, поэтому локальные сервисы не зависят от Happ. Если прокси выключен:
- поставить `OLLAMA_PROXY=off` (или пусто) — LLM пойдёт напрямую;
- при выключенном Happ прямой доступ к `trycloudflare.com` может не работать из-за блокировок/DNS;
- конфиг Happ (адрес сервера, `serverName`, `verifyPeerCertByName`) — зона провайдера, вручную не менять; невалидный/недоступный IP ломает только VPN-туннель, а не localhost.

---

## 7. Где что лежит

```text
act/
├─ src/act/
│  ├─ main.py                     точка входа
│  ├─ remote.py                   пульт: терминал + pynput + Redis
│  ├─ check_llm.py                ручная проверка LLM
│  ├─ pipeline/stream_loop.py     сборка сервисов + главный цикл
│  ├─ adapters/
│  │  ├─ chat/twitch.py
│  │  ├─ avatar_ws.py
│  │  └─ redis_control.py         5 попыток, потом без пульта
│  ├─ filter/
│  │  ├─ filter_twitch_chat.py
│  │  └─ words.txt                не подключён
│  ├─ services/
│  │  ├─ brain.py
│  │  ├─ tts_player.py
│  │  ├─ subtitles.py
│  │  └─ README.md                старое ТЗ
│  └─ core/
│     ├─ llm.py                   Ollama + OLLAMA_PROXY
│     ├─ context.py
│     ├─ controller.py            talk/mute/skip/stop
│     ├─ stt/
│     │  ├─ listener.py
│     │  ├─ vad.py                Silero VAD ONNX без torch
│     │  └─ assets/silero_vad.onnx
│     ├─ audio/output.py
│     ├─ tools/{registry,executor}.py
│     ├─ tts/                     Silero / Kokoro / fallback
│     └─ setup_loguru.py
├─ config/{system,tts}.yaml
├─ docs/{HOW_IT_WORKS.md,pipeline.svg}
├─ README.md, TODO.md
├─ test_stt.py                    ручной тест VAD+STT+hesitation
├─ test_avatar.py                 ручной замер аватара (порт 55639 — расходится с AvatarClient)
├─ test_0.py                      старый пульт (легаси)
├─ measure_silero_latency.py      ручной бенчмарк
├─ google_colab.ipynb
├─ tts_models/                    Silero/Kokoro ONNX (в git не входят)
├─ packages/silero-tts-onnx/      вендорный TTS
└─ pyproject.toml
```

---

## 8. Как запустить

### 8.1. Требования

- Windows 10/11;
- Python 3.14;
- `uv`;
- VB-Audio Hi-Fi Cable;
- Colab с Ollama либо другой Ollama-сервер;
- микрофон (для STT; выбирается автоматически);
- Redis (опционально, для `remote`; без него `act` работает);
- клиент аватара (опционально, `ws://127.0.0.1:55402`).

### 8.2. Установка

```powershell
uv sync
```

`uv sync` ставит `onnx-asr`, `pynput`, вендорный `silero-onnx-tts` (с `onnxruntime`), `websockets` и т.д. `torch` не ставится; VAD-модель уже в репозитории.

### 8.3. `.env`

```env
OLLAMA_BASE_URL=https://....trycloudflare.com
# опционально, только для LLM:
OLLAMA_PROXY=http://127.0.0.1:10809
# или отключить прокси:
# OLLAMA_PROXY=off
```

### 8.4. Colab

Открыть `google_colab.ipynb`, T4, выполнить ячейки (Ollama, pull `gemma3:12b`, прокси :11435, Cloudflare Tunnel), скопировать URL в `.env`. Проверка: `URL/api/tags` → JSON со списком моделей.

### 8.5. Запуск `act`

```powershell
uv run act
```

Запускать из корня проекта (относительный путь к Silero TTS). При старте загружаются TTS, VAD, GigaAM, аватар (необязательно), LLM (прогрев), Twitch. При первом запуске GigaAM может скачиваться.

### 8.6. STT и Talk mode

```powershell
# в отдельном терминале
uv run remote
```

`L` или глобальный `Home`/AI-кнопка `vk 255` включают Talk mode и микрофон. Повторное нажатие выключает. Ручная проверка STT:

```powershell
uv run python test_stt.py
```

### 8.7. Redis (опционально)

```powershell
docker run -d --name act-redis -p 127.0.0.1:6379:6379 --restart unless-stopped redis:7-alpine
```

Порядок запуска не критичен: `act` сделает 5 попыток по 3 с; если Redis поднят позже — перезапустить `act`. `remote` без Redis печатает ошибку при нажатии клавиши.

### 8.8. Проверка LLM

```powershell
uv run python -m act.check_llm
```

Скрипт не вызывает `load_dotenv()`, поэтому при отсутствии переменных в окружении задайте вручную:

```powershell
$env:OLLAMA_BASE_URL = "https://....trycloudflare.com"
$env:OLLAMA_PROXY = "http://127.0.0.1:10809"  # если нужен прокси
```

---

## 9. Если что-то не работает

| Симптом | Причина / что делать |
|---|---|
| `Не удалось загрузить модель LLM`, `getaddrinfo failed` | умер/сменился Cloudflare URL в `.env`; обновить URL из Colab или настроить `OLLAMA_PROXY` |
| `OLLAMA_PROXY` указан, но Colab недоступен | проверить Happ/прокси-порт; поставить `off` для прямого подключения; warning о невалидном формате искать в логе |
| `TTSPlayer: VB-Cable не найден` | установить VB-Audio Hi-Fi Cable, проверить `HI-FI CABLE INPUT` |
| `Redis-пульт недоступен... попытка N/5` | Redis не запущен; `act` продолжит работу без пульта, `remote` не доставит команды |
| Redis запущен позже `act` | перезапустить `act` (после 5 попыток слушатель завершился) |
| `remote` не выходит по Ctrl+C | обновить код `remote.py` (используется `getwch` + обработка `\x03`/`Esc`); `Ctrl+C` не глобальная клавиша |
| AI-кнопка 255 не работает | зависит от драйвера ноутбука; использовать `Home` |
| STT молчит | Talk mode выключен; проверить микрофон в `listener.py`/системе; VAD-модель `assets/silero_vad.onnx`; GigaAM скачивается |
| STT не склеивает «эм/э-э» | слова-связки в конце фразы; хвостовая пунктуация отрезается отдельно; см. `is_hesitation` |
| Слышно эхо TTS в STT | нет подавления эха — использовать наушники/отключить громкость кабеля в микрофон |
| `play_sound` не звучит | не реализован в `Executor` |
| `[ACTION: ...]` виден в субтитрах | тег не в самом начале ответа или после текста; парсер ловит только начало буфера |
| `TTS ...` есть, звука нет | проверить VB-Cable/OBS, stderr на `PortAudioError` (ошибки аудиопотока могут теряться — см. TODO) |
| В логе `%s` / `%d` | остатки неверного форматирования Loguru (TODO B-07) |
| После перезапуска Colab бот молчит | обновить `OLLAMA_BASE_URL` и перезапустить `act` |
| Кракозябры в PowerShell | читать логи с `-Encoding utf8` |

---

## 10. Что реально работает, а что нет

### 10.1. Работает

- Twitch-чат `#OOOMkilled`, фильтр, очередь Brain, контекст;
- стриминговый Ollama-ответ, `OLLAMA_PROXY` только для LLM + fallback напрямую на прогреве;
- Silero TTS (ONNX, `xenia`) и вывод в VB-Cable;
- ветка `[ACTION:]` → `set_avatar` → WebSocket аватара (если аватар запущен);
- `SubtitleService` + события `TTSPlayer` (DEBUG-лог/подписчики);
- `remote.py`: терминал `L/S/M/Q`, русская раскладка, `Ctrl+C`, глобальные `Home/End/PgUp/PgDn/vk255`;
- Redis-слушатель с 5 попытками × 3 с, затем работа без пульта;
- STT: авто-микрофон, Silero VAD ONNX без torch, GigaAM-v3, склейка фраз со словами-связками, Talk mode;
- горячие клавиши без `torch` (проверено: в `.venv` нет torch/silero-vad).

### 10.2. Не подключено / не работает

| Что | Где | Почему |
|---|---|---|
| `play_sound` | `executor.py` | не реализован |
| `set_expression`/`set_state` | `executor.py` | ветки есть, registry не разрешает |
| `FallbackEngine` | `factory.py` | не подключён |
| Kokoro | `tts.yaml` | пути не совпадают с `tts_models/kokoro_onnx/` |
| Edge TTS / Piper | deps/config | движков нет |
| `words.txt` | `filter/` | не читается, `banned_words=[]` |
| `check_llm.py` `.env` | `check_llm.py` | нет `load_dotenv()` |
| UI субтитров | — | только `SubtitleService.subscribe()` |
| Автопереподключение Twitch/аватара | adapters | отсутствует |
| Echo suppression TTS → STT | `listener.py` | нет связи с TTSPlayer |
| Очередь Brain при Talk mode | `controller.py`/`brain.py` | `controller.brain` не присваивается, старые сообщения не очищаются |
| Тесты/CI | — | только ручные скрипты |

### 10.3. В планах

- `pause/resume`, `PipelineController`, `LLMWorker.cancel()`, `accepting_new`, лимит фразы 300 символов/флаш 5 с;
- липсинк/мимика, рендерер субтитров, `play_sound`;
- долговременная память, инициатива для компаньона;
- RemoteTTSEngine, Edge/Piper, `/cancel` на прокси;
- pytest/CI, рефакторинг логирования и контроллера.

### 10.4. Легаси

- `test_0.py` — старый пульт; код перенесён в `remote.py` (файл можно удалить).
- `core/events.py` — закомментирован; `actors/` пуст; `src/act/__init__.py` содержит неиспользуемую `main()`.
- `src/act/services/README.md` — старое ТЗ, не описание текущего кода.
- `measure_silero_latency.py` — устаревший путь модели по умолчанию.

---

## 11. Словарь

| Термин | Простыми словами |
|---|---|
| **LLM** | Языковая модель (`gemma3:12b` в Ollama). |
| **Ollama** | Локальный/серверный рантайм LLM с HTTP API. |
| **NDJSON** | Поток, где каждая строка — отдельный JSON. |
| **TTS** | Синтез речи из текста (Silero ONNX). |
| **STT** | Распознавание речи (GigaAM-v3 через `onnx-asr`). |
| **VAD** | Детектор речи (Silero VAD ONNX в `core/stt/vad.py`). |
| **Onnxruntime** | Движок исполнения ONNX-моделей без torch. |
| **Talk mode** | Режим «слушаю только создателя»: микрофон активен, Twitch игнорируется. |
| **Слова-связки** | «эм», «э-э», «ну», «типа»… в конце фразы — повод подождать продолжение. |
| **VB-Cable** | Виртуальный кабель: `act` пишет звук, OBS/VRChat читают как микрофон. |
| **WASAPI** | Windows-аудио-API для вывода в кабель. |
| **Backpressure** | Очередь заполнена — продюсер ждёт. |
| **ACTION** | Тег `[ACTION: tool arg]` в начале ответа LLM. |
| **Executor / Registry** | Исполнитель и белый список инструментов действия. |
| **SubtitleService** | Отдельный сервис событий субтитров (`subscribe()`). |
| **Redis-пульт** | Канал `act:control`; `remote.py` публикует команды, `act` слушает. |
| **OLLAMA_PROXY** | HTTP(S)-прокси только для запросов к LLM; localhost идёт напрямую. |
| **StreamLoop** | Оркестратор в `pipeline/stream_loop.py`. |

---

## 12. Как читать код без ИИ

Начните с `main.py` → `pipeline/stream_loop.py`:

```text
main.py
├─ load_dotenv()
├─ setup_loguru(logs/)
└─ StreamLoop.start():
   ├─ TTSConfig.load + AudioOutput + build_engine → SileroEngine
   ├─ SubtitleService + TTSPlayer.start()
   ├─ STTListener (SileroVADOnnx + GigaAM, микрофон выключен)
   ├─ StreamController + listen_control_commands (Redis, 5 попыток × 3 с)
   ├─ AvatarClient.start() + Executor
   ├─ Brain.start() (Ollama прогрев + очередь)
   └─ TwitchChat.start() + FilterTwitchChat

StreamLoop.run():
  queue.get → if talk_mode: skip → filter → Brain.enqueue
```

Ветки:

```text
Brain._process_queue() → _handle_item()
  ├─ _build_prompt() → LLMClient.stream_ask_generator() (OLLAMA_PROXY)
  └─ _flush_tts_buffer()
       ├─ _try_extract_action() → registry.validate() → Executor → AvatarClient
       └─ TTSPlayer._process_queue()
            ├─ _emit(on_phrase_started) → SubtitleService
            ├─ SileroEngine.synthesize() → AudioOutput.play() → VB-Cable
            └─ _emit(on_phrase_finished)

STTListener.start() (to_thread):
  SileroVADOnnx + onnx_asr → threads _vad_worker/_stt_worker
  InputStream → _raw_queue → VAD (16k) → _phrase_queue → GigaAM
  → is_hesitation/strip_hesitation → pending_parts → Brain.enqueue(creator)

remote.py:
  msvcrt.getwch (L/S/M/Q, Ctrl+C)
  + pynput GlobalHotKeys (Home/End/PgUp/PgDn) + vk 255
  → Redis PUBLISH act:control
```

### 12.1. Куда идти за изменениями

| Хочу поменять | Файл |
|---|---|
| Канал Twitch | `adapters/chat/twitch.py` → `CHAN` |
| Характер персонажа | `config/system.yaml` |
| Инструменты/действия | `core/tools/registry.py`, `executor.py`, `config/system.yaml` |
| Модель LLM | `services/brain.py` + `google_colab.ipynb` |
| Адрес/прокси LLM | `.env` → `OLLAMA_BASE_URL`, `OLLAMA_PROXY` |
| VAD/STT и микрофон | `core/stt/listener.py`, `core/stt/vad.py` |
| Аватар | `adapters/avatar_ws.py`, `core/tools/registry.py` |
| Redis/пульт/клавиши | `adapters/redis_control.py`, `remote.py`, `core/controller.py` |
| TTS | `config/tts.yaml`, `core/tts/silero_engine.py` |
| Субтитры | `services/subtitles.py`, callbacks в `services/tts_player.py` |
| Аудиоустройство | `core/audio/output.py` |

### 12.2. Три правила

1. **Актуальная точка входа — `main.py` → `pipeline/stream_loop.py`**; `services/README.md` — старое ТЗ.
2. **Границы — очереди и потоки:** Twitch `queue.Queue`, STT `_raw_queue`/`_phrase_queue`, Brain/TTS `asyncio.Queue`, Redis pub/sub.
3. **Меняя API, меняй обе стороны и `TODO.md`:** Brain ↔ TTSPlayer ↔ engine; Brain ↔ registry ↔ Executor ↔ AvatarClient; TTSPlayer ↔ SubtitleService; remote ↔ Redis ↔ StreamController.
