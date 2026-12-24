# act: как работает проект

> Документ для человека, который не открывал код. Сначала — «чёрный ящик»: что подаём на вход и что получаем на выходе. Потом — что происходит внутри, по шагам.
>
> Визуальная схема: **[pipeline.svg](pipeline.svg)** (открывается в браузере и на GitHub).
>
> Состояние кода: **24.12.2026**, коммит `0127f41` (STT, Talk mode, горячие клавиши) + обновлённые `README.md`, `TODO.md`, этот документ. Список известных багов и недочётов — **[TODO.md](../TODO.md)**, пользовательская инструкция — **[README.md](../README.md)**.

---

## 1. В двух словах

**act** — это озвученный персонаж для стрима и голосовой собеседник для создателя. Программа:

1. слушает Twitch-чат;
2. отбрасывает мусор;
3. отправляет сообщения в языковую модель (LLM);
4. получает ответ потоком;
5. режет ответ на предложения и озвучивает их локальным TTS;
6. отдаёт звук в виртуальный аудиокабель;
7. умеет выполнять действия из ответа LLM (`set_avatar` → WebSocket аватара);
8. умеет слушать микрофон создателя: VAD → STT → LLM → голос (режим **Talk mode**);
9. принимает команды пульта через Redis (`talk`, `skip`, `mute`, `stop`).

Дальше OBS, VRChat, Discord или другая программа берут звук из кабеля как **микрофон** — и зрители слышат голос персонажа.

Короткая цепочка:

```text
Twitch-чат → фильтр → Brain → Ollama (Colab) → предложения → Silero TTS → VB-Cable → OBS/VRChat
   вход                                              └─ [ACTION: ...] → реестр → Executor → Avatar WS

Микрофон → Silero VAD → GigaAM-v3 (STT) → Brain (Talk mode)
Redis-пульт (talk / skip / mute / stop) ──→ StreamController → STT / TTSPlayer / Brain
```

> ⚠️ В текущем коммите есть важные ограничения: `onnx-asr` не указан в `pyproject.toml` (без ручной установки `act` не импортируется), Talk mode пока не очищает очередь Brain из-за несвязанного `controller.brain`, а `play_sound` объявлен, но не реализован. Подробности — в [TODO.md](../TODO.md), пункты **B-27**, **B-29**, **B-02**, **B-28**.

---

## 2. Чёрный ящик: входы и выходы

### 2.1. Что подаётся на вход

| Вход | Пример | Где задаётся | Обязателен |
|---|---|---|---|
| Сообщения из Twitch-чата | `[vasya]: привет, Ая!` | канал зашит в коде: `#onikeloyan` (`TwitchChat.CHAN`) | да |
| Речь создателя с микрофона | «Ая, как дела?» | `core/stt/listener.py` (`mic_index=19` по умолчанию) | нет, только в Talk mode |
| Характер персонажа и правила действий | «Ты — Ая, стримерша-вайфу…» | `config/system.yaml` | да |
| Движок и голос TTS | `silero`, голос `xenia` | `config/tts.yaml` | да |
| Адрес языковой модели | `https://xxx.trycloudflare.com` | `.env` → `OLLAMA_BASE_URL` | да |
| Модель TTS | ONNX-файлы Silero | `tts_models/silero_onnx/` | да |
| Модель LLM | `gemma3:12b` | скачивается в Google Colab | да |
| Модель STT | Silero VAD (ONNX) + GigaAM-v3 (`gigaam-v3-e2e-rnnt`) | загружаются при старте через `core/stt/vad.py` и `onnx_asr` | для STT |
| Виртуальный кабель | VB-Audio Hi-Fi Cable | установлен в Windows | да |
| Аватар | WebSocket `ws://127.0.0.1:55402?n=LatencyTest` | зашит в `AvatarClient` (`adapters/avatar_ws.py`) | нет |
| Redis-пульт | `redis://localhost:6379`, канал `act:control` | `adapters/redis_control.py`, `remote.py`, `test_0.py` | нет, но без Redis пульт не работает |

### 2.2. Что получается на выходе

| Выход | Формат | Куда попадает |
|---|---|---|
| Голос персонажа | PCM `float32`, stereo, частота кабеля (обычно 48 кГц) | VB-Cable Input; приложение читает выход кабеля (CABLE Output / Hi-Fi Cable Output) |
| Текст ответа LLM | токены и предложения | консоль (`print`) + лог (уровень DEBUG) |
| Распознанная речь создателя | строка текста | лог `STT -> полный промпт: ...`, затем `Brain.enqueue(source="creator")` |
| Память диалога | 10 последних сообщений | оперативная память, `ChatContext` |
| Команды аватару | JSON `stateEvents` через `nodes:`-сообщение WebSocket | внешний клиент аватара (если запущен) |
| События субтитров | строка текущей фразы / `None` | `SubtitleService` (DEBUG-лог + подписчики `subscribe()`) |
| Логи запуска | текст UTF-8 | `logs/ГГГГ-ММ-ДД/run_ЧЧ-ММ-СС.log` |

### 2.3. Чего проект **не** делает

- не пишет сообщения обратно в Twitch-чат — только слушает;
- не рисует аватар и не двигает губы (липсинк — в `TODO.md`); он только отправляет внешнему аватару строковое состояние;
- не воспроизводит `play_sound` — инструмент объявлен в промпте и реестре, но в `Executor` не реализован (B-02);
- не имеет готового окна/оверлея субтитров — только сервис событий (B-26);
- не имеет отдельных `pause` / `resume` из ТЗ; есть `talk` (диалог с создателем), `mute` (тишина), `skip` и `stop`;
- не хранит историю между запусками;
- не обслуживает несколько Twitch-каналов одновременно;
- не работает без Windows: аудиовыход завязан на WASAPI и VB-Cable, `remote.py` использует `msvcrt`;
- не имеет автотестов приложения (есть только ручные скрипты `test_0.py`, `test_stt.py`, `test_avatar.py`);
- не имеет автопереподключения Twitch/Redis/аватара.

---

## 3. Общая схема

![Схема пайплайна act](pipeline.svg)

Если картинка не открылась, вот та же схема текстом:

```mermaid
flowchart LR
    subgraph EXT["Внешний мир"]
        TW["Twitch-чат<br/>#onikeloyan"]
        MIC["Микрофон создателя"]
        RM["Redis-пульт<br/>act:control<br/>talk / skip / mute / stop"]
        AV["Клиент аватара<br/>ws://127.0.0.1:55402"]
    end

    subgraph PC["Ваш ПК (Windows)"]
        TC["TwitchChat<br/>IRC-поток + queue.Queue"]
        FL["FilterTwitchChat"]
        VAD["Silero VAD<br/>+ ресемплинг 16 кГц"]
        STT["GigaAM-v3<br/>onnx-asr"]
        BR["Brain<br/>очередь ≤ 10<br/>промпт + контекст"]
        SB["Сборка предложений"]
        AC["ACTION-ветка<br/>registry → Executor"]
        CT["ChatContext<br/>10 сообщений"]
        TP["TTSPlayer<br/>очередь фраз ≤ 10"]
        SUB["SubtitleService"]
        SI["Silero TTS<br/>ONNX, русский"]
        AO["AudioOutput<br/>ресемплинг + стерео"]
        VB["VB-Cable Input"]
        CTRL["StreamController<br/>talk / mute / skip / stop"]
        RD["Redis-адаптер"]
        LG["Логи"]
    end

    subgraph CLOUD["Google Colab (GPU)"]
        TU["Cloudflare Tunnel"]
        PX["FastAPI-прокси<br/>:11435"]
        OL["Ollama :11434<br/>gemma3:12b"]
    end

    APP["OBS / VRChat / Discord"]

    TW -->|"IRC / TLS"| TC
    TC -->|"[user]: text"| FL
    FL -->|"ChatMessage"| BR
    MIC --> VAD --> STT
    STT -->|"source=creator"| BR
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

### 3.1. Одно сообщение и одна голосовая команда — по шагам

#### Шаг 1. Twitch-чат

Зритель пишет в чат:

```text
Привет, Ая! Как дела?
```

Twitch присылает IRC-строку вида:

```text
:vasya!vasya@vasya.tmi.twitch.tv PRIVMSG #onikeloyan :Привет, Ая! Как дела?
```

`TwitchChat` ловит её регуляркой `MESSAGE_REGEX`, превращает в строку:

```text
[vasya]: Привет, Ая! Как дела?
```

и кладёт в `queue.Queue`. Сеть работает в отдельном потоке, остальная программа — в `asyncio`. Канал `#onikeloyan` зашит в `TwitchChat.CHAN`; авторизация анонимная (`justinfan84732`). Автопереподключения нет (B-11).

**Файл:** `src/act/adapters/chat/twitch.py`

#### Шаг 2. Запуск и главный цикл

`main.py` создаёт `StreamLoop` из `src/act/pipeline/stream_loop.py`, вызывает `await stream_loop.start()`, затем `await stream_loop.run()`.

Порядок запуска в `StreamLoop.start()`:

1. `TTSConfig.load(config/tts.yaml)` и `AudioOutput`;
2. `build_engine(cfg)` → `SileroEngine`;
3. `SubtitleService` и `TTSPlayer` + `await tts.start()`;
4. `STTListener(on_prompt=self._on_creator_prompt)` и `await asyncio.to_thread(stt.start, loop)` — загружаются Silero VAD и GigaAM-v3, запускаются потоки VAD/STT и `sd.InputStream`; микрофон по умолчанию выключен (`muted=True`);
5. `StreamController(tts, stt=stt)` и фоновая задача `listen_control_commands(controller)` (Redis);
6. `AvatarClient().start()`, `Executor(avatar)`;
7. `Brain(tts_player, controller, executor).start()` — прогрев LLM и очередь Brain;
8. `TwitchChat().start()` и фильтр.

`StreamLoop.run()` в цикле берёт строку из `TwitchChat.message_queue` через `asyncio.to_thread(..., timeout=2)`. Если включён `controller.talk_mode`, сообщения Twitch отбрасываются. Иначе строка проходит фильтр и уходит в `Brain.enqueue(user, text, meta={"source": "twitch"})`.

**Файлы:** `src/act/main.py`, `src/act/pipeline/stream_loop.py`

#### Шаг 3. Фильтр

`FilterTwitchChat.filter_one()` выбрасывает:

- сообщения чат-ботов (`nightbot`, `streamelements`, `moobot`, `fossabot`, `wizebot`);
- команды, начинающиеся с `!`;
- ссылки с `http://`, `https://`, `www.`;
- слишком короткие (< 3 символов) и слишком длинные (> 300);
- строки без букв и цифр;
- чистый смех/реакции (`xd`, `хаха`, `lul`, `???`, `)))`);
- запрещённые слова из `banned_words`.

В `StreamLoop.start()` фильтр создаётся как `FilterTwitchChat(banned_words=[])`, а `src/act/filter/words.txt` (30 КБ) никем не читается — банворды сейчас отключены (B-15). Поиск банвордов к тому же идёт по подстроке.

**Файл:** `src/act/filter/filter_twitch_chat.py`

#### Шаг 4. Очередь Brain

`Brain.enqueue()` кладёт в `asyncio.Queue` (max 10) словарь:

```python
{
    "user": "vasya",
    "text": "Привет, Ая! Как дела?",
    "meta": {"source": "twitch"},
    "ts": 1764250000.0,
}
```

Особенности:

- если `controller.is_stopped` — сообщение молча игнорируется;
- если `controller.talk_mode` и источник не `creator` — сообщение игнорируется;
- если пришёл `source="creator"` (из STT), очередь Brain очищается, чтобы ответить сразу;
- если очередь переполнена — она очищается целиком и добавляется новое сообщение;
- в лог пишется `logger.debug("Brain: enqueue ...")`.

**Файл:** `src/act/services/brain.py`

#### Шаг 5. Сборка промпта

Рабочий цикл Brain собирает запрос:

```python
[
    {"role": "system", "content": "Ты — Ая, стримерша-вайфу..."},
    # последние 10 сообщений контекста:
    {"role": "user", "content": "vasya: ..."},
    {"role": "assistant", "content": "..."},
    # текущее:
    {"role": "user", "content": "vasya: Привет, Ая! Как дела?"},
    # для голоса создателя:
    # {"role": "user", "content": "Создатель: ..."}
]
```

`ChatContext` — `deque(maxlen=10)` отдельных сообщений (примерно 5 пар). Имя пользователя санитизируется (без переводов строк, до 32 символов), текст сообщения вставляется как есть. Для STT пользователь — `Создатель`, `meta={"source": "creator", "priority": True}`.

**Файлы:** `services/brain.py`, `core/context.py`

#### Шаг 6. Запрос к LLM

`LLMClient` отправляет HTTP-запрос:

```http
POST {OLLAMA_BASE_URL}/api/chat
Content-Type: application/json

{
  "model": "gemma3:12b",
  "messages": [ ...промпт... ],
  "stream": true,
  "keep_alive": "30m"
}
```

Ответ — NDJSON-поток строк:

```json
{"message":{"role":"assistant","content":"При"},"done":false}
{"message":{"role":"assistant","content":"вет"},"done":false}
{"message":{"role":"assistant","content":","},"done":false}
...
{"done":true}
```

`LLMClient` вытаскивает `message.content`. При старте `load_stream_model()` делает прогревочный запрос «Привет!».

**Файл:** `src/act/core/llm.py`

#### Шаг 7. Токены → предложения и ACTION

Brain копит токены в буфер. Когда буфер заканчивается на `.`, `!` или `?` (и в нём есть что-то кроме пунктуации) — отправляет фразу в `TTSPlayer.speak()` и очищает буфер. В конце потока остаток тоже отправляется. Сплиттер простой: не понимает сокращения (`т.е.`), не реагирует на `…`, длинный ответ без знаков препинания озвучивается одной фразой.

**Ветка действий.** Если ответ начинается с тега `[ACTION: <инструмент> <аргумент>]`, Brain парсит его до основного текста, проверяет через `core/tools/registry.py` и запускает `Executor.execute()` отдельной задачей параллельно с TTS:

- regex `_ACTION_RE` ловит содержимое внутри `[ACTION: ...]`;
- `_try_extract_action()` делит содержимое через `split(maxsplit=1)` на `tool` и `arg`; битый тег логируется и отклоняется;
- в реестре сейчас `set_avatar` (аргументы `happy/sad/angry/neutral/talking`, путь `fast`) и `play_sound` (аргументы `laugh/wow/sigh/applause`, путь `governed`);
- `Executor` для `set_avatar` (а также `set_expression`, `set_state`) вызывает `AvatarClient.set_state()`;
- `AvatarClient` отправляет в WebSocket:

```python
{"event": "payload", "type": "stateEvents", "id": "mini",
 "payload": {"event": "set", "state": arg}}
```

в виде строки `"nodes:" + json.dumps(msg, ensure_ascii=False)`.

- `play_sound` в `Executor` **не реализован** — запрос отклоняется как неизвестный tool (B-02);
- задачи действий создаются без сохранения ссылки, при остановке не отменяются/не ожидаются (B-10);
- полный ответ (включая тег `ACTION`) сохраняется в `ChatContext`.

**Файлы:** `services/brain.py`, `core/tools/registry.py`, `core/tools/executor.py`, `adapters/avatar_ws.py`

#### Шаг 8. STT и Talk mode

STT работает в отдельных потоках, запускается при старте приложения, но микрофон выключен до команды `talk`:

1. `SileroVADOnnx()` (модель `core/stt/assets/silero_vad.onnx`, onnxruntime, без torch) и `onnx_asr.load_model("gigaam-v3-e2e-rnnt")` загружаются в `STTListener.start()` (вызывается через `asyncio.to_thread`).
2. `sd.InputStream` с `mic_index=19` (встроенный микрофон WASAPI, 48 кГц, 2 канала), блок `1536` сэмплов (~32 мс), `dtype=float32`.
3. `_audio_callback` кладёт копии чанков в `_raw_queue`, только если `self._running and not self.muted`.
4. `_vad_worker`:
   - усредняет стерео в mono и ресемплит 48 кГц → 16 кГц (`resample_poly`);
   - хранит `pre_buffer` на 15 чанков (~480 мс) до начала речи;
   - `VADIterator(threshold=0.55, min_silence_duration_ms=700)`;
   - при `start` копит `audio_buffer` с pre-buffer, при `end` отправляет фразу в `_phrase_queue`, если длина > 0.4 с; сбрасывает состояние VAD.
5. `_stt_worker`:
   - берёт фразу, вызывает `stt_model.recognize(audio, sample_rate=16000)`;
   - убирает слова-паразиты в конце через `_HESITATION_RE` (`э/ээ/эм/мм/а/ну/типа/короче/значит`);
   - если фраза закончилась на такое слово — складывает очищенный кусок в `pending_parts` и ждёт продолжения;
   - иначе склеивает `pending_parts` + текущий текст и вызывает `_emit_prompt(final_prompt)`.
6. `_emit_prompt` через `loop.call_soon_threadsafe` вызывает `StreamLoop._on_creator_prompt`, который делает `brain.enqueue(user="Создатель", text=..., meta={"source": "creator", "priority": True})`.

**Talk mode** (`StreamController.toggle_talk()`):

- `talk_mode` переключается по команде `talk` (пульт `L`, горячая клавиша `Home`/AI-кнопка, Redis);
- включается/выключается `stt.set_active(talk_mode)` (`stt.muted = not active`);
- при включении: лог «слушаю только вас, чат Twitch на паузе», попытка очистить очередь Brain, отмена `current_task`, `tts_player._clear_queue()`;
- при выключении: микрофон в муте, текущий ответ не прерывается, возвращается чат;
- `StreamLoop.run()` игнорирует новые строки Twitch, пока `talk_mode=True`.

⚠️ Текущие баги STT/Talk mode: `controller.brain` не присваивается в `StreamLoop.start()`, поэтому очередь Brain не очищается и уже накопленные сообщения Twitch продолжают обрабатываться; потоки STT блокируются на `queue.get()` при `stop()`; нет подавления эха TTS; см. B-28, B-29.

**Файлы:** `core/stt/listener.py`, `core/controller.py`, `pipeline/stream_loop.py`, `services/brain.py`

#### Шаг 9. Очередь TTS, синтез и субтитры

`TTSPlayer.speak()` кладёт фразу в `asyncio.Queue` (max 10). Задача `_process_queue()` берёт фразы по одной и вызывает `engine.synthesize(text)`. Между фразами — пауза 0.3 с, если очередь не пуста.

Silero перед синтезом чистит текст (`_prepare_ru_text`):

- цифры → слова (`num2words`);
- удаляет всё, кроме кириллицы и знаков препинания (латиница, эмодзи, кавычки, `%`, `…` вырезаются);
- схлопывает повторяющиеся знаки и пробелы.

Модель загружается из `tts_models/silero_onnx` — путь в `config/tts.yaml` относительный и резолвится от текущего каталога запуска (B-08). Результат синтеза: `(np.ndarray, 48000)` float32 mono.

События субтитров:

- `TTSPlayer` принимает callbacks `on_phrase_started(text)`, `on_phrase_finished(text)`, `on_clear()`;
- `_emit` вызывает callback без блокировки цикла, а awaitable-результаты оборачивает в задачу и складывает в `_bg_tasks`;
- `on_phrase_started` вызывается **до** `output.play()` (перед фактическим стартом звука; для Silero синтез начинается лениво внутри `play`);
- `on_phrase_finished` вызывается в `finally`, только если фраза была начата (`started=True`);
- `skip()` дополнительно отправляет `on_clear()`;
- `SubtitleService` хранит `self.text`, логирует `[SUBTITLE SHOW]`, `[SUBTITLE HIDE]`, `[SUBTITLE CLEAR]` в DEBUG и уведомляет подписчиков из `subscribe()`. Готового UI/оверлея пока нет.

Особенности: `TTSPlayer._emit` не забирает исключения фоновых задач и не отменяет их в `stop()`; `on_phrase_finished` приходит после `sentence_pause`; при `stop()` нет явного `on_clear` (B-25).

**Файлы:** `services/tts_player.py`, `services/subtitles.py`, `core/tts/silero_engine.py`

#### Шаг 10. Аудиовыход

`AudioOutput.play()`:

1. берёт чанки `(audio, sample_rate)`;
2. при отличии частоты ресемплит через `scipy.signal.resample_poly`;
3. mono дублирует в stereo (`column_stack`);
4. пишет чанки в отдельный поток `_AudioWriter`;
5. поток отдаёт их в `sounddevice.OutputStream` на устройство **`HI-FI CABLE INPUT`** (WASAPI).

При `mute`/`set_volume(0)` `_AudioWriter` обнуляет сэмплы (программный mute) и пытается выставить громкость устройства через `pycaw` (`IAudioEndpointVolume`). `abort()` сбрасывает буфер PortAudio/WASAPI. На каждую фразу создаётся новый `OutputStream`/поток.

**Файл:** `src/act/core/audio/output.py` (известные проблемы: B-06, B-07, B-12)

#### Шаг 11. Виртуальный микрофон

```text
act → VB-Cable Input → Windows → приложение читает VB-Cable Output → «микрофон» персонажа
```

