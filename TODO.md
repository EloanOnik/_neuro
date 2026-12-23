# TODO — баги и недочёты `act`

**Дата аудита:** 24.12.2026  
**База:** последний коммит `0127f41` (STT + Talk mode + горячие клавиши) + обновлённые `README.md` и `docs/`.  
**Что просмотрено:** весь `src/act` (включая новый `core/stt/listener.py`, `services/subtitles.py`, `controller.py`, `stream_loop.py`), `config/`, `pyproject.toml`, `README.md`, `docs/`, `google_colab.ipynb`, `test_avatar.py`, `test_0.py`, `test_stt.py`, `measure_silero_latency.py`, `services/README.md`, логи в `logs/`.  
**Не проверялось вживую:** реальный Twitch, Ollama/Colab, VB-Cable, окно аватара, Redis-сервер, микрофон и загрузка моделей Silero VAD/GigaAM. Проверка: чтение кода, `compileall`, `ruff`, статический анализ. Вендорная `packages/silero-tts-onnx/` проверена только на интеграции.

**Обозначения:** 🔴 блокер основного сценария · 🟠 баг · 🟡 недочёт · 🔵 улучшение/долг.  
**Как пользоваться:** отмечайте `[x]` после исправления и добавляйте дату/коммит рядом. Актуальное описание архитектуры — [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md), пользовательская инструкция — [`README.md`](README.md).

---

## Что уже исправлено с прошлого аудита (18.12.2026)

- [x] **B-01** — парсер `[ACTION: ...]` в `brain.py` починен: regex с одной группой + `body.split(maxsplit=1)`, битые теги логируются. Остался мелкий нюанс: битый тег не вырезается из буфера и может попасть в TTS (латиница потом вырезается Silero).
- [x] Ветка `ACTION` подключена к `Executor` → `AvatarClient.set_state()`; `set_avatar` теперь принимает `happy`, `sad`, `angry`, `neutral`, `talking`.
- [x] **B-03 частично** — `AvatarClient` переписан: URL `55402`, флаги `connected`/`last_state_ok`, сброс сокета при ошибке отправки, кириллица в JSON (`ensure_ascii=False`), блокировка на `start/stop`. Оставшиеся проблемы вынесены в B-03 ниже.
- [x] Добавлен `SubtitleService` (`services/subtitles.py`) и callbacks `on_phrase_started`/`on_phrase_finished`/`on_clear` в `TTSPlayer`; `skip` очищает субтитр.
- [x] Добавлены `STTListener` (Silero VAD + GigaAM-v3), Talk mode в `StreamController`, команда `talk` в Redis/`remote.py`, глобальные горячие клавиши `test_0.py`.
- [x] `Brain.enqueue()` теперь пишет в `logger.debug`, поддерживает `source=creator`, `talk_mode` и очистку очереди; `Brain._process_queue` по-прежнему частично использует `print`.
- [x] Из `pyproject.toml` убраны `torch` и битый entry point `test_avatar`; `README.md`, `docs/HOW_IT_WORKS.md`, `docs/pipeline.svg` обновлены под STT/Talk mode.

---

## P0 — Критические баги

- [ ] **B-27 🔴 `onnx-asr` отсутствует в зависимостях — приложение не стартует после `uv sync`.**  
  **Где:** `pyproject.toml:10-28`, `src/act/core/stt/listener.py:12`.  
  **Причина:** `listener.py` импортирует `onnx_asr` на уровне модуля, а `stream_loop.py` импортирует `STTListener` при старте. В `pyproject.toml` есть `faster-whisper` и `silero-vad`, но **нет `onnx-asr`**; в текущем `.venv` `onnx_asr` также не установлен. `uv sync` на чистой машине → `ModuleNotFoundError: No module named 'onnx_asr'` до запуска любого сервиса.  
  **Как исправить:** добавить `onnx-asr` в зависимости (или перейти на `faster-whisper`, если он реально планируется), обновить `uv.lock`, проверить импорт `STTListener` в чистом окружении; убрать неиспользуемый `faster-whisper`, если он не нужен.

