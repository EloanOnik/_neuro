# act: как работает проект

> Документ для человека, который не открывал код. Сначала — «чёрный ящик»: что подаём на вход и что получаем на выходе. Потом — что происходит внутри, по шагам.
>
> Визуальная схема: **[pipeline.svg](pipeline.svg)** (открывается в браузере и на GitHub).
>
> Состояние кода: **18.12.2026**, коммит `8e7a552` + незакоммиченные изменения рабочего дерева (ветка `ACTION`, `Executor`, `AvatarClient`, `StreamController`, Redis-пульт). Список известных багов и недочётов — **[TODO.md](../TODO.md)**.

---

## 1. В двух словах

**act** — это озвученный персонаж для стрима. Программа:

1. слушает Twitch-чат;
2. отбрасывает мусор;
3. отправляет сообщение языковой модели (LLM);
4. получает ответ потоком;
5. режет ответ на предложения и озвучивает их локальным TTS;
6. отдаёт звук в виртуальный аудиокабель;
7. умеет выполнять действия из ответа LLM (например, отправить состояние аватару по WebSocket);
8. принимает команды удалённого пульта через Redis (`skip`, `mute`, `stop`).

Дальше OBS, VRChat, Discord или другая программа берут звук из кабеля как **микрофон** — и зрители слышат голос персонажа.

Короткая цепочка:

```text
Twitch-чат → фильтр → Brain → Ollama (Colab) → предложения → Silero TTS → VB-Cable → OBS/VRChat
   вход                                              └─ [ACTION: ...] → реестр → Executor → Avatar WS
Redis-пульт (skip / mute / stop) ───────────────────→ StreamController → TTSPlayer / Brain
```

> ⚠️ Ветка `ACTION` сейчас сломана багом парсера (`IndexError` на любом теге) и несинхронизированными инструментами — подробности в [TODO.md](../TODO.md), пункты **B-01**, **B-02**, **B-03**. Ниже описано и то, как код задуман, и текущее фактическое состояние.

---

## 2. Чёрный ящик: входы и выходы

### 2.1. Что подаётся на вход

| Вход | Пример | Где задаётся | Обязателен |
|---|---|---|---|
| Сообщения из Twitch-чата | `[vasya]: привет, Ая!` | канал зашит в коде: `#onikeloyan` (`TwitchChat.CHAN`) | да |
| Характер персонажа и инструкции по действиям | «Ты — Ая, стримерша-вайфу…» | `config/system.yaml` | да |
| Движок и голос TTS | `silero`, голос `xenia` | `config/tts.yaml` | да |
| Адрес языковой модели | `https://xxx.trycloudflare.com` | `.env` → `OLLAMA_BASE_URL` | да |
| Модель TTS | ONNX-файлы Silero | `tts_models/silero_onnx/` | да |
| Модель LLM | `gemma3:12b` | скачивается в Google Colab | да |
| Виртуальный кабель | VB-Audio Hi-Fi Cable | установлен в Windows | да |
| Аватар | WebSocket `ws://127.0.0.1:55639?n=LatencyTest` | зашит в `AvatarClient` (`adapters/avatar_ws.py`) | нет, подключается необязательно |
| Redis-пульт | `redis://localhost:6379`, канал `act:control` | `adapters/redis_control.py` + `remote.py` | нет, но без Redis пульт не работает |

### 2.2. Что получается на выходе

| Выход | Формат | Куда попадает |
|---|---|---|
| Голос персонажа | PCM `float32`, stereo, частота кабеля (обычно 48 кГц) | VB-Cable Input; приложение читает выход кабеля (CABLE Output / Hi-Fi Cable Output) |
| Текст ответа LLM | токены и предложения | консоль (`print`) + лог (уровень DEBUG) |
| Память диалога | 10 последних сообщений | оперативная память, `ChatContext` |
| Команды аватару | JSON `stateEvents` через `nodes:`-сообщение WebSocket | внешний клиент аватара (если запущен) |
| Логи запуска | текст UTF-8 | `logs/ГГГГ-ММ-ДД/run_ЧЧ-ММ-СС.log` |

### 2.3. Чего проект **не** делает

- не пишет сообщения обратно в Twitch-чат — только слушает;
- не рисует аватар и не двигает губы (липсинк — пункт в `TODO.md`); он только отправляет внешнему аватару строковое состояние;
- не воспроизводит `play_sound` — инструмент объявлен в промпте и реестре, но в `Executor` не реализован (B-02);
- не имеет отдельных `pause` / `resume` и горячих клавиш в основном процессе — есть только Redis-пульт с `skip`, `mute` (пауза звука) и `stop` (пауза приёма сообщений);
- не хранит историю между запусками;
- не обслуживает несколько каналов одновременно;
- не работает без Windows: аудиовыход завязан на WASAPI и VB-Cable, `remote.py` использует `msvcrt`;
- не имеет тестов самого приложения (см. `TODO.md` B-22).

---

## 3. Общая схема

![Схема пайплайна act](pipeline.svg)

Если картинка не открылась, вот та же схема текстом:

```mermaid
flowchart LR
    subgraph EXT["Внешний мир"]
        TW["Twitch-чат<br/>#onikeloyan"]
        RM["Redis-пульт<br/>act:control<br/>skip / mute / stop"]
        AV["Клиент аватара<br/>ws://127.0.0.1:55639"]
    end

    subgraph PC["Ваш ПК (Windows)"]
        TC["TwitchChat<br/>IRC-поток + queue.Queue"]
        FL["FilterTwitchChat<br/>боты / ссылки / мусор"]
        BR["Brain<br/>очередь ≤ 10<br/>промпт + контекст"]
        SB["Сборка предложений<br/>токены → фразы"]
        AC["ACTION-ветка<br/>registry → Executor"]
        CT["ChatContext<br/>10 сообщений"]
        TP["TTSPlayer<br/>очередь фраз ≤ 10"]
        SI["Silero TTS<br/>ONNX, русский"]
        AO["AudioOutput<br/>ресемплинг + стерео"]
        VB["VB-Cable Input"]
        CTRL["StreamController<br/>mute / skip / stop"]
        RD["Redis-адаптер"]
        LG["Логи"]
    end

    subgraph CLOUD["Google Colab (GPU)"]
        TU["Cloudflare Tunnel<br/>публичный HTTPS"]
        PX["FastAPI-прокси<br/>:11435"]
        OL["Ollama<br/>:11434<br/>gemma3:12b"]
    end

    APP["OBS / VRChat / Discord<br/>читают выход кабеля"]

    TW -->|"IRC / TLS"| TC
    TC -->|"строка [user]: text"| FL
    FL -->|"ChatMessage"| BR
    BR <--> CT
    BR -->|"prompt"| TU
    TU --> PX
    PX --> OL
    OL -->|"NDJSON: токены"| PX
    PX --> TU
    TU -->|"HTTPS"| BR
    BR --> SB
    SB -->|"фразы"| TP
    TP --> SI
    SI -->|"audio 48k"| AO
    AO --> VB
    VB --> APP
    BR -.->|"[ACTION: tool arg]"| AC
    AC -.->|"stateEvents"| AV
    RM --> RD --> CTRL
    CTRL -.-> TP
    CTRL -.-> BR
    BR -.-> LG
    TP -.-> LG
    TC -.-> LG
```