В OBS / VRChat / Discord нужно выбрать **выход кабеля** (`CABLE Output` / `Hi-Fi Cable Output`) как устройство ввода. Сама `act` не знает, кто слушает кабель.

#### Шаг 12. Память и пауза

После озвучивания ответа Brain:

1. добавляет в контекст сообщение пользователя и полный ответ ассистента;
2. ждёт `tts_player.wait_until_done()` (`q.join()`);
3. спит 2 секунды;
4. берёт следующее сообщение из очереди.

Ответы строго по одному; при активном чате очередь Brain переполняется и старые сообщения теряются (по задумке — отвечаем на самое свежее).

#### Шаг 13. Удалённый пульт и горячие клавиши

`StreamLoop.start()` запускает `listen_control_commands(controller)` из `adapters/redis_control.py`. Он подписан на Redis-канал `act:control` (`redis://localhost:6379`) и обрабатывает:

| Команда | Что делает |
|---|---|
| `talk` | `controller.toggle_talk()` — включает/выключает STT и Talk mode |
| `skip` | отменяет `controller.current_task` (включая LLM-стрим) и вызывает `tts_player.skip()` (очистка очереди TTS + `output.abort()` + `on_clear`) |
| `mute` | переключает `is_muted`; `output.set_volume(0.0 / 1.0)` |
| `stop` | переключает `is_stopped`; при остановке вызывает `skip()`; пока `is_stopped=True`, `Brain.enqueue()` игнорирует новые сообщения |

Запуск пульта:

- `uv run remote` — консольный `msvcrt`-пульт: `L` talk, `S` skip, `M` mute, `Q` stop/resume;
- `uv run test_0.py` — глобальные горячие клавиши через `pynput`: AI-кнопка ноутбука (`vk 255`) / `Home` / мышь «назад» (X1) → talk, `End` / мышь «вперёд» (X2) → skip, `PageUp` → mute, `PageDown` → stop.

Ограничения: при недоступном Redis подписка падает без переподключения, ошибка видна только при остановке; `remote.py` декодирует `msvcrt.getch()` как UTF-8, поэтому русская раскладка ломается (B-04).

#### Шаг 14. Логи

В консоль (stderr) идут сообщения уровня INFO+, в файл — всё (DEBUG). Логи: `logs/ГГГГ-ММ-ДД/run_ЧЧ-ММ-СС.log`.

```text
TTS: выбран движок 'silero'
SileroEngine: загружен (silero_onnx, sr=48000)
TTSPlayer: запущен (engine=silero)
STTListener: готов (...)
Brain.start: Успешно
TwitchChat подключён, слушаю
```

Часть сообщений (`Brain._process_queue`, токены LLM, ошибки Twitch, часть аудио) всё ещё печатается через `print`/traceback в stdout и в лог-файл не попадает (B-07).

---

## 4. Кто за что отвечает

| Этап | Файл | Вход | Выход | Что важно знать |
|---|---|---|---|---|
| Точка входа | `main.py` | — | запуск/остановка `StreamLoop` | `load_dotenv()` (от cwd) и `asyncio.run` |
| Оркестратор | `pipeline/stream_loop.py` | конфиг, сервисы | собранный пайплайн и главный цикл | запускает TTS, STT, Redis, аватар, Brain, Twitch |
| Чтение Twitch | `adapters/chat/twitch.py` | IRC-сокет | строки `[user]: text` в `queue.Queue` | поток; канал `#onikeloyan`; без reconnect |
| Фильтрация | `filter/filter_twitch_chat.py` | сырая строка | `ChatMessage` или `None` | `words.txt` не подключён |
| STT | `core/stt/listener.py` | микрофон | текст в `Brain.enqueue(source="creator")` | Silero VAD + GigaAM-v3; `onnx_asr` не в зависимостях; `mic_index=19` |
| Управление | `core/controller.py` | команды Redis/пульта | talk / mute / skip / stop | `controller.brain` не связывается; нет lock |
| Redis-адаптер | `adapters/redis_control.py` | pub/sub `act:control` | вызовы `StreamController` | падает при недоступном Redis, без reconnect |
| Пульт | `remote.py` | клавиши консоли | публикация в Redis | `msvcrt`, русская раскладка сломана |
| Горячие клавиши | `test_0.py` | `pynput` | публикация в Redis | требует Redis и `pynput`; AI-кнопка `vk 255` |
| Очередь и оркестрация | `services/brain.py` | `ChatMessage`/STT-промпт | промпт, фразы в TTS, action-команды | max 10; creator очищает очередь; `talk_mode` проверяется не везде |
| Контекст | `core/context.py` | сообщения | список для промпта | 10 сообщений, только RAM |
| LLM-клиент | `core/llm.py` | список сообщений | поток токенов | HTTP + NDJSON, `keep_alive=30m`; без ретраев |
| Реестр инструментов | `core/tools/registry.py` | `tool`, `arg` | `(ok, reason)` | `set_avatar`, `play_sound` |
| Исполнитель действий | `core/tools/executor.py` | `tool`, `arg` | вызов адаптера | `set_avatar` → Avatar WS; `play_sound` не реализован |
| Аватар | `adapters/avatar_ws.py` | состояние | WebSocket `stateEvents` | URL `55402`; нет reconnect; `last_state_ok` не проверяется Executor |
| Очередь озвучки | `services/tts_player.py` | фразы | вызовы движка + события субтитров | max 10; пауза 0.3 с; `_bg_tasks` не завершаются в `stop()` |
| Субтитры | `services/subtitles.py` | события TTS-плеера | `text`/`None` подписчикам + DEBUG-лог | UI/рендерера пока нет |
| TTS | `core/tts/silero_engine.py` | русский текст | `(float32 audio, 48000)` | локальный ONNX, `xenia`; путь от cwd |
| Аудиовыход | `core/audio/output.py` | аудио-чанки | PCM в VB-Cable | ресемплинг, stereo, pycaw-громкость, отдельный поток |
| Конфиг TTS | `core/tts/config.py` | `config/tts.yaml` | `TTSConfig` | fallback не подключён |
| Логирование | `core/setup_loguru.py` | `logs/` | консоль + файл запуска | часть ошибок идёт мимо логов |
| Проверка LLM | `check_llm.py` | `.env`/env | один ответ LLM в консоль | не вызывает `load_dotenv()` (B-05) |

### 4.1. Контракты данных

| Данные | Кто создаёт | Кто потребляет | Форма |
|---|---|---|---|
| IRC-строка | Twitch | `TwitchChat` | `str` |
| `[user]: text` | `TwitchChat` | `StreamLoop.run` | `str` |
| `ChatMessage` | фильтр | `StreamLoop` / Brain | dataclass `user`, `text` |
| payload чата | `StreamLoop.run` | Brain | `dict` с `user`, `text`, `meta={"source":"twitch"}`, `ts` |
| STT-промпт | `STTListener` | `StreamLoop._on_creator_prompt` → Brain | `str`, `meta={"source":"creator","priority":True}` |
| prompt | Brain | `LLMClient` | `list[dict]` roles `system`/`user`/`assistant` |
| token | `LLMClient` | Brain | `str` |
| action tag | LLM | Brain → registry → Executor | `[ACTION: <tool> <arg>]` в начале ответа |
| avatar message | `AvatarClient` | внешний аватар | `"nodes:" + json({"event":"payload","type":"stateEvents","id":"mini","payload":{"event":"set","state":...}})` |
| Redis command | `remote.py` / `test_0.py` | `StreamController` | `talk` / `skip` / `mute` / `stop` |
| phrase | Brain | `TTSPlayer` | `str` |
| subtitle event | `TTSPlayer` | `SubtitleService` | `str` / `None` |
| audio chunk | TTS-движок | `AudioOutput` | `(np.ndarray, int)` |
| PCM | `AudioOutput` | VB-Cable | `np.ndarray float32` |