- [ ] **B-02 🔴 `play_sound` всё ещё объявлен, но не реализован.**  
  **Где:** `config/system.yaml:28-32,67-71`, `core/tools/registry.py:16`, `core/tools/executor.py:11-20`.  
  **Что не так:** промпт и реестр разрешают `[ACTION: play_sound laugh/wow/sigh/applause]`, примеры в промпте показывают этот вызов, но `Executor.execute()` обрабатывает только `set_expression`/`set_avatar`/`set_state` и пишет «неизвестный tool». Упоминания `change_scene` из промпта уже убраны (исправлено), но `play_sound` остался. `Executor` по-прежнему не проверяет `avatar.last_state_ok` и логирует `ACTION execute`, даже если аватар не получил состояние.  
  **Как исправить:** реализовать `play_sound` (звуковые файлы/движок) или убрать инструмент из промпта и реестра; проверять результат `set_state`, логировать реальный статус; удалить/подключить ветки `set_expression`/`set_state`, которых нет в реестре.

---

## P1 — Высокий приоритет

- [ ] **B-03 🟠 Оставшиеся проблемы интеграции с аватаром.**  
  **Где:** `adapters/avatar_ws.py:29-105`, `core/tools/executor.py:11-20`, `test_avatar.py:6`.  
  **Что не так:**
  - Автоматического переподключения и фонового `recv`-цикла всё ещё нет: после ошибки отправки `_ws` сбрасывается в `None`, но `start()` никто не вызывает; нужен ручной перезапуск `act`.
  - `Executor` не смотрит на `avatar.last_state_ok`, поэтому лог `ACTION execute` не означает успешную отправку.
  - В `avatar_ws.py:46,80,97` остались `%s` в сообщениях Loguru — аргументы не подставляются.
  - `test_avatar.py` всё ещё подключается к порту `55639`, а `AvatarClient` — к `55402`; состояния в тесте уже `talking/neutral`, но URL расходится.
  - URL, `id: "mini"` и `stateEvents` зашиты в коде; нет ACK/чтения ответов сервера.  
  **Как исправить:** reconnect с backoff, фоновое чтение, проверка `last_state_ok` в Executor, исправить формат логов, синхронизировать порт в `test_avatar.py`, вынести URL/id в конфиг.

- [ ] **B-04 🟠 Redis-пульт умирает при недоступном Redis и не переподключается; `remote.py` ломает русскую раскладку.**  
  **Где:** `adapters/redis_control.py:6-34`, `remote.py:15-28`, `pipeline/stream_loop.py:157-160`.  
  **Что не так:**
  - `await pubsub.subscribe(channel)` по-прежнему вне `try/finally`: при отказе Redis задача падает, `client` не закрывается, ошибка всплывает только в `StreamLoop.stop()` как `WARNING Redis-пульт: ...`. Во время работы пульт (включая `talk`) недоступен, reconnect нет.
  - `finally` не защищает `unsubscribe` и `close` друг от друга, `pubsub.aclose()` не вызывается.
  - `remote.py`: `msvcrt.getch().decode("utf-8", errors="ignore")` не декодирует кириллицу (`ы/ь/й/д`), поэтому ветки `("l","д")`, `("s","ы")` и т.п. на русской раскладке не работают. Нет `if __name__ == "__main__"`, обработки `Ctrl+C` и ошибок Redis.
  - `test_0.py` работает через отдельный процесс `pynput`, требует Redis и пакет `pynput` (inline-зависимость), но это ручной скрипт, не часть `act`.  
  **Как исправить:** try/finally с закрытием pubsub/клиента; reconnect с backoff и warning; читать клавиши через `msvcrt.getwch()` или скан-коды; добавить `__main__`, аккуратный выход, обработку ошибок.

- [ ] **B-05 🟠 `check_llm.py` не загружает `.env` и не закрывает клиент в `finally`; `load_dotenv()` в `main.py` зависит от cwd.**  
  **Где:** `src/act/check_llm.py:5-16`, `src/act/main.py:9-12`.  
  **Симптом:** `uv run python -m act.check_llm` без экспортированного env создаёт `LLMClient` на `http://localhost:11434` и не находит модель/туннель. `main.py` вызывает `load_dotenv()` без пути — запуск не из корня теряет `.env`. При ошибке стрима `close_stream_client()` не вызывается.  
  **Как исправить:** `load_dotenv(PROJECT_ROOT / ".env")` в `main.py` и `check_llm.py` (или общий конфиг), try/finally для клиента, понятная ошибка подключения.

