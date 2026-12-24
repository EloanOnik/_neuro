# TODO — баги и недочёты `act`

**Дата аудита:** 24.12.2026  
**База:** коммит `a7a7351` + текущие изменения (`config/system.yaml`, `adapters/redis_control.py`, `core/llm.py`).  
**Что просмотрено:** `src/act` (включая `core/stt/vad.py`, `core/stt/listener.py`, `services/subtitles.py`, `remote.py`, `redis_control.py`, `llm.py`, `controller.py`), `config/`, `pyproject.toml`, `README.md`, `docs/`, `google_colab.ipynb`, `test_stt.py`, `test_0.py`, `test_avatar.py`, `measure_silero_latency.py`, `services/README.md`, логи.  
**Проверка:** `ruff check src test_stt.py test_avatar.py` — чисто; `compileall` — OK; VAD-парити с `silero-vad` проверено; импорт `STTListener` без `torch`/`silero-vad` работает. Живые Twitch/Colab/аватар/VB-Cable/Redis проверялись ранее вручную, не автотестами.

**Обозначения:** 🔴 блокер · 🟠 баг · 🟡 недочёт · 🔵 улучшение.  
**Как пользоваться:** отмечайте `[x]` после исправления. Архитектура — [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md), инструкция — [`README.md`](README.md).

---

## Что уже исправлено

- [x] **B-01** — парсер `[ACTION: ...]` в `brain.py`: regex с одной группой + `split(maxsplit=1)`, битые теги логируются. Осталось: битый тег не вырезается из TTS-буфера.
- [x] **B-03 частично** — `AvatarClient`: URL `55402`, состояния `happy/sad/angry/neutral/talking`, флаги `connected`/`last_state_ok`, сброс сокета при ошибке отправки, `ensure_ascii=False`, lock на `start/stop`.
- [x] **`TTSPlayer` и субтитры** — `SubtitleService`, callbacks `on_phrase_started/on_phrase_finished/on_clear`, исправлен `_emit(on_clear)` (zero-arg callback), `skip()` больше не падает с `TypeError`; `SubtitleService` не стирает новую фразу завершением старой.
- [x] **STT/Talk mode** — `STTListener` (Silero VAD ONNX + GigaAM-v3), Talk mode, команда `talk`, авто-выбор микрофона, ресемплинг через `gcd` для 44.1/48 кГц, склейка фраз со словами-связками, `test_stt.py` приведён к той же логике.
- [x] **VAD без `torch`** — `core/stt/vad.py` (`SileroVADOnnx` + `VADIterator`), модель `core/stt/assets/silero_vad.onnx`; `silero-vad` и `torch` удалены из зависимостей/`.venv`; `onnx-asr` и `pynput` добавлены в `pyproject.toml`.
- [x] **Пульт** — `remote.py` объединяет терминал (`L/S/M/Q`, русская раскладка, `Ctrl+C`/`Esc` через `msvcrt.getwch`) и глобальные клавиши (`Home/End/PgUp/PgDn/vk 255`, `pynput`); клавиши `F` и мышь убраны; ошибки Redis ловятся; `test_0.py` стал легаси.
- [x] **Redis** — слушатель в `adapters/redis_control.py`: до 5 попыток с паузой 3 с, затем warning и выход без блокировки `act`; ошибки команды не убивают задачу; `pubsub`/клиент закрываются; подключение не мешает основному циклу.
- [x] **LLM-прокси** — `OLLAMA_PROXY` применяется только в `LLMClient`; поддерживаются `http://`/`https://`; `off/none/direct/0`/пусто отключают прокси; невалидный формат логируется и игнорируется; при недоступном прокси на прогреве — одна попытка напрямую.
- [x] **Слова-связки** — `is_hesitation()`/`strip_hesitation()`; слова `эм/ээ/э-э/мм/м-м/а-а/ну/типа/короче/значит`; пунктуация в regex не входит, хвостовые `.,!?…` отрезаются отдельно.
- [x] **Зависимости/линт** — убраны `torch`, `silero-vad`, битый `test_avatar` entry point; `ruff check src test_stt.py test_avatar.py` проходит без ошибок; `README.md`, `docs/HOW_IT_WORKS.md`, `docs/pipeline.svg`, `TODO.md` обновлены под текущий код.