### 3.1. Одно сообщение — по шагам

Ниже — то, что делает **текущий код**, а не только описание из ТЗ.

#### Шаг 1. Twitch-чат

Зритель пишет в чат:

```text
Привет, Ая! Как дела?
```

На уровне сети Twitch присылает IRC-строку вида:

```text
:vasya!vasya@vasya.tmi.twitch.tv PRIVMSG #onikeloyan :Привет, Ая! Как дела?
```

`TwitchChat` ловит её регуляркой `MESSAGE_REGEX` и превращает в простую строку:

```text
[vasya]: Привет, Ая! Как дела?
```

и кладёт в `queue.Queue`. Это обычная потокобезопасная очередь: сеть работает в отдельном потоке, а остальная программа — в `asyncio`. Канал `#onikeloyan` зашит в `TwitchChat.CHAN`; авторизация анонимная (`justinfan84732`). Автопереподключения нет: при обрыве поток завершается, и сообщения перестают приходить до перезапуска (B-11).

**Файл:** `src/act/adapters/chat/twitch.py`

#### Шаг 2. Запуск и главный цикл

`main.py` создаёт `StreamLoop` из `src/act/pipeline/stream_loop.py`, вызывает `await stream_loop.start()`, а затем `await stream_loop.run()`. В `start()` собираются все сервисы (TTS, контроллер, Redis-пульт, аватар, Brain, Twitch). В `run()` цикл забирает строку из `TwitchChat.message_queue` через `asyncio.to_thread(..., timeout=2)`, передаёт фильтру и вызывает `Brain.enqueue()`.

**Файлы:** `src/act/main.py`, `src/act/pipeline/stream_loop.py`

#### Шаг 3. Фильтр

`FilterTwitchChat.filter_one()` выбрасывает:

- сообщения чат-ботов (`nightbot`, `streamelements`, `moobot`, `fossabot`, `wizebot`);
- команды, начинающиеся с `!`;
- ссылки, содержащие `http://`, `https://`, `www.`;
- слишком короткие (< 3 символов) и слишком длинные (> 300);
- строки без букв и цифр;
- чистый смех и реакции (`xd`, `хаха`, `lul`, `???`, `)))`);
- запрещённые слова из `banned_words`.

Важно: в `StreamLoop.start()` фильтр создаётся как `FilterTwitchChat(banned_words=[])`, а словарь `src/act/filter/words.txt` никем не читается. То есть банворды сейчас фактически отключены (B-15).

Если сообщение прошло — получается объект:

```python
ChatMessage(user="vasya", text="Привет, Ая! Как дела?")
```

Если нет — `None`, сообщение отбрасывается (в DEBUG-лог пишется исходная строка).

**Файл:** `src/act/filter/filter_twitch_chat.py`

#### Шаг 4. Очередь Brain

`Brain.enqueue()` кладёт в `asyncio.Queue` (максимум 10 сообщений) словарь:

```python
{
    "user": "vasya",
    "text": "Привет, Ая! Как дела?",
    "meta": {"source": "twitch"},
    "ts": 1764250000.0,
}
```

Если очередь переполнена, **все старые сообщения выбрасываются, а новое всё равно добавляется** (`print` в консоль, не в лог). Если `controller.is_stopped` включён — `enqueue()` молча игнорирует сообщение.

**Файл:** `src/act/services/brain.py`

#### Шаг 5. Сборка промпта

Рабочий цикл Brain берёт одно сообщение и собирает запрос к LLM:

```python
[
    {"role": "system", "content": "Ты — Ая, стримерша-вайфу..."},
    # до 10 последних сообщений диалога:
    {"role": "user", "content": "vasya: ..."},
    {"role": "assistant", "content": "..."},
    # текущее сообщение:
    {"role": "user", "content": "vasya: Привет, Ая! Как дела?"},
]
```

Контекст — `deque(maxlen=10)`: хранятся последние 10 **отдельных** сообщений (примерно 5 пар «пользователь + ассистент»). Имя пользователя санитизируется (убираются переводы строк, обрезается до 32 символов), текст сообщения вставляется как есть. После полного ответа в контекст добавляется пара сообщений.

**Файлы:** `src/act/services/brain.py`, `src/act/core/context.py`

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

Ответ приходит потоком NDJSON — по одной JSON-строке на очередной кусок ответа:

```json
{"message":{"role":"assistant","content":"При"},"done":false}
{"message":{"role":"assistant","content":"вет"},"done":false}
{"message":{"role":"assistant","content":","},"done":false}
...
{"done":true}
```

Клиент вытаскивает `message.content` и отдаёт его дальше как токены. При старте `load_stream_model()` делает прогревочный запрос «Привет!», чтобы модель загрузилась в память Colab.

**Файл:** `src/act/core/llm.py`

#### Шаг 7. Токены → предложения и `ACTION`

Brain копит токены в буфер и смотрит на конец строки. Как только буфер заканчивается на `.`, `!` или `?` (и в нём есть что-то кроме пунктуации) — отправляет накопленное в TTS и очищает буфер.

```text
"При" + "вет" + "," + " Ая" + "!"  →  "Привет, Ая!"  →  TTS
```

В конце потока остаток буфера тоже отправляется, даже если точки не было. Ограничение: это простой сплиттер — он не понимает сокращения (`т.е.`), не реагирует на `…`, а если модель вернула весь ответ без знаков препинания — на озвучку уйдёт одна длинная фраза.

**Ветка действий.** Если ответ начинается с тега `[ACTION: <инструмент> <аргумент>]`, Brain пытается распарсить его до первого текста, проверить через `core/tools/registry.py` и запустить `Executor.execute()` в отдельной задаче параллельно с TTS:

- в реестре сейчас `set_avatar` (аргументы `happy/sad/angry/neutral`, путь `fast`) и `play_sound` (аргументы `laugh/wow/sigh/applause`, путь `governed`);
- `Executor` для `set_avatar` (а также `set_expression`, `set_state`) вызывает `AvatarClient.set_state()` — тот шлёт в WebSocket JSON:

```python
{"event": "payload", "type": "stateEvents", "id": "mini",
 "payload": {"event": "set", "state": arg}}
```

- `play_sound` в `Executor` не реализован;
- в `config/system.yaml` в списке триггеров остались упоминания сцен («включи сцену», «переключись на игру»), хотя инструмента сцены уже нет;
- **текущий баг B-01:** `_ACTION_RE` содержит одну группу захвата, а `_try_extract_action()` обращается к `m.group(2)` — на любом теге выбрасывается `IndexError`. Поэтому сейчас actions не работают вообще, а исключение печатается в stdout, а не в лог-файл. Подробности и инструкция по исправлению — в `TODO.md` B-01–B-03.

Полный ответ (включая тег `ACTION`) сохраняется в `ChatContext`, чтобы модель видела свои прошлые вызовы.

**Файл:** `src/act/services/brain.py`, `src/act/core/tools/registry.py`, `src/act/core/tools/executor.py`, `src/act/adapters/avatar_ws.py`

#### Шаг 8. Очередь TTS и синтез

`TTSPlayer.speak()` кладёт фразу в `asyncio.Queue` (максимум 10). Отдельная задача берёт фразы по одной и вызывает движок. Между фразами — пауза 0.3 с, если в очереди ещё есть текст.

Silero перед синтезом чистит текст (`_prepare_ru_text`):

- цифры превращает в слова: `20` → `двадцать`;
- убирает всё, кроме кириллицы и знаков препинания: латиница, эмодзи, кавычки, `%`, `…` и прочее вырезаются;
- схлопывает повторяющиеся знаки и пробелы.

Поэтому английские слова не озвучиваются, а фраза, состоящая только из латиницы, будет пропущена. Модель загружается из `tts_models/silero_onnx` — путь в `config/tts.yaml` относительный и сейчас резолвится от текущего каталога запуска, а не от корня проекта (B-08).

Результат синтеза — один массив:

```python
(np.ndarray, 48000)  # float32, mono, 48 кГц
```

**Файлы:** `src/act/services/tts_player.py`, `src/act/core/tts/silero_engine.py`

#### Шаг 9. Аудиовыход

`AudioOutput.play()`:

1. берёт чанки `(audio, sample_rate)`;
2. если частота не совпадает с частотой кабеля — ресемплит через `scipy.signal.resample_poly`;
3. mono дублирует в stereo;
4. пишет чанки в отдельный поток `_AudioWriter`;
5. поток отдаёт их в `sounddevice.OutputStream` на устройство **`HI-FI CABLE INPUT`** (WASAPI).

При `mute`/`set_volume(0)` `_AudioWriter` дополнительно обнуляет сэмплы (программный mute) и пытается выставить громкость устройства через `pycaw` (`IAudioEndpointVolume`). `abort()` синхронно сбрасывает буфер PortAudio/WASAPI. На каждую фразу создаётся новый `OutputStream`/поток.

**Файл:** `src/act/core/audio/output.py`

#### Шаг 10. Виртуальный микрофон

Дальше звук живёт уже вне программы:

```text
act → VB-Cable Input → Windows → приложение читает VB-Cable Output → «микрофон» персонажа
```

В OBS / VRChat / Discord нужно выбрать **выход кабеля** (CABLE Output / Hi-Fi Cable Output) как устройство ввода. Сама `act` не знает, кто именно слушает кабель.

#### Шаг 11. Память и пауза

После того как все фразы озвучены, Brain:

1. добавляет в контекст сообщение пользователя и полный ответ ассистента;
2. ждёт, пока очередь TTS опустеет (`queue.join()`);
3. спит 2 секунды;
4. только потом берёт следующее сообщение из очереди.

Отсюда следствия:

- ответы **строго по одному**, параллельных ответов нет;
- при активном чате программа не успевает, очередь Brain переполняется и старые сообщения теряются;
- `skip` через пульт отменяет текущую задачу Brain (вместе с LLM-стримом) и очищает очередь TTS — это отличается от ТЗ (B-09).

#### Шаг 12. Удалённый пульт (Redis)

В `StreamLoop.start()` создаётся `StreamController` и фоновая задача `listen_control_commands()` из `adapters/redis_control.py`. Она подписывается на Redis-канал `act:control` (по умолчанию `redis://localhost:6379`) и обрабатывает команды:

| Команда | Что делает |
|---|---|
| `skip` | отменяет `controller.current_task` (задачу обработки текущего сообщения) и вызывает `tts_player.skip()` — очищает очередь TTS и обрывает звук через `output.abort()` |
| `mute` | переключает `is_muted`; вызывает `output.set_volume(0.0)` / `output.set_volume(1.0)` |
| `stop` | переключает `is_stopped`; при остановке вызывает `skip()`. Пока `is_stopped=True`, `Brain.enqueue()` игнорирует новые сообщения, а уже лежащие в очереди отбрасываются воркером |

Пульт запускается отдельно: `uv run remote` (`src/act/remote.py`) — читает клавиши `S`/`M`/`Q` и публикует команды в Redis. Сейчас при недоступном Redis фоновая задача падает без переподключения, а `remote.py` ломает русскую раскладку (B-04).

#### Шаг 13. Логи

В консоль (stderr) печатаются сообщения уровня INFO и выше, в файл пишется всё (DEBUG). Токены LLM и часть служебных сообщений печатаются через `print` и в файл не попадают (B-07).

```text
2026-12-15 20:26:06 | INFO | act.core.setup_loguru - Логирование настроено...
2026-12-15 20:26:07 | INFO | act.core.tts.factory - TTS: выбран движок 'silero'
2026-12-15 20:26:08 | INFO | act.core.tts.silero_engine - SileroEngine: загружен (silero_onnx, sr=48000)
2026-12-15 20:26:08 | INFO | act.services.tts_player - TTSPlayer: запущен (engine=silero)
2026-12-15 20:26:34 | SUCCESS | act.core.llm - LLMClient.load_straem_model: модель gemma3:12b загружена
2026-12-15 20:26:34 | INFO | act.services.brain - Brain.start: Успешно
2026-12-15 20:26:34 | INFO | act.pipeline.stream_loop - TwitchChat подключён, слушаю
```

**Куда:** `logs/ГГГГ-ММ-ДД/run_ЧЧ-ММ-СС.log`.