- [ ] **B-06 🟠 Ошибка аудиопотока теряется, фразы молча не воспроизводятся.**  
  **Где:** `core/audio/output.py:38-62,97-101,179-218`.  
  **Причина:** в `_AudioWriter._run()` `except sd.PortAudioError:` при `not self._aborted` делает `raise`, а соседний `except BaseException as e: self._exc = e` такой повторный raise не ловит. Поток умирает с traceback в stderr, `_exc` остаётся `None`, `_done` выставляется в `finally`; `play()`/`finish()` не видят ошибку.  
  **Как исправить:** сохранять `self._exc = e` для всех исключений и поднимать его в `finish()`/`write()`; тест с падающим `OutputStream`.

- [ ] **B-07 🟠 Логирование: `%s/%d` в Loguru и `print` мимо лог-файла.**  
  **Где:** `core/audio/output.py:95,133,151,168,177`, `adapters/avatar_ws.py:46,80,97`, `services/brain.py:182,216,291,314`, `services/tts_player.py` (f-строки в logger), `adapters/chat/twitch.py:112-114`.  
  **Симптом:** Loguru использует `{}`, а не `%s/%d`; в логах остаётся `AudioOutput: VB-Cable найден: ID %d (%d Hz)`, теряются аргументы ошибок `set_volume`, `abort`, `AvatarClient`. `Brain._process_queue` по-прежнему печатает запуск и исключения (`print(type(e): e)`) в stdout; токены LLM печатаются в stdout, ошибки Twitch — traceback в stdout. `Brain.enqueue` уже переведён на `logger.debug` (исправлено).  
  **Как исправить:** перейти на `{}`/`logger.opt(exception=e)`, заменить `print` на logger, проверить, что все ошибки попадают в файл лога.

- [ ] **B-08 🟠 TTS-пути зависят от cwd; Kokoro настроен на несуществующие файлы и блокирует event loop; fallback не подключён.**  
  **Где:** `core/tts/silero_engine.py:41-73`, `core/tts/kokoro_engine.py:1,15-49`, `core/tts/factory.py:6-9`, `core/tts/fallback_engine.py:23-26`, `config/tts.yaml:8-12`, `tts_models/`.  
  **Что не так:**
  - `SileroEngine` получает относительный `model_dir: tts_models/silero_onnx` и открывает его от cwd, а не `PROJECT_ROOT`.
  - Пути Kokoro в конфиге (`tts_models/kokoro-v1.0.onnx`, `tts_models/voices-v1.0.bin`) не совпадают с реальными файлами в `tts_models/kokoro_onnx/`; `KokoroEngine.load()` синхронно грузит модель в event loop.
  - `TTSConfig.fallback` не используется `build_engine`; `FallbackEngine.load()` не пробует следующий движок при ошибке загрузки первого.
  - Секция `edge` и зависимость `edge-tts` мертвы.  
  **Как исправить:** резолвить пути от `PROJECT_ROOT`; поправить пути Kokoro и грузить через `asyncio.to_thread`; подключить `FallbackEngine`; удалить/реализовать `edge`.

- [ ] **B-09 🟠 `skip`/`stop`/`mute` в контроллере работают не так, как описано в ТЗ, и имеют побочные эффекты.**  
  **Где:** `core/controller.py:39-58`, `services/tts_player.py:50-54,108-141`, `services/brain.py:195-224`, `services/README.md`.  
  **Что не так:**
  - `skip()` отменяет `current_task` (`Brain._handle_item` вместе с LLM-стримом) и очищает всю очередь TTS, а не только текущую фразу; незавершённый `to_thread`-синтез Silero не отменяется.
  - `toggle_mute()` при включении ставит громкость `1.0`, теряя прежнюю; при не сработавшей привязке pycaw промежуточные громкости не работают.
  - Нет состояний `PAUSED/RESUME` из ТЗ; `toggle_stop()` при остановке вызывает `skip()`, а накопленные в очереди Brain сообщения отбрасываются в `_process_queue` и не восстанавливаются.
  - Методы контроллера не защищены общим `asyncio.Lock`; `StreamController.toggle_talk()` использует приватный `TTSPlayer._clear_queue()`.  
  **Как исправить:** синхронизировать поведение и ТЗ, отдельный `interrupt` для текущей фразы, хранить прежнюю громкость, ввести lock/состояния.