---

## P0 — Критические баги

- [ ] **B-02 🔴 `play_sound` объявлен, но не реализован.**  
  **Где:** `config/system.yaml`, `core/tools/registry.py`, `core/tools/executor.py`.  
  **Что не так:** промпт и реестр разрешают `[ACTION: play_sound laugh/wow/sigh/applause]`, но `Executor.execute()` обрабатывает только `set_avatar/set_expression/set_state` и пишет «неизвестный tool». `Executor` не проверяет `avatar.last_state_ok`, поэтому лог `ACTION execute` не гарантирует отправку.  
  **Как исправить:** реализовать звуки или убрать `play_sound` из промпта/реестра; проверять результат `set_state`; удалить/подключить ветки `set_expression`/`set_state`.

---

## P1 — Высокий приоритет

- [ ] **B-03 🟠 Остатки интеграции с аватаром.**  
  **Где:** `adapters/avatar_ws.py`, `core/tools/executor.py`, `test_avatar.py`.  
  **Что не так:** нет автопереподключения и фонового `recv`; после ошибки отправки `_ws=None`, но `start()` сам не вызывается; `Executor` игнорирует `last_state_ok`; в `avatar_ws.py` остались `%s` в сообщениях Loguru; `test_avatar.py` использует порт `55639` вместо `55402`; URL и `id="mini"` зашиты; нет ACK.  
  **Как исправить:** reconnect с backoff, фоновое чтение, проверка `last_state_ok`, формат `{}`, синхронизировать порт/URL, вынести настройки.

- [ ] **B-05 🟠 `check_llm.py` не загружает `.env`, клиент не закрывается в `finally`; `load_dotenv()` в `main.py` зависит от cwd.**  
  **Где:** `src/act/check_llm.py`, `src/act/main.py`.  
  **Симптом:** `uv run python -m act.check_llm` без экспортированного env идёт на `http://localhost:11434`; запуск `act` не из корня не видит `.env`.  
  **Как исправить:** `load_dotenv(PROJECT_ROOT / ".env")` в обоих местах, `try/finally` для `close_stream_client()`, понятная ошибка подключения.

- [ ] **B-06 🟠 Ошибка аудиопотока теряется.**  
  **Где:** `core/audio/output.py` (`_AudioWriter._run`, `finish`).  
  **Причина:** повторный `raise` в `except sd.PortAudioError` при `not self._aborted` не ловится соседним `except BaseException`, `_exc` остаётся `None`; поток умирает, звук пропадает, ошибка не попадает в лог.  
  **Как исправить:** сохранять `self._exc` для всех исключений и поднимать в `finish()`/`write()`; тест с падающим `OutputStream`.

- [ ] **B-07 🟠 Логирование: `%s/%d` в Loguru и `print` мимо лог-файла.**  
  **Где:** `core/audio/output.py` (строки с `%s/%d`), `adapters/avatar_ws.py`, `services/brain.py` (`print("_process_queue запущен")`, `print` токенов и исключений), `adapters/chat/twitch.py`.  
  **Симптом:** в логе остаётся `VB-Cable найден: ID %d (%d Hz)`; ошибки `_process_queue` и токены не попадают в файл. `Brain.enqueue` уже переведён на `logger.debug` (исправлено).  
  **Как исправить:** `{}`/`logger.opt(exception=e)`, заменить `print` на logger.

- [ ] **B-08 🟠 TTS-пути зависят от cwd; Kokoro/fallback/edge не работают.**  
  **Где:** `core/tts/silero_engine.py`, `kokoro_engine.py`, `factory.py`, `fallback_engine.py`, `config/tts.yaml`.  
  **Что не так:** относительный `tts_models/silero_onnx` от cwd; пути Kokoro не совпадают с `tts_models/kokoro_onnx/`, загрузка синхронная; `FallbackEngine` не подключён и не перебирает движки при ошибке `load()`; `edge`/`piper` мертвы.  
  **Как исправить:** пути от `PROJECT_ROOT`, `to_thread` для Kokoro, подключить fallback, удалить/реализовать edge.