---

## 5. Очереди и потоки

```text
Twitch (поток)
  └─ queue.Queue                     без лимита
        └─ StreamLoop.run: фильтр
              └─ Brain.queue         max 10   ← переполнение/creator: старые удаляются
                    └─ LLM           1 запрос за раз
                          ├─ предложения → TTS.queue   max 10
                          │                     └─ Silero     1 фраза за раз
                          │                           └─ AudioWriter.queue → VB-Cable
                          └─ ACTION → отдельная задача → Executor → Avatar WS

Микрофон (thread) → _raw_queue → VAD-поток → _phrase_queue → STT-поток → Brain (creator)

Redis (pub/sub) → StreamController → STT / TTSPlayer / Brain
```

Что важно на практике:

- **Один ответ за раз**: Brain ждёт озвучку + 2 с паузы.
- **STT-потоки блокируются на `queue.get()`** и не будятся при `stop()` — daemon-потоки остаются висеть (B-28).
- **Talk mode**: новые сообщения Twitch игнорируются в `StreamLoop.run` и `Brain.enqueue`, но старые элементы очереди Brain сейчас не очищаются из-за `controller.brain = None` и обрабатываются (B-29).
- **Переполнение Brain**: все старые сообщения выбрасываются; сообщение создателя дополнительно очищает очередь перед постановкой.
- **`skip`** чистит очередь TTS и отменяет текущую задачу Brain/LLM (B-09).
- **Остановка (`Ctrl+C`)**: отменяет `control_task`, останавливает Brain (с выгрузкой модели), TTS, Twitch, STT (потоки не join), Avatar и очищает субтитры.

---

## 6. Внешние системы

### 6.1. Twitch

- Подключение: `irc.chat.twitch.tv:6697`, TLS.
- Авторизация анонимная, ник `justinfan84732`.
- Канал: `#onikeloyan` (зашит в `TwitchChat.CHAN`).
- Программа отвечает на `PING`.
- Автопереподключения нет: при обрыве сообщения не приходят до перезапуска (B-11).
- Ошибки соединения печатаются в stdout.

### 6.2. Google Colab + Ollama + Cloudflare

Модель работает в Colab на GPU:

1. установить Ollama;
2. запустить `ollama serve` на `0.0.0.0:11434`;
3. скачать модель `gemma3:12b` (зашита в ноутбуке);
4. запустить FastAPI-прокси на `:11435`;
5. поднять Cloudflare Tunnel на прокси;
6. записать URL в `.env`:

```env
OLLAMA_BASE_URL=https://xxxx.trycloudflare.com
```

```text
act (ПК) --HTTPS--> Cloudflare Tunnel --> FastAPI :11435 --> Ollama :11434 --> gemma3:12b
```

Нюансы:

- URL меняется после каждого перезапуска Colab; если бот замолчал — проверьте `.env`.
- Модель скачивается заново в новой сессии без сохранённого диска.
- `keep_alive=30m`.
- Прогрев LLM при старте — до 180 с таймаута.
- Прокси без аутентификации; не публикуйте туннель надолго (B-19, B-24).
- Модель в ноутбуке (`ollama pull gemma3:12b`) и в `Brain(model="gemma3:12b")` задана отдельно (B-21).

**Файл серверной части:** `google_colab.ipynb`

### 6.3. VB-Cable

`AudioOutput.find_vbcable_devices()` ищет устройство воспроизведения с именем **`HI-FI CABLE INPUT`**, host API **Windows WASAPI** и минимум `target_ch` каналов. Если не найдено — `TTSPlayer.start()` падает с `VB-Cable не найден`.

После записи в `HI-FI CABLE INPUT` приложение-потребитель выбирает **выход кабеля** (`CABLE Output` / `Hi-Fi Cable Output`) как микрофон.

Нюансы:

- `device_index` из `config/tts.yaml` фактически игнорируется: устройство ищется заново.
- `target_sr` перезаписывается частотой устройства.
- Громкость через `pycaw` привязывается по точному имени `FriendlyName`; при неудаче работает только программный mute.

### 6.4. Микрофон и STT

- `STTListener` подключается к `sd.InputStream` с `mic_index=19` (встроенный микрофон WASAPI, 48 кГц, 2 канала). Индекс меняется в `core/stt/listener.py`.
- VAD: собственный ONNX-раннер `core/stt/vad.py` (модель `silero_vad.onnx`, `onnxruntime`, без torch), `VADIterator(threshold=0.55, min_silence_duration_ms=700)`; аудио ресемплится в 16 кГц; pre-buffer 15 чанков (~480 мс); минимальная длина фразы 0.4 с.
- Распознавание: `onnx_asr.load_model("gigaam-v3-e2e-rnnt")`, русский язык; слова-паразиты в конце фразы («эм», «мм», «ну», «типа», «короче», «значит») склеиваются со следующей частью.
- Микрофон выключен по умолчанию и включается командой `talk`.
- **`onnx-asr` сейчас не указан в `pyproject.toml`** — установите отдельно (`uv add onnx-asr`), иначе импорт `StreamLoop`/`STTListener` упадёт.
- Нет подавления эха: если TTS слышно в микрофон, STT может распознать саму стримершу (B-28).
- Модели загружаются при старте приложения, даже если Talk mode не используется.

### 6.5. Аватар (WebSocket)

`AvatarClient` подключается к `ws://127.0.0.1:55402?n=LatencyTest`, ждёт приветствие до 2 с, пропускает его. Если подключиться не удалось — работает дальше (`_ws=None`, `connected=False`), но `set_avatar` реально ничего не отправит.

Формат:

```text
nodes:{"event":"payload","type":"stateEvents","id":"mini","payload":{"event":"set","state":"<state>"}}
```

Состояния из реестра: `happy`, `sad`, `angry`, `neutral`, `talking`. Флаги `connected` и `last_state_ok` доступны, но `Executor` их не проверяет и всё равно пишет `ACTION execute`. Автопереподключения нет; при ошибке отправки `_ws` сбрасывается, но `start()` автоматически не вызывается. `test_avatar.py` всё ещё использует порт `55639` (B-03).

### 6.6. Redis-пульт и горячие клавиши

- Адрес: `redis://localhost:6379`, канал `act:control`; зашито в `adapters/redis_control.py` и `remote.py`.
- Команды: `talk`, `skip`, `mute`, `stop`.
- Запуск: `uv run remote` (`msvcrt`, английская раскладка) или `uv run test_0.py` (`pynput` + Redis, глобальные клавиши/AI-кнопка/мышь).
- Требуется запущенный Redis. При недоступном Redis подписка падает без переподключения; ошибка появляется только при остановке `act` (B-04).
- `test_0.py` использует inline-зависимости PEP 723 (`pynput`, `redis`); AI-кнопка определяется по `vk == 255` и зависит от ноутбука.