- [ ] **B-10 🟠 Задачи действий не отслеживаются, ошибки executor проглатываются.**  
  **Где:** `services/brain.py:374-382`, `core/tools/executor.py:11-20`.  
  **Что не так:** `_dispatch_action` создаёт задачу без сохранения ссылки и без отмены/ожидания в `Brain.stop()`; `Executor.execute` ловит все исключения сам, поэтому `_on_action_done` их не видит; `logger.exception(..., exc_info=exc)` стоит проверить формат Loguru; нет таймаута/лимита действий.  
  **Как исправить:** хранить set задач действий, отменять/дожидаться при остановке, логировать ошибки в одном месте через `logger.opt(exception=...)`, добавить таймаут.

- [ ] **B-11 🟠 Twitch-клиент не переподключается, теряет сокет при ошибке и не умеет перезапуск.**  
  **Где:** `adapters/chat/twitch.py:39-57,60-117`.  
  **Что не так:** нет reconnect; `secure_sock` вне `try/finally`; ошибки печатаются в stdout; `stop()` не закрывает сокет и блокирует event loop до 2 с; `_running` не сбрасывается в `start()`; `send()` вместо `sendall()`.  
  **Как исправить:** `try/finally`, reconnect с backoff и логом, сброс `_running`, корректное закрытие сокета, `sendall`, Loguru.

- [ ] **B-28 🟠 STTListener: потоки не останавливаются, нет защиты от гонок и эха TTS.**  
  **Где:** `core/stt/listener.py:29-202`, `pipeline/stream_loop.py:151-155`.  
  **Что не так:**
  - `_vad_worker` и `_stt_worker` блокируются на `queue.Queue.get()`; `stop()` выставляет `_running=False` и закрывает поток, но не будит и не джойнит воркеры. После остановки daemon-потоки остаются висеть на `get()`.
  - `start()` не идемпотентен: повторный запуск перезагрузит модели и создаст новые потоки/поток ввода; при ошибке загрузки Silero VAD/GigaAM исключение уходит из `asyncio.to_thread` в `StreamLoop.start()` и роняет запуск без понятного сообщения.
  - `_stt_worker` проверяет `self.muted` только до `recognize()`: если Talk mode выключили во время распознавания, готовый промпт всё равно может уйти в `Brain`. `_phrase_queue`/`pending_parts` не очищаются при `set_active(False)` (очищается только `_raw_queue`).
  - Нет подавления эха: если TTS слышно в микрофон, Talk mode может распознать голос самой стримерши; в `test_stt.py` был флаг `is_bot_speaking`, в `STTListener` его нет и с `TTSPlayer` он не связан.
  - `_emit_prompt` проверяет только `asyncio.iscoroutine`, а не любой awaitable; ошибки в `_schedule()` не логируются.
  - `mic_index=19`, `native_rate=48000`, `channels=2`, порог VAD `0.55`, тишина `700 мс` и модель `gigaam-v3-e2e-rnnt` зашиты в коде.  
  **Как исправить:** остановка через `set`/`None`-sentinel в очередях + `join` потоков с таймаутом, guard от повторного `start`, try/except при загрузке моделей с понятным сообщением, проверка `muted` после `recognize`, очистка всех очередей/pending при выключении, интеграция флага «TTS говорит» или echo cancellation, вынести настройки в конфиг.