- [ ] **B-09 🟠 `skip`/`stop`/`mute` и `StreamController`.**  
  **Где:** `core/controller.py`, `services/tts_player.py`, `services/brain.py`, `services/README.md`.  
  **Что не так:** `skip()` отменяет `current_task` Brain вместе с LLM-стримом и очищает всю очередь TTS; незавершённый `to_thread`-синтез не отменяется; `toggle_mute` возвращает громкость `1.0`, теряя прежнюю; `toggle_stop` при остановке вызывает `skip`, накопленные сообщения отбрасываются; нет lock/состояний `PAUSED/RESUME`; `toggle_talk()` использует приватный `_clear_queue()`.  
  **Как исправить:** синхронизировать с ТЗ/документацией, отдельный interrupt текущей фразы, хранить громкость, lock/состояния.

- [ ] **B-10 🟠 Задачи действий не отслеживаются, ошибки Executor проглатываются.**  
  **Где:** `services/brain.py` (`_dispatch_action`), `core/tools/executor.py`.  
  **Что не так:** `asyncio.create_task` без хранения/отмены в `Brain.stop()`; `Executor.execute` сам ловит исключения, `_on_action_done` их не видит; нет таймаута/лимита действий.  
  **Как исправить:** set задач действий, отмена/ожидание при остановке, `logger.opt(exception=...)`, таймаут.

- [ ] **B-11 🟠 Twitch-клиент без reconnect, теряет сокет, не перезапускается.**  
  **Где:** `adapters/chat/twitch.py`.  
  **Что не так:** нет автопереподключения; `secure_sock` вне `try/finally`; ошибки в stdout; `stop()` не закрывает сокет и блокирует до 2 с; `_running` не сбрасывается в `start()`; `send()` вместо `sendall()`.  
  **Как исправить:** `try/finally`, reconnect с backoff, сброс `_running`, `sendall`, логирование.

- [ ] **B-28 🟠 STTListener: жизненный цикл потоков, гонки и эхо.**  
  **Где:** `core/stt/listener.py`, `core/stt/vad.py`, `pipeline/stream_loop.py`.  
  **Что не так:**
  - `_vad_worker`/`_stt_worker` блокируются на `queue.get()`; `stop()` не будит и не джойнит потоки;
  - `start()` не идемпотентен; ошибка загрузки модели роняет `StreamLoop.start()` без понятного сообщения;
  - `_stt_worker` проверяет `muted` только до `recognize()`: выключение Talk mode во время распознавания не отменяет отправку промпта; `_phrase_queue`/`pending_parts` очищаются не полностью;
  - нет подавления эха: TTS из колонок может распознаваться микрофоном;
  - `_emit_prompt` проверяет только `asyncio.iscoroutine` и не логирует ошибки callback;
  - VAD/модель/порог/тишина/длительность чанка захардкожены.  
  **Исправлено:** авто-микрофон, `gcd`-ресемплинг, torch-free VAD, слова-связки без пунктуации.  
  **Как исправить:** остановка через sentinel + join, guard повторного `start`, try/except загрузки моделей, проверка `muted` после `recognize`, echo suppression/флаг «TTS говорит», вынести настройки в конфиг.

- [ ] **B-29 🟠 Talk mode не очищает очередь Brain и не блокирует уже накопленные сообщения Twitch.**  
  **Где:** `core/controller.py`, `pipeline/stream_loop.py`, `services/brain.py`.  
  **Что не так:** `StreamController.brain` инициализируется `None`, но `StreamLoop.start()` не присваивает `controller.brain = self.brain`, поэтому `brain.clear_queue()` в `toggle_talk()` не вызывается. `Brain._process_queue()` проверяет только `is_stopped`, не `talk_mode`, поэтому старые элементы очереди продолжают обрабатываться. `toggle_talk()` вызывает `tts_player._clear_queue()`, но не `output.abort()`/`on_clear` — текущая фраза/субтитр могут остаться.  
  **Как исправить:** назначить `controller.brain`, проверять `talk_mode` в `_process_queue` (кроме `creator`), согласованно очищать очередь/аудио/субтитр, тест сценария «чат → talk → старые сообщения не отвечают».

---

## P2 — Средние баги и недочёты

- [ ] **B-12 🟡 `AudioOutput`: устройство и громкость.**  
  `find_vbcable_devices()` игнорирует `device_index`, перезаписывает `target_sr`; `target_ch > 2` не поддерживается; `_bind_volume_control` сравнивает имена точным `upper()` и может молча не привязаться; `CoInitialize` без `CoUninitialize`; новый `OutputStream`/поток на каждую фразу; нет нормализации int16/PCM.