---

## 4. Кто за что отвечает

| Этап | Файл | Вход | Выход | Что важно знать |
|---|---|---|---|---|
| Точка входа | `main.py` | — | запуск/остановка `StreamLoop` | `load_dotenv()` и `asyncio.run` |
| Оркестратор | `pipeline/stream_loop.py` | конфиг, сервисы | собранный пайплайн и главный цикл | **актуальная** точка сборки, не легаси |
| Чтение Twitch | `adapters/chat/twitch.py` | IRC-сокет | строки `[user]: text` в `queue.Queue` | отдельный поток; канал `#onikeloyan`; без reconnect |
| Фильтрация | `filter/filter_twitch_chat.py` | сырая строка | `ChatMessage` или `None` | банит ботов, команды, ссылки, шум; `words.txt` не подключён |
| Очередь и оркестрация | `services/brain.py` | `ChatMessage` | промпт, фразы в TTS, action-команды | max 10; при переполнении старые удаляются; actions сломаны B-01 |
| Контекст | `core/context.py` | сообщения | список для промпта | последние 10 сообщений, только в памяти |
| LLM-клиент | `core/llm.py` | список сообщений | поток токенов | HTTP + NDJSON, `keep_alive=30m`; без ретраев |
| Реестр инструментов | `core/tools/registry.py` | `tool`, `arg` | `(ok, reason)` | `set_avatar`, `play_sound`; списки допустимых значений |
| Исполнитель действий | `core/tools/executor.py` | `tool`, `arg` | вызов адаптера | `set_avatar` → Avatar WS; `play_sound` не реализован |
| Аватар | `adapters/avatar_ws.py` | состояние | WebSocket-сообщение `stateEvents` | подключение необязательно; URL зашит; без reconnect |
| Управление | `core/controller.py` | команды пульта | mute/skip/stop | описано в шаге 12; семантика отличается от ТЗ |
| Redis-адаптер | `adapters/redis_control.py` | pub/sub `act:control` | вызовы `StreamController` | падает при недоступном Redis, без reconnect |
| Пульт | `remote.py` | клавиши консоли | публикация в Redis | `msvcrt`, русская раскладка сломана |
| Очередь озвучки | `services/tts_player.py` | фразы | вызовы движка и аудиовыхода | max 10; одна фраза за раз; пауза 0.3 с |
| TTS | `core/tts/silero_engine.py` | русский текст | `(float32 audio, 48000)` | локальный ONNX, голос `xenia`; путь от cwd |
| Аудиовыход | `core/audio/output.py` | аудио-чанки | PCM в VB-Cable | ресемплинг, stereo, отдельный поток, pycaw-громкость |
| Конфиг TTS | `core/tts/config.py` | `config/tts.yaml` | объект `TTSConfig` | выбирает движок и параметры; fallback не подключён |
| Логирование | `core/setup_loguru.py` | `logs/` | консоль + файл запуска | часть сообщений идёт мимо логов через `print` |
| Проверка LLM | `check_llm.py` | `.env`/env | один ответ LLM в консоль | не вызывает `load_dotenv()` (B-05) |

### 4.1. Контракты данных

| Данные | Кто создаёт | Кто потребляет | Форма |
|---|---|---|---|
| IRC-строка | Twitch | `TwitchChat` | `str` |
| `[user]: text` | `TwitchChat` | `StreamLoop.run` | `str` |
| `ChatMessage` | фильтр | `StreamLoop` / Brain | dataclass с полями `user`, `text` |
| payload | `StreamLoop.run` | Brain | `dict` с `user`, `text`, `meta`, `ts` |
| prompt | Brain | `LLMClient` | `list[dict]` с ролями `system`/`user`/`assistant` |
| token | `LLMClient` | Brain | `str` |
| action tag | LLM | Brain → registry → Executor | `[ACTION: <tool> <arg>]` в начале ответа |
| avatar message | `AvatarClient` | внешний аватар | `"nodes:" + json({"event":"payload","type":"stateEvents","id":"mini","payload":{"event":"set","state":...}})` |
| Redis command | `remote.py` | `redis_control.py` → `StreamController` | `"skip"` / `"mute"` / `"stop"` |
| phrase | Brain | `TTSPlayer` | `str` |
| audio chunk | TTS-движок | `AudioOutput` | `(np.ndarray, int)` |
| PCM | `AudioOutput` | VB-Cable | `np.ndarray float32` |

---

## 5. Очереди и время

```text
Twitch (поток)
  └─ queue.Queue                 без лимита
        └─ StreamLoop.run: фильтр
              └─ Brain.queue     max 10   ← переполнение: старые выбрасываются
                    └─ LLM       1 запрос за раз
                          ├─ предложения → TTS.queue   max 10
                          │                     └─ Silero     1 фраза за раз
                          │                           └─ AudioWriter.queue
                          │                                 └─ VB-Cable
                          └─ ACTION → отдельная задача → Executor → Avatar WS

Redis (pub/sub) → StreamController → TTSPlayer / Brain
```

Что это значит на практике:

- **Один ответ за раз.** Пока предыдущий ответ не озвучен полностью + 2 секунды паузы, следующее сообщение не обрабатывается.
- **Чат быстрее голоса.** Очередь Brain на 10 сообщений переполняется, старые сообщения удаляются. Это задумано как «отвечаем на самое свежее», но спамер может постоянно вытеснять чужие сообщения.
- **LLM быстрее TTS.** Когда очередь TTS заполнена, `speak()` блокируется и притормаживает чтение потока от LLM — это backpressure, защита от бесконечного накопления фраз.
- **Память диалога маленькая.** В промпт попадают только последние 10 сообщений (примерно 5 пар «вопрос-ответ»).
- **`skip` чистит очередь TTS целиком** (а не только текущую фразу) и отменяет текущую задачу Brain/LLM (B-09).
- **Остановка (`Ctrl+C`)** отменяет `control_task`, останавливает Brain (с выгрузкой модели), TTS, Twitch-поток и AvatarClient.

---

## 6. Внешние системы

### 6.1. Twitch

- Подключение: `irc.chat.twitch.tv:6697`, TLS.
- Авторизация: анонимная, ник `justinfan84732` — можно читать публичный чат без токена.
- Канал: `#onikeloyan` (зашит в `TwitchChat.CHAN`).
- Программа отвечает на `PING`, иначе Twitch отключит.
- **Автопереподключения нет.** Если поток упал, сообщения перестанут приходить до перезапуска (B-11).
- Ошибки соединения печатаются в stdout с traceback, а не в лог-файл.