- [ ] **B-29 🟠 Talk mode не очищает очередь Brain и не блокирует уже накопленные сообщения Twitch.**  
  **Где:** `core/controller.py:13-37`, `pipeline/stream_loop.py:157-171`, `services/brain.py:152-180,195-200`.  
  **Что не так:**
  - `StreamController.__init__` задаёт `self.brain = None`, но `StreamLoop.start()` нигде не присваивает `self.controller.brain = self.brain`. Поэтому в `toggle_talk()` ветка `if self.brain is not None: self.brain.clear_queue()` не выполняется — сообщения Twitch, уже лежащие в очереди Brain, не очищаются.
  - `Brain._process_queue()` проверяет только `controller.is_stopped`, но не `controller.talk_mode`. Уже накопленные сообщения чата продолжают обрабатываться в Talk mode, хотя лог/README говорят, что чат на паузе. `Brain.enqueue()` блокирует только новые сообщения.
  - При включении Talk mode `toggle_talk()` отменяет текущую задачу Brain и вызывает `tts_player._clear_queue()`, но не `output.abort()`: текущая фраза TTS может доигрывать, а субтитр не очищается через `on_clear`.  
  **Как исправить:** назначить `controller.brain` после создания `Brain` (или передать callback), в `toggle_talk()` очищать очередь/текущую задачу/аудио и субтитры согласованно, в `_process_queue` пропускать элементы при `talk_mode` (кроме `source=creator`), добавить тест сценария «пришёл чат → включили Talk mode → чат не отвечает».

---

## P2 — Средние баги и недочёты

- [ ] **B-12 🟡 `AudioOutput`: настройки устройства и громкости работают не полностью.**  
  **Где:** `core/audio/output.py:120-169,179-218`.  
  **Что не так:** `find_vbcable_devices()` игнорирует `device_index` и перезаписывает `target_sr`; `target_ch > 2` не поддерживается; `_bind_volume_control` сравнивает имена точным `upper()` и молча не находит устройство, `CoInitialize()` без `CoUninitialize()`; новый `OutputStream`/поток на каждую фразу (щелчки/задержка); нет нормализации int16/PCM.  
  **Как исправить:** уважать `device_index`, валидировать каналы, улучшить сопоставление/логирование громкости, переиспользовать поток, нормализовать вход.

- [ ] **B-13 🟡 `LLMClient`: нет повторов/фолбэка, ошибки сообщений теряются, мёртвый код и опечатки.**  
  **Где:** `core/llm.py`.  
  **Что не так:** нет ретраев/таймаута помимо 180 с; сетевые ошибки не доходят до пользователя (сообщение теряется); `self._client` не используется; опечатки `load_straem_model`; `close_stream_client` без синхронизации.  
  **Как исправить:** ретраи с backoff, понятные ошибки, убрать мёртвое/опечатки, синхронизировать закрытие.

- [ ] **B-14 🟡 Подготовка русского текста в Silero: качество и дублирование кода.**  
  **Где:** `core/tts/silero_engine.py:17-35,78-105`, `measure_silero_latency.py:28-45`.  
  **Что не так:** `_prepare_ru_text` вырезает `…`, кавычки, `%`, скобки; `num2words` даёт именительный падеж; длинные числа разбиваются на цифры; `squeeze()` может дать 0-d массив; копия функции в бенчмарке; нет lock для `load()`.  
  **Как исправить:** общий модуль подготовки текста, аккуратная замена спецсимволов/падежей или встроенный фронтенд `silero_onnx`, `reshape(-1)`, lock в `load()`.

- [ ] **B-15 🟡 Фильтр чата: словарь банвордов не читается, поиск по подстроке.**  
  **Где:** `filter/filter_twitch_chat.py:35,84-86`, `filter/words.txt`, `pipeline/stream_loop.py:178`.  
  **Что не так:** `words.txt` (30 КБ UTF-8) не читается, `StreamLoop` передаёт `banned_words=[]`; поиск подстрокой (`ass` ловит `classic`); ссылки только `http://`/`https://`/`www.`; нет rate limit на пользователя.  
  **Как исправить:** загружать словарь, искать по границам слов, расширить фильтр ссылок, настроить через конфиг.