- [ ] **B-13 🟡 `LLMClient`: ретраи и мёртвый код.**  
  Нет повторов/фолбэка для стрима/прогрева при HTTP/сетевых сбоях (кроме proxy→direct на прогреве); `self._client` не используется; опечатки `load_straem_model`; `close_stream_client` без синхронизации; `OLLAMA_PROXY` уже валидируется и умеет off/direct-fallback.

- [ ] **B-14 🟡 Подготовка русского текста Silero.**  
  `_prepare_ru_text` удаляет `…`, кавычки, `%`, скобки; `num2words` даёт именительный падеж; длинные числа разбиваются на цифры; `squeeze()` может дать 0-d массив; копия функции в `measure_silero_latency.py`; нет lock в `load()`.

- [ ] **B-15 🟡 Фильтр чата.**  
  `filter/words.txt` (30 КБ) не читается, `banned_words=[]`; поиск подстрокой (`ass` ловит `classic`); ссылки только `http/https/www`; нет per-user rate limit.

- [ ] **B-16 🟡 Зависимости.**  
  `comtypes` импортируется напрямую, но не указан; `faster-whisper`, `ollama`, `edge-tts`, `kokoro-onnx` фактически не используются/не готовы; `onnx-asr` и `pynput` добавлены; `torch`/`silero-vad` удалены. Убрать лишнее, добавить прямые зависимости.

- [ ] **B-17 🟡 `StreamLoop`: устойчивость.**  
  `STTListener.start()` выполняется всегда при запуске (даже без Talk mode) и может упасть; `run()` не ловит неожиданные ошибки фильтра; `chat_filter` создаётся дважды; `TwitchChat.stop()` синхронно блокирует loop; f-строки в `logger.debug`; в коде остался комментарий `ИСПРАВЛЕНО`. Redis-задача теперь ограничена 5 попытками и не блокирует запуск.

- [ ] **B-18 🟡 Контекст диалога.**  
  `deque(maxlen=10)` может начинаться с `assistant`; нет лимита токенов/символов; создатель пишет в тот же контекст с префиксом «Создатель:»; история только RAM.

- [ ] **B-19 🟡 Colab-прокси.**  
  `chunk.split(b"\n")` без буферизации теряет строки логов; `httpx.AsyncClient` может не закрыться при ошибке `send`; модель `gemma3:12b` захардкожена отдельно; туннель без авторизации/rate limit; нет `/cancel`.

- [ ] **B-20 🟡 Скрипты и легаси.**  
  `test_avatar.py` — порт `55639` против `55402`, `peek_state` без таймаута/через строковый поиск; `measure_silero_latency.py` — устаревший `./models/silero_v5_ru`, неиспользуемый `--sample-rate`, дублирует `_prepare_ru_text`; `test_0.py` — старый пульт, дублирует `remote.py`; `core/events.py` закомментирован; `actors/` пуст; `src/act/__init__.py` содержит неиспользуемую `main()`. `test_stt.py` обновлён под новый VAD/hesitation.

- [ ] **B-21 🟡 Захардкоженные параметры.**  
  Канал `#OOOMkilled`, модель LLM, URL/канал Redis, URL/id аватара, размеры очередей, пауза 2 с, `gemma3:12b` в Colab, `mic_index`/VAD-пороги/модель GigaAM — в коде. Микрофон теперь авто, `OLLAMA_PROXY` вынесен в env.

---

## P3 — Качество, документация, безопасность, планы

- [ ] **B-22 🔵 Автотесты и CI.**  
  `ruff` сейчас проходит; есть ручные скрипты `test_stt.py`, `test_avatar.py`, `test_0.py`, но нет pytest/CI. Добавить тесты: парсер ACTION, registry/filter, `is_hesitation`/`strip_hesitation`, VAD-парити, callbacks субтитров, Redis retry (5 попыток), прокси-валидация/fallback, Talk mode сценарий.