### 6.2. Google Colab + Ollama + Cloudflare

Модель не работает на вашем ПК. Она запускается в Colab на GPU:

1. установить Ollama;
2. запустить `ollama serve` на `0.0.0.0:11434`;
3. скачать модель `gemma3:12b` (зашита в ноутбуке);
4. запустить FastAPI-прокси на `:11435` (он нужен для логов запросов);
5. поднять Cloudflare Tunnel на этот прокси;
6. получить публичный URL вида `https://xxxx.trycloudflare.com`;
7. записать его в `.env`:

```env
OLLAMA_BASE_URL=https://xxxx.trycloudflare.com
```

Схема:

```text
act (ПК) --HTTPS--> Cloudflare Tunnel --> FastAPI :11435 --> Ollama :11434 --> gemma3:12b
```

Что важно:

- URL **меняется при каждом новом запуске Colab**. Если бот замолчал после перезапуска Colab — почти всегда дело в устаревшем `.env`.
- Модель скачивается заново в каждой новой сессии Colab (если диск не сохранён).
- `keep_alive=30m` держит модель в памяти 30 минут после последнего запроса.
- При старте `act` делает прогрев модели коротким запросом «Привет!» (до 180 с таймаута).
- Прокси не имеет аутентификации; не публикуйте туннель надолго без ограничений (B-19, B-24).
- Модель в ноутбуке (`ollama pull gemma3:12b`) и в коде (`Brain(model="gemma3:12b")`) задана отдельно — при смене правьте оба места (B-21).

**Файл серверной части:** `google_colab.ipynb`

### 6.3. VB-Cable

`AudioOutput` ищет устройство воспроизведения, в имени которого есть **`HI-FI CABLE INPUT`**, с host API **Windows WASAPI** и минимум `target_ch` каналов вывода.

Это именно VB-Audio **Hi-Fi Cable**, а не обычный VB-Cable (у обычного устройство называется `CABLE Input`). Если устройство не найдено — `TTSPlayer.start()` падает с ошибкой `VB-Cable не найден`.

После записи в `HI-FI CABLE INPUT` приложение-потребитель выбирает **выход кабеля** (`CABLE Output` / `Hi-Fi Cable Output`) как микрофон.

Два нюанса:

- `device_index` из `config/tts.yaml` фактически игнорируется: `find_vbcable_devices()` каждый раз ищет кабель заново.
- `target_sr` из конфига тоже перезаписывается частотой устройства; ресемплинг идёт под неё.
- Громкость кабеля меняется через `AudioOutput.set_volume()` (pycaw): привязка к устройству сравнивает `FriendlyName` с именем sounddevice, что может не сработать; тогда работает только программный mute.

### 6.4. Аватар (WebSocket)

`AvatarClient` из `adapters/avatar_ws.py` подключается к `ws://127.0.0.1:55639?n=LatencyTest` (адрес зашит в коде) и пропускает приветственное сообщение (ждёт его до 2 с). При недоступном аватаре подключение не считается критичным: `ws=None`, программа работает дальше, но действия `set_avatar` молча ничего не делают.

Формат отправки:

```text
nodes:{"event":"payload","type":"stateEvents","id":"mini","payload":{"event":"set","state":"<state>"}}
```

Состояния из реестра: `happy`, `sad`, `angry`, `neutral` (в нижнем регистре). В `test_avatar.py` используются `Talking` и `Neutral` (с заглавной) — перед реальным использованием нужно сверить протокол аватара (B-03). Автопереподключения нет; при обрыве `ws` остаётся «мёртвым».

### 6.5. Redis-пульт

Пульт нужен для управления эфиром с другого окна/машины через Redis pub/sub:

- адрес: `redis://localhost:6379` (зашит в `adapters/redis_control.py` и `remote.py`);
- канал: `act:control`;
- команды: `skip`, `mute`, `stop`;
- запуск пульта: `uv run remote`.

Требуется запущенный Redis-сервер. Сейчас при недоступном Redis подписка падает и не переподключается; в логе ошибка появляется только при завершении `act` (`WARNING ... Redis-пульт: Error ... connecting to localhost:6379` — B-04). `remote.py` читает клавиши через `msvcrt.getch()` и декодирует их как UTF-8, поэтому русская раскладка не работает (проверяйте `S/M/Q` в английской или чините B-04).

---

## 7. Где что лежит

```text
act/
├─ src/act/
│  ├─ main.py                     точка входа: создаёт StreamLoop, запускает/останавливает
│  ├─ remote.py                   консольный пульт: клавиши → Redis
│  ├─ check_llm.py                ручная проверка связи с LLM
│  ├─ pipeline/
│  │  └─ stream_loop.py           АКТУАЛЬНЫЙ оркестратор: сборка сервисов и главный цикл
│  ├─ adapters/
│  │  ├─ chat/twitch.py           Twitch IRC-клиент (поток)
│  │  ├─ avatar_ws.py             WebSocket-клиент аватара
│  │  └─ redis_control.py         подписка на Redis-команды
│  ├─ filter/
│  │  ├─ filter_twitch_chat.py    фильтр мусора
│  │  └─ words.txt                словарь банвордов (сейчас не подключён)
│  ├─ services/
│  │  ├─ brain.py                 очередь, промпт, LLM → предложения/ACTION → TTS
│  │  ├─ tts_player.py            очередь фраз и воспроизведение
│  │  └─ README.md                ТЗ на управление пайплайном (не полностью реализовано)
│  └─ core/
│     ├─ llm.py                   HTTP-клиент Ollama (стриминг)
│     ├─ context.py               память на 10 сообщений
│     ├─ controller.py            StreamController: mute / skip / stop
│     ├─ setup_loguru.py          настройка логов
│     ├─ events.py                закомментированный мёртвый файл
│     ├─ audio/output.py          ресемплинг, stereo, VB-Cable, громкость, abort
│     ├─ tools/
│     │  ├─ registry.py           реестр инструментов и валидация аргументов
│     │  └─ executor.py           исполнитель действий → AvatarClient
│     └─ tts/
│        ├─ base.py               интерфейс TTS-движка
│        ├─ registry.py           выбор движка по имени
│        ├─ config.py             чтение config/tts.yaml
│        ├─ silero_engine.py      локальный Silero (используется сейчас)
│        ├─ kokoro_engine.py      Kokoro (пути в конфиге не совпадают с файлами)
│        └─ fallback_engine.py    цепочка движков (не подключена)
├─ config/
│  ├─ system.yaml                 характер персонажа и правила действий
│  └─ tts.yaml                    движок, голос, аудиопараметры
├─ docs/
│  ├─ HOW_IT_WORKS.md             этот документ
│  └─ pipeline.svg                визуальная схема
├─ TODO.md                        список всех багов и недочётов
├─ tts_models/                    ONNX-модели (в git не входят)
├─ packages/silero-tts-onnx/      вендорная библиотека Silero TTS
├─ google_colab.ipynb             серверная часть: Ollama + прокси + туннель
├─ measure_silero_latency.py      ручной бенчмарк Silero (путь модели по умолчанию устарел)
├─ test_avatar.py                 ручной замер задержки аватара
├─ logs/                          логи по датам (в git не входят)
├─ .env                           OLLAMA_BASE_URL (в git не входит)
└─ pyproject.toml                 зависимости и команды `act`, `remote`, `test_avatar`
```