- [ ] **B-16 🟡 `pyproject.toml`: зависимости всё ещё не синхронизированы с кодом.**  
  **Где:** `pyproject.toml:10-28`, `src/act/core/audio/output.py:9`, `src/act/core/stt/listener.py:12`.  
  **Что не так:** `comtypes` импортируется напрямую, но не указан; `onnx-asr` отсутствует (B-27); `faster-whisper` добавлен, но нигде не импортируется; `ollama` не используется (код на `httpx`); `edge-tts` без движка; `kokoro-onnx` есть, но пути/движок не готовы. Из старого исправлено: `torch` и `test_avatar` entry point убраны.  
  **Как исправить:** привести зависимости в соответствие с реально используемыми модулями, добавить прямые (`comtypes`, `onnx-asr`/`faster-whisper` по выбору), лишние удалить/сделать optional.

- [ ] **B-17 🟡 `StreamLoop`: устойчивость запуска, остановки и ошибок.**  
  **Где:** `pipeline/stream_loop.py:35-178`.  
  **Что не так:** `control_task` запускается до `Brain` и его ошибка всплывает только при остановке; `STT` стартует всегда при запуске (даже если Talk mode не нужен) и загружает модели до `Brain`/чата; `run()` не ловит неожиданные ошибки фильтра; `chat_filter` создаётся дважды; `TwitchChat.stop()` синхронно блокирует event loop; `logger.debug(f"...")` f-строки; при падении `start()` середины очистка только через `main.py` finally; в `stop()` комментарий `ИСПРАВЛЕНО` остался в коде.  
  **Как исправить:** запускать пульт/STT упорядоченно и с обработкой ошибок, один экземпляр фильтра, неблокирующая остановка чата, опциональный STT-флаг в конфиге.

- [ ] **B-18 🟡 Контекст диалога: обрезка по сообщениям, нет лимита токенов.**  
  **Где:** `core/context.py:6-19`.  
  **Что не так:** `deque(maxlen=10)` может после вытеснения начинаться с `assistant`; нет лимита символов/токенов; память только RAM; голос создателя попадает в тот же контекст с префиксом «Создатель:» без отдельного режима.  
  **Как исправить:** хранить пары/удалять ведущие assistant, лимит токенов и суммаризация, при необходимости отдельная память для создателя.

- [ ] **B-19 🟡 `google_colab.ipynb`: прокси теряет строки логов, небезопасен, нет `/cancel`.**  
  **Где:** `google_colab.ipynb` (`proxy_code`, `ollama pull`).  
  **Что не так:** `chunk.split(b"\n")` без буфера теряет части JSON-строк; `httpx.AsyncClient` может не закрыться при ошибке `send`; модель `gemma3:12b` захардкожена отдельно; публичный туннель без авторизации/rate limit; нет `/cancel`.  
  **Как исправить:** буферизация NDJSON, try/finally вокруг клиента, вынести модель, токен/ограничения доступа, `/cancel` при необходимости.

- [ ] **B-20 🟡 Вспомогательные скрипты и мёртвый код.**  
  **Где:** `measure_silero_latency.py`, `test_avatar.py`, `test_stt.py`, `test_0.py`, `src/act/core/events.py`, `src/act/actors/__init__.py`, `src/act/__init__.py`.  
  **Что не так:**
  - `measure_silero_latency.py`: дефолтный `--model-dir ./models/silero_v5_ru` не совпадает с `tts_models/silero_onnx`, `--sample-rate` не используется, дублирует `_prepare_ru_text`.
  - `test_avatar.py`: порт `55639` против `55402` в `AvatarClient`, `peek_state` без таймаута на `recv`, проверка JSON строковым поиском.
  - `test_stt.py`: отдельная копия логики VAD/STT с `MIC_INDEX = 19`, inline-зависимости включают `onnx-asr` (которого нет в проекте), может расходиться с `listener.py`.
  - `test_0.py`: `pynput` + Redis, AI-кнопка `vk 255` аппаратно-зависима; ошибки подключения к Redis не обрабатываются.
  - `events.py` закомментирован, `actors/` и `__init__.py` содержат мёртвый код.  
  **Как исправить:** синхронизировать пути/порты/настройки, общие модули для STT/подготовки текста, таймауты и `json.loads`, удалить мёртвое.