---

## 7. Где что лежит

```text
act/
├─ src/act/
│  ├─ main.py                     точка входа: StreamLoop, запуск/остановка
│  ├─ remote.py                   консольный Redis-пульт (msvcrt)
│  ├─ check_llm.py                ручная проверка связи с LLM
│  ├─ pipeline/
│  │  └─ stream_loop.py           оркестратор: TTS, STT, Redis, аватар, Brain, Twitch
│  ├─ adapters/
│  │  ├─ chat/twitch.py           Twitch IRC-клиент (поток)
│  │  ├─ avatar_ws.py             WebSocket-клиент аватара
│  │  └─ redis_control.py         подписка на Redis-команды
│  ├─ filter/
│  │  ├─ filter_twitch_chat.py    фильтр мусора
│  │  └─ words.txt                словарь банвордов (не подключён)
│  ├─ services/
│  │  ├─ brain.py                 очередь, промпт, LLM → TTS/ACTION
│  │  ├─ tts_player.py            очередь фраз + события субтитров
│  │  ├─ subtitles.py             SubtitleService (события + подписчики)
│  │  └─ README.md                ТЗ на управление пайплайном (не реализовано полностью)
│  └─ core/
│     ├─ llm.py                   HTTP-клиент Ollama (стриминг)
│     ├─ context.py               память на 10 сообщений
│     ├─ controller.py            StreamController: talk / mute / skip / stop
│     ├─ stt/listener.py          Silero VAD + GigaAM-v3 (STT)
│     ├─ setup_loguru.py          настройка логов
│     ├─ events.py                закомментированный мёртвый файл
│     ├─ audio/output.py          ресемплинг, stereo, VB-Cable, громкость, abort
│     ├─ tools/
│     │  ├─ registry.py           реестр инструментов и валидация
│     │  └─ executor.py           исполнитель действий → AvatarClient
│     └─ tts/
│        ├─ base.py               интерфейс TTS-движка
│        ├─ registry.py           выбор движка по имени
│        ├─ config.py             чтение config/tts.yaml
│        ├─ silero_engine.py      локальный Silero (используется)
│        ├─ kokoro_engine.py      Kokoro (пути в конфиге неверные)
│        └─ fallback_engine.py    цепочка движков (не подключена)
├─ config/
│  ├─ system.yaml                 характер персонажа и действия
│  └─ tts.yaml                    движок, голос, аудио
├─ docs/
│  ├─ HOW_IT_WORKS.md             этот документ
│  └─ pipeline.svg                визуальная схема
├─ README.md                      инструкция для GitHub
├─ TODO.md                        баги и бэклог
├─ test_0.py                      глобальные горячие клавиши (pynput + Redis)
├─ test_stt.py                    ручной тест VAD + GigaAM
├─ test_avatar.py                 ручной замер задержки аватара
├─ measure_silero_latency.py      ручной бенчмарк Silero
├─ google_colab.ipynb             Ollama + прокси + туннель
├─ tts_models/                    ONNX-модели (в git не входят)
├─ packages/silero-tts-onnx/      вендорная библиотека Silero TTS
├─ logs/                          логи по датам
├─ .env                           OLLAMA_BASE_URL (в git не входит)
└─ pyproject.toml                 зависимости и команды `act`, `remote`
```

`packages/silero-tts-onnx/` — отдельная библиотека для русского Silero TTS; приложение использует класс `SileroTTS`.

---

## 8. Как запустить

### 8.1. Что нужно заранее