`packages/silero-tts-onnx/` — отдельная большая библиотека, которая умеет синтезировать русскую речь. Приложение использует из неё класс `SileroTTS`. Внутренности библиотеки для понимания пайплайна не нужны.

---

## 8. Как запустить

### 8.1. Что нужно заранее

- Windows 10/11;
- Python 3.14 (указан в `.python-version`);
- пакетный менеджер [uv](https://docs.astral.sh/uv/);
- установленный **VB-Audio Hi-Fi Cable**;
- интернет;
- аккаунт Google для Colab (желательно GPU T4);
- по желанию: Redis-сервер на `localhost:6379` (для пульта) и клиент аватара на `ws://127.0.0.1:55639`.

### 8.2. Установка

```powershell
uv sync
```

`uv` создаст `.venv`, поставит зависимости и локальный пакет `silero-onnx-tts` из `packages/`.

> Запускайте `act` из корня проекта: путь к Silero-модели в конфиге относительный и сейчас считается от текущего каталога (B-08).

### 8.3. Запуск LLM в Colab

1. Откройте `google_colab.ipynb` в Google Colab.
2. Выберите GPU (T4).
3. Выполните ячейки по порядку:
   - проверка GPU и установка Ollama;
   - запуск `ollama serve`;
   - `ollama pull gemma3:12b`;
   - запуск FastAPI-прокси;
   - запуск Cloudflare Tunnel.
4. Скопируйте напечатанный URL `https://....trycloudflare.com`.
5. Вставьте его в `.env` в корне проекта:

```env
OLLAMA_BASE_URL=https://....trycloudflare.com
```

Проверить, что туннель жив, можно в браузере: `URL/api/tags` должен вернуть JSON со списком моделей.

### 8.4. Запуск самого act

```powershell
uv run act
```

Или:

```powershell
uv run python -m act.main
```

Ожидаемый порядок в логе (пример из реального запуска):

```text
TTS: выбран движок 'silero'
SileroEngine: загружен (silero_onnx, sr=48000)
TTSPlayer: запущен (engine=silero)
LLMClient.load_straem_model: модель gemma3:12b загружена
Brain.start: Успешно
TwitchChat подключён, слушаю
```

(В текущем коде в логе VB-Cable печатается с ошибкой форматирования `ID %d (%d Hz)` — B-07.)

Остановка — `Ctrl+C`: `main()` в `finally` вызывает `StreamLoop.stop()`, который останавливает Brain (с выгрузкой модели), TTS, Twitch-поток, аватар и отменяет Redis-задачу.

### 8.5. Запуск пульта

В отдельном терминале с запущенным Redis:

```powershell
uv run remote
```

Клавиши: `S` — skip, `M` — mute, `Q` — stop/resume. Русская раскладка сейчас не работает (B-04).

### 8.6. Проверка только LLM

Если кажется, что проблема в модели или туннеле:

```powershell
uv run python -m act.check_llm
```

Скрипт отправит один запрос и напечатает ответ. **Сейчас он не вызывает `load_dotenv()`**, поэтому при запуске без экспортированного `OLLAMA_BASE_URL` возьмёт `http://localhost:11434` и не найдёт модель/туннель. До исправления B-05 задайте переменную вручную:

```powershell
$env:OLLAMA_BASE_URL = "https://....trycloudflare.com"
uv run python -m act.check_llm
```

---

## 9. Если что-то не работает

| Симптом | Вероятная причина | Что проверить |
|---|---|---|
| `TTSPlayer: VB-Cable не найден` | нет устройства `HI-FI CABLE INPUT` или это обычный VB-Cable | установить VB-Audio Hi-Fi Cable; посмотреть имена устройств в Windows |
| `Не удалось загрузить модель LLM` | Colab спит, туннель закрыт, URL устарел, модель не скачана | открыть `OLLAMA_BASE_URL/api/tags`, обновить `.env`, перезапустить `act` |
| `check_llm` стучится в `localhost` | не загружен `.env` (B-05) | задать `$env:OLLAMA_BASE_URL` вручную или починить `check_llm.py` |
| Текст в логе есть, звука нет | TTS не смог синтезировать; VB-Cable не тот; громкость 0; ошибка PortAudio потеряна (B-06) | лог `TTS ... Ошибка`; выход кабеля (`CABLE Output` / `Hi-Fi Cable Output`) в OBS/Discord; громкость; stderr на traceback PortAudio |
| Ошибка в консоли есть, в лог-файле нет | используется `print`/stdout вместо Loguru (B-07) | проверять stdout терминала; исправить логирование |
| `[ACTION: ...]` в ответе — действие не срабатывает, в консоли `IndexError: no such group` | баг парсера B-01 | исправить `_ACTION_RE`/`_try_extract_action` в `brain.py` |
| `play_sound` не звучит | инструмент не реализован в `Executor` (B-02) | реализовать или убрать из промпта/реестра |
| Аватар не реагирует | окно аватара закрыто; неверные имена состояний/регистр; WebSocket оборвался (B-03) | запустить клиент аватара на `127.0.0.1:55639`; проверить лог `AvatarClient`; сверить состояния |
| `WARNING ... Redis-пульт: Error ... connecting to localhost:6379` при выходе | Redis не запущен; фоновая задача упала при старте (B-04) | запустить Redis или починить адаптер; во время работы пульт недоступен |
| Пульт не реагирует на русской раскладке | `msvcrt.getch().decode("utf-8")` ломает кириллицу (B-04) | переключиться на английскую раскладку или починить `remote.py` |
| Не найден каталог модели Silero / Kokoro | запуск не из корня проекта; неверные пути Kokoro в `config/tts.yaml` (B-08) | запускать из корня; поправить пути/резолвинг от `PROJECT_ROOT` |
| Сообщения в Twitch есть, в логе нет | фильтр отбросил или IRC-поток умер (последнее — навсегда, reconnect нет) | DEBUG-строки «Пропущено…»; консольное «Успешно подключились»; перезапустить при обрыве |
| Ответы с большой задержкой, сообщения теряются | очередь Brain переполнена (max 10), речь медленнее чата | это задумано; уменьшить поток или ускорить TTS; ждать окно 2 с |
| `ConnectTimeout` при выходе | Colab уже закрыт, `stop_stream_client` не может выгрузить модель | безвредно; закрывайте Colab после остановки `act` |
| Кракозябры в PowerShell | лог записан в UTF-8, PowerShell читает как ANSI | `Get-Content -Encoding utf8 ...` или открыть в VS Code |
| Английские слова не озвучиваются | Silero русская, латиница вырезается | говорить по-русски или переключить движок |
| Голос быстрый/низкий | ресемплинг под частоту кабеля | проверить формат устройства в Windows |
| После перезапуска Colab бот молчит | в `.env` старый URL | обновить `OLLAMA_BASE_URL` и перезапустить |

### 9.1. Как код реагирует на ошибки

| Где | Что происходит |
|---|---|
| Twitch-поток | исключение → поток завершается; автопереподключения нет; traceback в stdout |
| Фильтр | сообщение просто не попадает дальше |
| LLM | исключение ловится в `Brain._process_queue`, печатается в stdout (`type: message`), контекст не обновляется, сообщение теряется, очередь идёт дальше |
| Brain / ACTION | `IndexError`/ошибки обработки печатаются в stdout; задачи действий не отслеживаются (B-01, B-10) |
| TTS | ошибка синтеза логируется, очередь продолжает работу |
| Аудиовыход | ошибки PortAudio в не-abort случае могут потеряться (B-06) |
| VB-Cable | на старте `TTSPlayer` падает, программа завершается |
| Redis-пульт | ошибка подключения всплывает только при остановке как `WARNING`; во время работы пульт недоступен (B-04) |
| AvatarClient | при старте ошибка логируется, программа продолжает работу; при отправке ошибка логируется, соединение не восстанавливается |
| Shutdown | ошибка выгрузки LLM логируется, остальные сервисы всё равно останавливаются |

---

## 10. Что реально работает, а что нет

Это важно, потому что `services/README.md` (ТЗ) и старые заметки описывают в том числе **будущее** поведение.

### 10.1. Работает сейчас

- чтение публичного Twitch-чата (`#onikeloyan`);
- фильтрация мусора (кроме банвордов — они не подключены);
- очередь сообщений Brain;
- системный промпт + память на 10 сообщений;
- стриминговый ответ Ollama;
- нарезка ответа на предложения;
- локальный Silero TTS;
- вывод звука в VB-Cable, программный mute и `abort`;
- логирование в файл (частично — см. B-07);
- корректная остановка по `Ctrl+C`;
- удалённое управление `skip`/`mute`/`stop` через Redis — если Redis поднят и адаптер не упал при старте;
- подключение к Avatar WebSocket и отправка `stateEvents` — если клиент аватара запущен; но ветка `ACTION` сейчас сломана (B-01).

### 10.2. Есть в коде, но не подключено / не работает

| Что | Где | Почему не работает |
|---|---|---|
| Парсер `[ACTION: ...]` | `services/brain.py` | `IndexError` из-за одной группы в regex (B-01) |
| `play_sound` | `core/tools/executor.py` | реестр/промпт есть, реализации звука нет (B-02) |
| `change_scene` | промпт/реестр/executor | удалён из реестра/промпта, но упоминания в промпте остались (B-02) |
| `set_expression` / `set_state` в Executor | `core/tools/executor.py` | ветки есть, но `registry` их не разрешает |
| `FallbackEngine` | `core/tts/fallback_engine.py`, `core/tts/factory.py` | `tts.fallback` не читается фабрикой; `load()` не перебирает движки |
| Kokoro TTS | `core/tts/kokoro_engine.py`, `config/tts.yaml` | пути в конфиге не совпадают с реальными файлами (`tts_models/kokoro_onnx/...`), загрузка блокирует event loop |
| Edge TTS | `config/tts.yaml`, `pyproject.toml` | движка нет, регистрация закомментирована |
| Piper-модель | `tts_models/ru_RU-irina-medium.onnx` | файл есть, кода движка нет |
| `words.txt` (банворды) | `filter/words.txt` | файл не читается, в `StreamLoop` передаётся `banned_words=[]` |
| `check_llm.py` | `src/act/check_llm.py` | не загружает `.env`, не закрывает клиент в `finally` (B-05) |
| `measure_silero_latency.py` | корень | путь модели по умолчанию устарел, `--sample-rate` не используется, дублирует предобработку |
| `AudioOutput.set_volume()` / `abort()` | `core/audio/output.py` | теперь вызываются из `StreamController`/`TTSPlayer`, но с оговорками по громкости и потоку (B-09, B-12) |
| Redis-пульт | `adapters/redis_control.py`, `remote.py` | работает только если Redis доступен на старте; нет reconnect, русская раскладка сломана (B-04) |
| AvatarClient | `adapters/avatar_ws.py` | подключается, но молча игнорирует отсутствие связи; нет reconnect; имена состояний не сверены (B-03) |

### 10.3. Только в планах (из `services/README.md` и других заметок)

- `pause` / `resume` с состояниями `IDLE/ACTIVE/PAUSED/STOPPING/STOPPED` и единым `asyncio.Lock`;
- `PipelineController`, `LLMWorker` с `cancel()` и закрытием HTTP-соединения, флаг `accepting_new`;
- горячие клавиши и ввод команд из консоли основного процесса (не через Redis);
- ограничение длины фразы 300 символов и принудительный сброс через 5 секунд без токенов;
- липсинк и мимика рта, PNG-анимация при звуке;
- `RemoteTTSEngine` по WebSocket;
- endpoint `/cancel` на Colab-прокси (если понадобится);
- история диалога между запусками, мультиканальность.

### 10.4. Легаси и мёртвый код

- `src/act/pipeline/stream_loop.py` — **больше не легаси**: это актуальный оркестратор, который вызывает `main.py`.
- `src/act/core/events.py` — полностью закомментирован.
- `src/act/actors/__init__.py` — пустой пакет.
- `src/act/__init__.py` — неиспользуемая `main()` с `Hello from act!`.
- `src/act/services/README.md` — это ТЗ/план (с нереализованными пунктами и служебной фразой в конце); актуальное описание — этот документ и `TODO.md`.
- `plan.txt`, `EVENT.md` — исторические заметки и планы, не описание текущего кода.

---

## 11. Словарь

| Термин | Что это простыми словами |
|---|---|
| **LLM** | Большая языковая модель, которая генерирует текст. Здесь — `gemma3:12b`. |
| **Ollama** | Программа, которая запускает LLM и отдаёт HTTP API. |
| **Токен** | Маленький кусочек текста, которым модель отвечает по частям. |
| **Стриминг** | Ответ приходит постепенно, а не целиком в конце. |
| **TTS** | Text-to-Speech, синтез речи из текста. |
| **Silero** | Русская TTS-модель, работающая локально через ONNX. |
| **ONNX** | Формат модели, оптимизированный для быстрого запуска. |
| **Colab** | Облачный ноутбук Google с бесплатным GPU. |
| **Cloudflare Tunnel** | Публичный HTTPS-адрес, который пробрасывает трафик на ваш Colab. |
| **NDJSON** | Поток, где каждая строка — отдельный JSON. |
| **VB-Cable** | Виртуальный аудиокабель: программа пишет в него звук, другая программа читает как микрофон. |
| **WASAPI** | Windows-аудио-API, через который идёт запись в кабель. |
| **Backpressure** | Очередь переполняется — производитель начинает ждать, а не копить бесконечно. |
| **Контекст** | Последние сообщения диалога, которые LLM видит перед ответом. |
| **Системный промпт** | Инструкция, которая задаёт характер и правила персонажа. |
| **ACTION** | Тег `[ACTION: tool arg]` в начале ответа LLM, который превращается в вызов инструмента (аватар/звук). |
| **Executor** | Исполнитель действий: получает `tool/arg` от Brain и вызывает адаптер (например, AvatarClient). |
| **Registry** | Реестр разрешённых инструментов и допустимых значений аргументов. |
| **Avatar WebSocket** | Локальный WebSocket-протокол внешнего клиента аватара; сюда уходят `stateEvents`. |
| **Redis-пульт** | Публикация команд `skip/mute/stop` в Redis-канал `act:control`; `act` их слушает. |
| **StreamLoop** | Класс-оркестратор в `pipeline/stream_loop.py`: собирает сервисы и крутит главный цикл. |

---

## 12. Как читать код без ИИ

Начните с `src/act/main.py` → `src/act/pipeline/stream_loop.py` — это места, где всё собирается вместе:

```text
main.py
├─ load_dotenv()
├─ setup_loguru(logs/)
└─ StreamLoop(project_root)
   ├─ start():
   │  ├─ TTSConfig.load("config/tts.yaml")
   │  ├─ AudioOutput(...)
   │  ├─ build_engine(cfg)                 → SileroEngine
   │  ├─ TTSPlayer(engine, output).start() → find_vbcable + load + очередь
   │  ├─ StreamController(tts)
   │  ├─ asyncio.create_task(listen_control_commands(controller))  → Redis
   │  ├─ AvatarClient().start()            → WebSocket аватара
   │  ├─ Executor(avatar)
   │  ├─ Brain(tts, controller, executor).start()  → LLM + очередь
   │  ├─ TwitchChat().start()              → поток IRC
   │  └─ FilterTwitchChat(banned_words=[])
   └─ run():
      while True:
        raw = message_queue.get(...)        → [user]: text
        chat_filter.filter_one(raw)         → ChatMessage | None
        brain.enqueue(user, text, meta)     → asyncio.Queue
```

Дальше углубляйтесь по одной ветке:

```text
Brain._process_queue()
└─ _handle_item()
   ├─ _build_prompt()          system + context + text
   ├─ _stream_llm()            LLMClient.stream_ask_generator()
   └─ _flush_tts_buffer()      токены → предложения → tts_player.speak()
        ├─ _try_extract_action()  → registry.validate() → Executor.execute()
        │                            └─ AvatarClient.set_state() → WebSocket
        └─ TTSPlayer._process_queue()
           ├─ engine.synthesize(text)       → Silero
           └─ AudioOutput.play(chunks)
                └─ _AudioWriter → sounddevice → VB-Cable
```

### 12.1. Куда идти, если хочется поменять…

| Хочу поменять | Файл |
|---|---|
| Канал Twitch | `adapters/chat/twitch.py` → `CHAN` |
| Характер персонажа и правила действий | `config/system.yaml` |
| Список инструментов действий | `core/tools/registry.py` + `core/tools/executor.py` + `config/system.yaml` |
| Модель LLM | `services/brain.py` → `model="gemma3:12b"` (и `ollama pull` в Colab) |
| Адрес LLM / Colab | `.env` → `OLLAMA_BASE_URL` |
| Адрес аватара / состояния | `adapters/avatar_ws.py`, `core/tools/registry.py` |
| Канал и URL Redis | `adapters/redis_control.py`, `remote.py` |
| Движок и голос TTS | `config/tts.yaml` |
| Правила фильтрации чата и банворды | `filter/filter_twitch_chat.py`, `filter/words.txt` |
| Длину памяти диалога | `core/context.py` → `max_messages` |
| Разбиение ответа на фразы | `services/brain.py` → `_flush_tts_buffer()` |
| Паузу между ответами | `services/brain.py` → `await asyncio.sleep(2.0)` |
| Аудиоустройство | `core/audio/output.py` → `find_vbcable_devices()` |
| Формат звука | `config/tts.yaml` → `audio.target_ch` (`target_sr` перезаписывается устройством) |
| Поведение `skip`/`stop` | `core/controller.py`, `services/tts_player.py` |

### 12.2. Три правила, которые сэкономят время

1. **Актуальная точка входа — `main.py` → `pipeline/stream_loop.py`.** Всё остальное — библиотеки и адаптеры; `services/README.md` — это ТЗ, а не описание текущего кода.
2. **Очереди — это границы между мирами.** `queue.Queue` отделяет поток Twitch от `asyncio`; `asyncio.Queue` отделяют Brain от TTS; Redis pub/sub — отдельный поток команд.
3. **Если меняете API между модулями — меняйте обе стороны и `TODO.md`.** Например, `Brain` вызывает `tts_player.speak()`, `TTSPlayer` вызывает `engine.synthesize()`, а `Brain` → `registry` → `Executor` → `AvatarClient` должны совпадать по именам инструментов и аргументов. Сигнатуры и известные баги — в `TODO.md`.