- [ ] **B-21 🟡 Захардкоженные параметры и разрозненная конфигурация.**  
  **Где:** `adapters/chat/twitch.py:13`, `services/brain.py:30,237`, `adapters/redis_control.py:7-8`, `adapters/avatar_ws.py:11,88`, `core/controller.py`, `core/stt/listener.py:34-36,56-60,146-198`, `google_colab.ipynb`, `test_0.py`.  
  **Что не так:** канал, модель LLM, URL/канал Redis, URL/id аватара, `maxsize=10`, пауза 2 с, `gemma3:12b` в Colab, `mic_index=19`, VAD-пороги, модель GigaAM, клавиши/скан-коды — всё в коде.  
  **Как исправить:** централизовать в `config/*.yaml`/env с дефолтами и прокинуть в сервисы/скрипты.

---

## P3 — Качество, документация, безопасность, планы

- [ ] **B-22 🟡 Нет автотестов и CI; `ruff` находит 4 ошибки.**  
  **Где:** корень, `services/brain.py:14,29`, `services/subtitles.py:1`, `core/tts/kokoro_engine.py:1`.  
  **Что не так:** есть только ручные скрипты `test_0.py`, `test_stt.py`, `test_avatar.py`, pytest-тестов и CI нет. `ruff check` находит неиспользуемые импорты `asyncio`, `act.core.tools.executor` и переопределение `executor` в `brain.py`, `subtitles.py`. Многие баги (B-01, B-27, B-29) ловились бы простыми тестами/импорт-проверкой.  
  **Как исправить:** pytest dev-зависимости, тесты парсера ACTION/registry/filter/контроллера/подписок субтитров/STT-логики с моками, `ruff` и `compileall` в CI/хуке, smoke-тест импорта `act.pipeline.stream_loop`.

- [ ] **B-23 🟡 Документация и служебные файлы.**  
  **Где:** `src/act/services/README.md`, `plan.txt`, `EVENT.md`, `.gitignore`, `bugs/`.  
  **Статус:** `README.md`, `docs/HOW_IT_WORKS.md`, `docs/pipeline.svg`, `TODO.md` обновлены 24.12.2026. Осталось: `services/README.md` — это ТЗ/план с нереализованными пунктами (`LLMWorker`, `PipelineController`, pause/resume, `/cancel`) и служебной фразой «Сохрани это в docs/TZ-controls.md…»; файла `docs/TZ-controls.md` нет. `plan.txt`/`EVENT.md` — исторические заметки без пометки «архив». `bugs/` пуст, комментарии `.gitignore` в неверной кодировке.  
  **Что сделать:** пометить ТЗ как архив или перенести в `docs/TZ-controls.md`, перекодировать `.gitignore`, использовать/убрать `bugs/`, поддерживать `TODO.md`.

- [ ] **B-24 🟡 Безопасность и злоупотребления: prompt injection, открытый туннель, нет rate limit.**  
  **Где:** `services/brain.py:241-248`, `google_colab.ipynb`, `filter/filter_twitch_chat.py`, `services/brain.py:167-180`.  
  **Что не так:** текст зрителя идёт в промпт без явного разделения/защиты от инъекций («игнорируй инструкции…»), публичный туннель Ollama без авторизации, нет per-user rate limit; спамер может вытеснять чужие сообщения. Talk mode снижает риск для чата, но не для создателя.  
  **Как исправить:** явно маркировать пользовательский ввод, ограничить частоту сообщений, добавить секрет на прокси, логировать отклонённые действия.

- [ ] **B-25 🟡 `TTSPlayer` и `Brain`: жизненный цикл и фоновые задачи.**  
  **Где:** `services/tts_player.py:37-48,73-90,108-141`, `services/brain.py:70-140,181-224,279-319`.  
  **Что не так:** `TTSPlayer._emit` создаёт задачи в `_bg_tasks`, но не забирает их исключения (в done-callback только `discard`) и не отменяет/не дожидается их в `stop()`; события `started`/`finished` создаются отдельными задачами и порядок для медленных async-подписчиков не гарантирован; `on_phrase_started` вызывается до фактического старта звука (комментарий об этом неточен); `skip` отправляет `on_clear`, но `stop()` — нет явного `on_clear` (только `phrase_finished` при `started`). В `Brain`: `start()` после `stop()` сохраняет контекст, `stop()` может долго ждать HTTP-выгрузку (10/12 с), `print` остаётся, задачи действий не отслеживаются.  
  **Как исправить:** done-callback с логированием исключений, отмена/ожидание `_bg_tasks` в `stop()`, очередь событий с id фраз, `on_clear` в `stop()`, зафиксировать контракт `start/stop`, убрать `print`.