- [ ] **B-23 🔵 Документация и служебные файлы.**  
  `README.md`, `docs/HOW_IT_WORKS.md`, `docs/pipeline.svg`, `TODO.md` обновлены 24.12.2026. Осталось: `src/act/services/README.md` — старое ТЗ с нереализованными пунктами и служебной фразой в конце; `plan.txt`/`EVENT.md` — исторические заметки; `bugs/` пуст; комментарии `.gitignore` в неверной кодировке; решить судьбу `test_0.py`.

- [ ] **B-24 🔵 Безопасность и злоупотребления.**  
  Текст зрителя вставляется в промпт без защиты от инъекций; публичный туннель Ollama без авторизации; нет per-user rate limit в чате; в `config/system.yaml` добавлена инструкция «с создателем можно газлайтить/абьюзить» — осознанный выбор, но стоит учитывать при расширении доступа к пульту (`talk`). Защитить туннель, ограничить частоту сообщений, маркировать пользовательский ввод.

- [ ] **B-25 🔵 `TTSPlayer`/`Brain`: фоновые задачи и остановка.**  
  `_bg_tasks` не отменяются/не ожидаются в `TTSPlayer.stop()`, исключения фоновых callbacks не логируются (done-callback только discard); `on_phrase_started` вызывается до реального звука; `on_phrase_finished` приходит после `sentence_pause`; при `stop()` нет явного `on_clear`; `Brain.stop()` может ждать сеть до 10–12 с; `Brain.start()` после `stop()` сохраняет контекст; `print` остаётся.

- [ ] **B-26 🔵 Продуктовый бэклог.**  
  Рендерер субтитров (консоль/окно/OBS/WebSocket) — `SubtitleService` готов; `play_sound`; липсинк/мимика; долговременная память/инициатива; `pause/resume`/`PipelineController`/`LLMWorker.cancel()`/`accepting_new`; лимит фразы 300 символов/флаш 5 с; `/cancel` на прокси; `RemoteTTSEngine`, Edge/Piper; автопереподключение Twitch/аватара; звуковое echo suppression.

---

## Рекомендуемый порядок исправления

1. **B-29 / B-28** — Talk mode и жизненный цикл STT-потоков (это ядро нового функционала).
2. **B-02 / B-03** — `play_sound`/синхронизация инструментов, проверка `last_state_ok`, reconnect аватара.
3. **B-07 / B-06** — логи в файл и потеря ошибок `PortAudioError`.
4. **B-05 / B-08** — `.env`/`check_llm`, пути TTS/Kokoro/fallback.
5. **B-09 / B-10 / B-11** — семантика `skip/stop/mute`, задачи действий, reconnect Twitch.
6. **B-15 / B-16 / B-22** — банворды, чистка зависимостей, минимальные pytest-тесты и CI.
7. Остальные P2/P3 и бэклог.

---

## Быстрая проверка после исправлений

- [ ] `uv run python -c "import act.pipeline.stream_loop"` без `torch`/`silero-vad` в окружении.
- [ ] `ruff check src test_stt.py test_avatar.py` и `python -m compileall -q src` — без ошибок.
- [ ] Talk mode: пришло сообщение Twitch → включили `talk` → старые сообщения не озвучиваются, текущий звук и субтитр очищены; после выключения чат снова работает.
- [ ] STT: `эм`, `э-э`, `ну` в конце фразы не отправляют промпт сразу; `"Поделаешь, эм."` + `"Ну, ладно."` → один итоговый промпт; `stop()` не оставляет висеть потоки.
- [ ] Proxy: `OLLAMA_PROXY=off` → прямой запрос; невалидный `127.0.0.1:10809` → warning + direct; недоступный `http://127.0.0.1:10809` → warning + одна попытка direct; валидный `http://127.0.0.1:10809` → запрос через прокси.
- [ ] Redis: при недоступном сервере 5 попыток с паузой 3 с → warning → `act` работает без пульта; при доступном — команды `talk/skip/mute/stop` из `remote` работают.
- [ ] `remote`: `Ctrl+C`/`Esc` в терминале выходит; `Home/End/PgUp/PgDn/vk 255` работают глобально; `F`-клавиш и мыши нет.
- [ ] `[ACTION: set_avatar happy] Привет!` доходит до Executor; `play_sound` либо работает, либо убран из промпта/реестра.
- [ ] `uv run python -m act.check_llm` с `.env` без ручного экспорта переменной.