- Windows 10/11;
- Python 3.14 (`.python-version`);
- [uv](https://docs.astral.sh/uv/);
- **VB-Audio Hi-Fi Cable**;
- интернет;
- аккаунт Google для Colab (GPU T4);
- для STT: микрофон и пакет `onnx-asr` (сейчас не в `pyproject.toml`);
- по желанию: Redis на `localhost:6379`, клиент аватара на `ws://127.0.0.1:55402`.

### 8.2. Установка

```powershell
uv sync
uv add onnx-asr
```

`uv sync` ставит зависимости и локальный пакет `silero-onnx-tts`. `uv add onnx-asr` нужен, потому что `listener.py` импортирует `onnx_asr`, а в `pyproject.toml` его пока нет; смотрите `faster-whisper` в зависимостях — он сейчас не используется.

> Запускайте `act` из корня проекта: путь к Silero-модели относительный (B-08).

### 8.3. Запуск LLM в Colab

1. Откройте `google_colab.ipynb`, выберите GPU (T4).
2. Выполните ячейки: установка Ollama → `ollama serve` → `ollama pull gemma3:12b` → FastAPI-прокси → Cloudflare Tunnel.
3. Скопируйте URL `https://....trycloudflare.com`.
4. Создайте `.env`:

```env
OLLAMA_BASE_URL=https://....trycloudflare.com
```

Проверка: `URL/api/tags` возвращает JSON со списком моделей.

### 8.4. Запуск act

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

Остановка — `Ctrl+C`: `main()` в `finally` вызывает `StreamLoop.stop()`, который останавливает Brain, TTS, Twitch, STT, аватар, очищает субтитры и отменяет Redis-задачу.

### 8.5. STT и Talk mode

STT стартует вместе с приложением, но микрофон выключен. Включение:

- `uv run remote` → `L`;
- `uv run test_0.py` → AI-кнопка / `Home` / мышь «назад»;
- вручную в Redis: `PUBLISH act:control talk`.

Выключение тем же действием: микрофон в муте, текущий ответ договаривается, возвращается Twitch-чат. Подробнее о пайплайне — шаг 8 в разделе 3.1.

### 8.6. Пульт и горячие клавиши

```powershell
# Redis должен быть запущен
uv run remote        # L / S / M / Q, английская раскладка
uv run test_0.py     # глобальные клавиши и AI-кнопка (pynput + Redis)
```

### 8.7. Проверка только LLM

```powershell
uv run python -m act.check_llm
```

Скрипт не вызывает `load_dotenv()` (B-05), поэтому до исправления задайте переменную вручную:

```powershell
$env:OLLAMA_BASE_URL = "https://....trycloudflare.com"
uv run python -m act.check_llm
```

---

## 9. Если что-то не работает

| Симптом | Вероятная причина | Что проверить |
|---|---|---|
| `ModuleNotFoundError: No module named 'onnx_asr'` | `onnx-asr` не установлен (B-27) | `uv add onnx-asr` или добавить зависимость в `pyproject.toml` |
| `TTSPlayer: VB-Cable не найден` | нет `HI-FI CABLE INPUT` или это обычный VB-Cable | установить VB-Audio Hi-Fi Cable; проверить устройства Windows |
| `Не удалось загрузить модель LLM` | Colab спит, туннель/URL устарел, модель не скачана | открыть `OLLAMA_BASE_URL/api/tags`, обновить `.env`, перезапустить `act` |
| `check_llm` стучится в `localhost` | не загружен `.env` (B-05) | задать `$env:OLLAMA_BASE_URL` или исправить `check_llm.py` |
| Текст в логе есть, звука нет | ошибка TTS/PortAudio (B-06), не тот кабель, громкость 0 | `TTS ... Ошибка`; stderr на traceback PortAudio; выход кабеля в OBS/Discord |
| Ошибка в консоли есть, в файле лога нет | `print`/traceback вместо Loguru (B-07) | проверять stdout; исправить логирование |
| `[ACTION: ...]` не срабатывает | битый аргумент/инструмент, `play_sound` не реализован (B-02), аватар недоступен (B-03) | лог `ACTION rejected`/`ACTION dispatch`; `AvatarClient`; `last_state_ok` |
| `play_sound` не звучит | не реализован в `Executor` (B-02) | реализовать или убрать из промпта/реестра |
| STT не слушает | Talk mode выключен, неверный `mic_index` (19), нет `onnx-asr`/моделей | включить `talk`, проверить устройство в `listener.py`, лог `STTListener` |
| STT слышит саму стримершу | нет подавления эха TTS (B-28) | выключить громкость/использовать наушники; в будущем echo suppression |
| В Talk mode отвечает на старые сообщения чата | `controller.brain` не установлен, очередь Brain не очищена (B-29) | исправить связку в `StreamLoop`/`Controller` |
| `WARNING Redis-пульт: Error ... connecting to localhost:6379` при выходе | Redis не запущен, фоновая задача упала при старте (B-04) | запустить Redis; исправить reconnect |
| Пульт не реагирует на русской раскладке | `msvcrt.getch().decode("utf-8")` (B-04) | английская раскладка или исправление `remote.py` |
| Не найден каталог модели Silero / Kokoro | запуск не из корня; неверные пути Kokoro (B-08) | запускать из корня; исправить пути/резолвинг |
| Twitch-сообщения пропали | IRC-поток умер, reconnect нет (B-11) | перезапустить; проверить лог подключения |
| Ответы с задержкой, сообщения теряются | очередь Brain max 10, пауза 2 с, медленный TTS | это задумано; уменьшить поток/ускорить TTS |
| Кракозябры в PowerShell | лог в UTF-8, PowerShell читает как ANSI | `Get-Content -Encoding utf8 ...` или VS Code |
| Колокольчик/эхо в микрофоне | TTS из колонок попадает в микрофон (B-28) | наушники/подавление эха |
| После перезапуска Colab бот молчит | старый URL в `.env` | обновить `OLLAMA_BASE_URL` и перезапустить |

### 9.1. Как код реагирует на ошибки

| Где | Что происходит |
|---|---|
| Twitch-поток | исключение → поток завершается; reconnect нет; traceback в stdout |
| Фильтр | сообщение не попадает дальше |
| LLM | исключение ловится в `Brain._process_queue` и печатается в stdout, контекст не обновляется, сообщение теряется |
| Brain / ACTION | ошибки парсера логируются; задачи действий не отслеживаются (B-10) |
| TTS | ошибка синтеза логируется, очередь продолжает работу |
| Аудиовыход | ошибки PortAudio в не-abort случае могут потеряться (B-06) |
| VB-Cable | на старте `TTSPlayer` падает, программа завершается |
| STT | ошибка загрузки моделей роняет `StreamLoop.start()`; ошибки callback в `_schedule()` не логируются (B-28) |
| Redis-пульт | ошибка подключения всплывает только при остановке как `WARNING`; во время работы пульт недоступен (B-04) |
| AvatarClient | при старте/отправке ошибки логируются, reconnect нет; Executor не проверяет результат |
| Shutdown | ошибка выгрузки LLM логируется, остальные сервисы всё равно останавливаются; STT-потоки не join |

---

## 10. Что реально работает, а что нет

### 10.1. Работает сейчас (по коду)

- чтение публичного Twitch-чата (`#onikeloyan`);
- фильтрация мусора (кроме банвордов — не подключены);
- очередь Brain, системный промпт, память на 10 сообщений;
- стриминговый ответ Ollama;
- нарезка на предложения и локальный Silero TTS;
- вывод звука в VB-Cable, mute/abort;
- ветка `[ACTION: ...]` → `set_avatar` → WebSocket аватара (если аватар доступен);
- `SubtitleService`: события show/hide/clear + DEBUG-логи + подписка;
- Redis-команды `talk / skip / mute / stop` (если Redis запущен и задача не упала);
- STT-конвейер Silero VAD + GigaAM-v3 и Talk mode (после установки `onnx-asr` и настройки микрофона; есть баги B-28, B-29);
- глобальные горячие клавиши `test_0.py`;
- логирование (частично) и штатная остановка.

### 10.2. Есть в коде, но не подключено / не работает

| Что | Где | Почему |
|---|---|---|
| `play_sound` | `core/tools/executor.py` | реестр/промпт есть, реализации звука нет (B-02) |
| `set_expression` / `set_state` в Executor | `core/tools/executor.py` | ветки есть, но registry их не разрешает |
| `FallbackEngine` | `core/tts/factory.py`, `fallback_engine.py` | `tts.fallback` не читается фабрикой; `load()` не перебирает движки |
| Kokoro TTS | `core/tts/kokoro_engine.py`, `config/tts.yaml` | пути в конфиге не совпадают с `tts_models/kokoro_onnx/`; загрузка блокирует loop |
| Edge TTS | `config/tts.yaml`, `pyproject.toml` | движка нет |
| Piper-модель | `tts_models/ru_RU-irina-medium.onnx` | файла движка нет |
| `words.txt` | `filter/words.txt` | не читается, `banned_words=[]` (B-15) |
| `check_llm.py` | `src/act/check_llm.py` | не загружает `.env`, не закрывает клиент в `finally` (B-05) |
| `measure_silero_latency.py` | корень | путь модели по умолчанию устарел, `--sample-rate` не используется (B-20) |
| Рендерер субтитров | — | UI/OBS/WebSocket-подписчика пока нет, только DEBUG-лог |
| `onnx-asr` | `pyproject.toml` | импортируется в `listener.py`, но не указан в зависимостях (B-27) |
| Автопереподключение Twitch/Redis/аватара | adapters | отсутствует (B-03, B-04, B-11) |
| Ретраи LLM | `core/llm.py` | отсутствуют (B-13) |
| Подавление эха TTS → микрофон | `core/stt/listener.py` | нет связи с TTSPlayer (B-28) |

### 10.3. Только в планах (из `services/README.md` и заметок)

- `pause` / `resume` с состояниями `IDLE/ACTIVE/PAUSED/STOPPING/STOPPED` и общим `asyncio.Lock`;
- `PipelineController`, `LLMWorker.cancel()`, `accepting_new`;
- лимит длины фразы 300 символов и принудительный флаш через 5 с;
- липсинк/мимика рта, PNG-анимация при звуке;
- `RemoteTTSEngine`, Edge TTS, Piper;
- `/cancel` на Colab-прокси;
- долговременная память, история между запусками, мультиканальность.

### 10.4. Легаси и мёртвый код

- `src/act/pipeline/stream_loop.py` — актуальный оркестратор (не легаси).
- `src/act/core/events.py` — закомментирован.
- `src/act/actors/__init__.py` — пустой пакет.
- `src/act/__init__.py` — неиспользуемая `main()` с `Hello from act!`.
- `src/act/services/README.md` — ТЗ/план с нереализованными пунктами и служебной фразой в конце; не описание текущей реализации.
- `plan.txt`, `EVENT.md` — исторические заметки.
- `test_stt.py` — ручной прототип STT (не подключён к приложению, дублирует часть `listener.py`).

---

## 11. Словарь

| Термин | Что это простыми словами |
|---|---|
| **LLM** | Языковая модель; здесь `gemma3:12b` в Ollama. |
| **Ollama** | Программа, запускающая LLM и отдающая HTTP API. |
| **Токен** | Кусочек текста, которым модель отвечает по частям. |
| **Стриминг** | Ответ приходит постепенно, а не целиком в конце. |
| **TTS** | Text-to-Speech, синтез речи из текста (здесь Silero). |
| **STT** | Speech-to-Text, распознавание речи (здесь Silero VAD + GigaAM-v3). |
| **VAD** | Детектор речи (Voice Activity Detection), определяет начало/конец фразы. |
| **Talk mode** | Режим «слушаю только создателя»: микрофон включён, Twitch-чат игнорируется. |
| **Горячие клавиши** | `test_0.py` на `pynput` → команды в Redis (`talk/skip/mute/stop`). |
| **ONNX** | Формат моделей для быстрого запуска без тяжёлых зависимостей. |
| **Colab** | Облачный ноутбук Google с GPU. |
| **Cloudflare Tunnel** | Публичный HTTPS-адрес, пробрасывающий трафик на Colab. |
| **NDJSON** | Поток, где каждая строка — отдельный JSON. |
| **VB-Cable** | Виртуальный аудиокабель: `act` пишет звук, OBS/VRChat читают его как микрофон. |
| **WASAPI** | Windows-аудио-API, через который идёт вывод в кабель. |
| **Backpressure** | Очередь заполнена — производитель ждёт, а не копит бесконечно. |
| **Контекст** | Последние сообщения диалога, которые видит LLM. |
| **Системный промпт** | Инструкция характера и правил персонажа (`config/system.yaml`). |
| **ACTION** | Тег `[ACTION: tool arg]` в начале ответа LLM → вызов инструмента. |
| **Executor** | Исполнитель действий: получает `tool/arg` от Brain и вызывает адаптер. |
| **Registry** | Реестр разрешённых инструментов и значений аргументов. |
| **Avatar WebSocket** | Локальный WebSocket-протокол внешнего аватара; шлём `stateEvents`. |
| **SubtitleService** | Отдельный сервис событий субтитров: хранит текст и уведомляет подписчиков. |
| **Redis-пульт** | Публикация команд `talk/skip/mute/stop` в Redis-канал `act:control`. |
| **StreamLoop** | Оркестратор в `pipeline/stream_loop.py`: собирает сервисы и крутит главный цикл. |

---

## 12. Как читать код без ИИ

Начните с `src/act/main.py` → `src/act/pipeline/stream_loop.py`:

```text
main.py
├─ load_dotenv()
├─ setup_loguru(logs/)
└─ StreamLoop(project_root)
   ├─ start():
   │  ├─ TTSConfig.load("config/tts.yaml")
   │  ├─ AudioOutput(...)
   │  ├─ build_engine(cfg)                  → SileroEngine
   │  ├─ SubtitleService()
   │  ├─ TTSPlayer(engine, output, callbacks).start()
   │  ├─ STTListener(on_prompt=_on_creator_prompt).start() в to_thread
   │  ├─ StreamController(tts, stt=stt)
   │  ├─ asyncio.create_task(listen_control_commands(controller))  → Redis
   │  ├─ AvatarClient().start(); Executor(avatar)
   │  ├─ Brain(tts, controller, executor).start()  → LLM + очередь
   │  ├─ TwitchChat().start()                      → поток IRC
   │  └─ FilterTwitchChat(banned_words=[])
   └─ run():
      while True:
        raw = message_queue.get(...)               → [user]: text
        if controller.talk_mode: continue
        chat_filter.filter_one(raw)                → ChatMessage | None
        brain.enqueue(user, text, meta={"source":"twitch"})
```

Дальше по веткам:

```text
Brain._process_queue()
└─ _handle_item()
   ├─ _build_prompt()          system + context + text
   ├─ _stream_llm()            LLMClient.stream_ask_generator()
   └─ _flush_tts_buffer()      токены → предложения → tts_player.speak()
        ├─ _try_extract_action() → registry.validate() → Executor.execute()
        │                            └─ AvatarClient.set_state() → WebSocket
        └─ TTSPlayer._process_queue()
           ├─ _emit(on_phrase_started) → SubtitleService
           ├─ engine.synthesize(text) → Silero
           ├─ AudioOutput.play(chunks) → _AudioWriter → VB-Cable
           └─ finally: _emit(on_phrase_finished) → SubtitleService

STTListener:
  InputStream → _raw_queue → _vad_worker → _phrase_queue → _stt_worker
    → _emit_prompt → loop.call_soon_threadsafe → StreamLoop._on_creator_prompt
    → Brain.enqueue(source="creator")
```

### 12.1. Куда идти, если хочется поменять…

| Хочу поменять | Файл |
|---|---|
| Канал Twitch | `adapters/chat/twitch.py` → `CHAN` |
| Характер и правила действий | `config/system.yaml` |
| Инструменты действий | `core/tools/registry.py` + `executor.py` + `config/system.yaml` |
| Модель LLM | `services/brain.py` + `google_colab.ipynb` |
| Адрес LLM | `.env` → `OLLAMA_BASE_URL` |
| Адрес/состояния аватара | `adapters/avatar_ws.py`, `core/tools/registry.py` |
| Микрофон, VAD, STT-модель | `core/stt/listener.py` |
| Redis URL/канал | `adapters/redis_control.py`, `remote.py`, `test_0.py` |
| Движок/голос TTS | `config/tts.yaml` |
| Правила фильтра/банворды | `filter/filter_twitch_chat.py`, `filter/words.txt` |
| Память диалога | `core/context.py` |
| Разбиение ответа на фразы | `services/brain.py` → `_flush_tts_buffer()` |
| Пауза между ответами | `services/brain.py` → `asyncio.sleep(2.0)` |
| Аудиоустройство | `core/audio/output.py` |
| События субтитров | `services/subtitles.py`, callbacks в `services/tts_player.py` |
| Горячие клавиши | `test_0.py` |

### 12.2. Три правила, которые сэкономят время

1. **Актуальная точка входа — `main.py` → `pipeline/stream_loop.py`.** `services/README.md` — это ТЗ, а не описание текущего кода.
2. **Очереди и потоки — границы между мирами.** Twitch-поток → `queue.Queue`; микрофон → `_raw_queue`/`_phrase_queue`; Brain → `asyncio.Queue`; TTS → `asyncio.Queue`; Redis pub/sub → `StreamController`.
3. **Если меняете API между модулями — меняйте обе стороны и проверяйте `TODO.md`.** `Brain` → `tts_player.speak()`, `TTSPlayer` → `engine.synthesize()`, `Brain` → `registry` → `Executor` → `AvatarClient`, `TTSPlayer` → callbacks → `SubtitleService`.