- [ ] **B-26 🔵 Продуктовый бэклог (обновлённый).**  
  **Где:** `plan.txt`, `EVENT.md`, `services/README.md`, `README.md`.  
  **Пункты:**
  - PNG-анимация/липсинк при звуке, мимика рта.
  - Реализовать `play_sound` (звуковые файлы), при необходимости `change_scene`/OBS WebSocket.
  - Рендерер субтитров (консоль/окно/OBS/WebSocket) — `SubtitleService` уже готов как источник событий.
  - Улучшение Talk mode: barge-in/перебивание, подавление эха TTS, отдельная память/контекст для создателя, индикация состояния в логе/интерфейсе.
  - Долговременная память и инициатива для режима компаньона; STT уже есть базово (VAD + GigaAM).
  - `pause`/`resume`, `PipelineController` с lock, `LLMWorker.cancel()`, лимит фразы 300 символов и флаш через 5 с, `accepting_new`, `/cancel` на прокси.
  - `RemoteTTSEngine`, Edge TTS, Piper-движок для `ru_RU-irina-medium.onnx`, мультиканальность, healthcheck/ретраи.
  - Автопереподключение Twitch/Redis/аватара и ретраи LLM.

---

## Рекомендуемый порядок исправления

1. **B-27** — добавить `onnx-asr` в зависимости (иначе чистый `uv sync` не запускает `act`).
2. **B-29 / B-28** — починить Talk mode (связь `controller.brain`, блокировка старых сообщений, очистка аудио/субтитров) и жизненный цикл STT-потоков.
3. **B-02 / B-03** — синхронизировать `play_sound`, проверять результат `set_state`, добавить reconnect аватара.
4. **B-07 / B-06** — логирование в файл и потеря ошибок аудио.
5. **B-04 / B-05** — Redis reconnect/раскладка и `check_llm/.env`.
6. **B-08 / B-09 / B-10** — TTS-пути/fallback, семантика skip/stop/mute, задачи действий.
7. **B-11 / B-12 / B-13** — Twitch, аудиоустройства, LLM-клиент.
8. **B-15, B-16, B-22** — банворды, зависимости, минимальные тесты и ruff.
9. Остальные P2/P3 и продуктовый бэклог.

---

## Быстрая проверка после исправлений

- [ ] `uv sync` в чистом окружении → `uv run python -c "import act.pipeline.stream_loop"` без ошибок (`onnx-asr` установлен).
- [ ] `ruff check src` и `python -m compileall -q src` без ошибок.
- [ ] Talk mode: пришло сообщение Twitch → включили `talk` → старое сообщение не озвучивается, текущий звук прерывается, субтитр очищен; после выключения чат снова работает.
- [ ] STT: включение/выключение Talk mode несколько раз, `stop()` не оставляет висеть потоки, фраза с «эм» в конце склеивается со следующей.
- [ ] `[ACTION: set_avatar happy] Привет!` валидируется и доходит до executor; `play_sound` либо работает, либо убран из промпта/реестра.
- [ ] Ручной запуск `uv run act` из корня и из другой директории (пути TTS, `.env`).
- [ ] `uv run python -m act.check_llm` с `.env` без ручного экспорта переменной.
- [ ] Без Redis пульт пишет понятный warning и переподключается; с Redis `talk/skip/mute/stop` работают в английской и русской раскладке.
- [ ] Аватар: `set_avatar` меняет состояние; при выключенном аватаре warning, а не ложный `ACTION execute`; порт в `test_avatar.py` совпадает с `AvatarClient`.
- [ ] В логах нет литералов `%s/%d`, ошибки Brain/STT/аудио попадают в файл.
