# src/act/services/brain.py
import asyncio
import time
import re
from contextlib import aclosing
from pathlib import Path

import yaml
from loguru import logger

from act.core.context import ChatContext
from act.core.llm import LLMClient
from act.services.tts_player import TTSPlayer
from act.core.tools import registry, executor

# src/act/services/brain.py -> parents[0]=services, [1]=act, [2]=src, [3]=корень проекта
PROJECT_ROOT = Path(__file__).resolve().parents[3]

# _ACTION_RE = __import__("re").compile(r"^\s*\[ACTION:\s*(\w+)\s+(\w+)\s*\]\s*")
_ACTION_RE = re.compile(r"^\s*\[ACTION:\s*([^\]]+?)\s*\]\s*")
_ACTION_PREFIX = "[ACTION:"


class Brain:
    def __init__(
        self,
        tts_player: TTSPlayer,
        controller=None,
        executor=None,
        model: str = "gemma3:12b", # qwen2.5:3b
        path_system_prompt: str | Path = PROJECT_ROOT / "config" / "system.yaml",
    ):
        self.model = model
        self.controller = controller
        self.queue: asyncio.Queue | None = None
        self.llm_client: LLMClient | None = None
        self.chat_context = ChatContext()
        self.tts_player = tts_player
        self._task = None
        self.path_system_prompt = Path(path_system_prompt)
        self.system_prompt = self._load_system_prompt()
        self._started = False
        self._stopping = False
        self._maxsize = 10
        self._NEWLINES = re.compile(r"[\r\n]+")
        self.executor = executor
        

    def _sanitize_user(self, user: str, limit: int = 32) -> str:
        if not user:
            return "anon"
        user = self._NEWLINES.sub(" ", user).strip()
        return user[:limit] or "anon"

    def _format_user_turn(self, item) -> str:
        return f"{self._sanitize_user(item['user'])}: {item['text']}"

    def _load_system_prompt(self) -> str:
        with self.path_system_prompt.open(encoding="utf-8") as f:
            data = yaml.safe_load(f)

        prompt = (data.get("system_prompt") or "").strip()
        if not prompt:
            error_msg = f"system_prompt пустой или отсутствует: {self.path_system_prompt}"
            logger.error(error_msg)
            raise ValueError(error_msg)
        return prompt

    async def start(self): 
        if self._started:
            logger.debug("Brain.start: невозможно запустить start второй раз")
            return
        self.llm_client = LLMClient(model=self.model)
        if not await self.llm_client.load_stream_model():
            await self.llm_client.close_stream_client()
            self.llm_client = None
            raise RuntimeError("Не удалось загрузить модель LLM. Выход из start (brain)")
        self.queue = asyncio.Queue(maxsize=self._maxsize)
        self._stopping = False
        logger.info("Brain.start: Успешно")
        # запустить фоновую задачу обработки очереди
        self._task = asyncio.create_task(self._process_queue())
        self._started = True

    async def stop(self):
        if not self._started:
            logger.debug("Brain.stop: start не запустился, что бы выполнять stop")
            return
        self._started = False
        self._stopping = True
        self.clear_queue()

        # 1. Сначала гасим звук и запрещаем воркеру брать новые сообщения.
        #    Важно НЕ звать controller.skip(): он отменяет дочернюю задачу
        #    раньше воркера, и тогда отмена воркера ошибочно принимается
        #    за обычный skip и проглатывается.
        try:
            self.tts_player.skip()
        except Exception:
            logger.exception("Brain.stop: ошибка при очистке TTS")

        # 2. Отменяем текущую обработку и сам воркер, но с таймаутом:
        #    shutdown не должен зависнуть, даже если LLM-стрим не закрылся.
        current = self.controller.current_task if self.controller else None
        if current is not None and not current.done():
            current.cancel()

        if self._task:
            self._task.cancel()
            try:
                _, pending = await asyncio.wait({self._task}, timeout=10.0)
            except asyncio.CancelledError:
                pending = set()
            if pending:
                logger.warning("Brain.stop: воркер не остановился за 10 секунд")
            self._task = None
            if self.controller:
                self.controller.current_task = None

        # 3. Выгружаем модель в любом случае, даже если воркер не остановился.
        if self.llm_client:
            try:
                await asyncio.wait_for(
                    self.llm_client.stop_stream_client(),
                    timeout=12.0,
                )
            except asyncio.TimeoutError:
                logger.error("Brain.stop: выгрузка модели не уложилась в 12 секунд")
            except Exception:
                logger.exception("Brain.stop: ошибка при выгрузке модели")
            finally:
                try:
                    await self.llm_client.close_stream_client()
                except Exception:
                    logger.exception("Brain.stop: ошибка при закрытии HTTP-клиента")

        self.queue = None
        self.llm_client = None
        logger.info("Brain: остановлен")
        

    def clear_queue(self) -> None:
        if self.queue is None:
            return
        while not self.queue.empty():
            try:
                self.queue.get_nowait()
                self.queue.task_done()
            except asyncio.QueueEmpty:
                break

    def enqueue(self, user: str, text: str, meta: dict):
        if self.queue is None or not self._started:
            raise RuntimeError("Brain не запущен")
        if self._stopping:
            return
        if self.controller and self.controller.is_stopped:
            return

        is_creator = meta.get("source") == "creator"

        # Если включен режим диалога с создателем — игнорируем сообщения из чата
        if (
            self.controller
            and getattr(self.controller, "talk_mode", False)
            and not is_creator
        ):
            return

        # Если заговорил создатель — очищаем накопившийся хвост чата, чтобы ответить мгновенно
        if is_creator:
            self.clear_queue()

        payload = {
            "user": user,
            "text": text,
            "meta": meta,
            "ts": time.time(),
        }

        if self.queue.full():
            self.clear_queue()

        self.queue.put_nowait(payload)
        logger.debug(f"Brain: enqueue [{meta.get('source')}] {user}: {text}")


    async def _process_queue(self):
        print("Brain: _process_queue запущен")
        queue = self.queue
        assert queue is not None
        while True:
            try:
                item = await queue.get()

                # Пока ждали сообщение, мог начаться shutdown.
                if self._stopping:
                    queue.task_done()
                    break

                task: asyncio.Task | None = None
                try:
                    if self.controller and self.controller.is_stopped:
                        continue

                    task = asyncio.create_task(self._handle_item(item))
                    if self.controller:
                        self.controller.current_task = task
                    await task
                except asyncio.CancelledError:
                    if self._stopping:
                        # Это остановка приложения, а не SKIP: выходим из цикла.
                        if task is not None and not task.done():
                            task.cancel()
                            try:
                                await task
                            except asyncio.CancelledError:
                                pass
                        raise
                    # Иначе это штатный SKIP — продолжаем цикл очереди.
                    logger.debug("Brain: обработка сообщения прервана контроллером")
                except Exception as e:
                    print(f"{type(e).__name__}: {e}")
                finally:
                    if self.controller:
                        self.controller.current_task = None
                    queue.task_done()
            except asyncio.CancelledError:
                logger.info("Brain._process_queue: остановлен")
                break

    async def _handle_item(self, item): # использует другие подметоды
        """Оркестратор Brain: промпт → LLM → TTS → контекст."""
        prompt = self._build_prompt(item) # создать промпт 
        tokens = self._stream_llm(prompt) # просто вывод НЕ ДОБАВЛЯТЬ await
        # aclosing гарантирует, что при отмене задачи HTTP-стрим Ollama
        # будет закрыт сразу, а не после сборки мусора.
        async with aclosing(tokens) as stream:
            answer = await self._flush_tts_buffer(stream) # собирает предложения из токенов -> озвучивает -> выдает полный ответ llm для input context
        self.chat_context.add_user_message(self._format_user_turn(item)) # добавляет наш запрос в context
        self.chat_context.add_assistant_message(answer) # добавляет ответ LLM в контекст

        await self.tts_player.wait_until_done()
        await asyncio.sleep(2.0) # что бы tts не захлебывался 



    def _build_prompt(self, item):# создает промпт, контекст + то что пришло из чата
        """system prompt + context + this prompt"""
        messages = []
        messages.append({"role": "system", "content": self.system_prompt})
        messages.extend(self.chat_context.get_all())
        messages.append({"role": "user", "content": self._format_user_turn(item)})
        return messages


    def _stream_llm(self, prompt): # отправляет элемент из очереди в llm # подумать на счет async, yield
        """output llm (ollama) tokens"""
        return self.llm_client.stream_ask_generator(prompt)
        


    # async def _flush_tts_buffer(self, tokens_async_iterator):# получает ответ llm из очереди его ответов
    #     """join tokens in sentence + speak + full ollama output"""
    #     #создать буфер для накопления токенов
    #     #передавать накопленные токены из буфера в tts при накоплении полного предложения
    #     #накапливать полный ответ LLM для дальнейшой записи в контекстное окно и предачи дальше
    #     buffer = ""
    #     full_response = ""

    #     async for token in tokens_async_iterator:
    #         print(token, end="", flush=True)
    #         buffer += token
    #         full_response += token
    #         if buffer.endswith(('.', '!', '?')):
    #             await self.tts_player.speak(buffer)
    #             buffer = ""
    #     print()

    #     if len(buffer) != 0:
    #         await self.tts_player.speak(buffer)
    #         buffer = ""

    #     return full_response

    async def _flush_tts_buffer(self, tokens_async_iterator):
        """
        Токены LLM → предложения → TTS.
        [ACTION: tool arg] в начале ответа парсится, валидируется и запускается
        параллельно с TTS. В контекст (full_response) тег сохраняется — чтобы
        модель видела собственные вызовы в истории.
        """
        buffer = ""
        full_response = ""
        action_resolved = False  # False → ещё ищем тег в начале ответа

        async for token in tokens_async_iterator:
            print(token, end="", flush=True)
            buffer += token
            full_response += token

            # ── Детекция тега в начале ответа ──
            if not action_resolved:
                result = self._try_extract_action(buffer)
                if result is not None:
                    if result is not False:
                        tool, arg = result
                        self._dispatch_action(tool, arg)
                        buffer = self._strip_action_tag(buffer)
                    action_resolved = True
                elif len(buffer) > 200:
                    # Страховка: тег короткий, если его до сих пор нет — его не будет
                    logger.warning("ACTION: тег не распознан за 200 символов")
                    action_resolved = True

            # ── Нарезка на предложения (как было, но не озвучиваем пустое/пунктуацию) ──
            if buffer.endswith(('.', '!', '?')) and buffer.strip(' \t\n.,!?'):
                await self.tts_player.speak(buffer)
                buffer = ""

        print()

        if buffer.strip(' \t\n.,!?'):
            await self.tts_player.speak(buffer)

        return full_response


    def _try_extract_action(self, buf: str):
        """
        Пытается распарсить [ACTION: tool arg] в начале буфера.

        Возвращает:
        - (tool, arg) — тег найден и валиден
        - False       — не тег или битый тег (см. warning)
        - None        — нужно ещё токенов
        """
        m = _ACTION_RE.match(buf)
        if m:
            body = m.group(1)                       # "set_avatar talking"
            parts = body.split(maxsplit=1)          # ["set_avatar", "talking"]
            if len(parts) != 2 or not parts[1].strip():
                logger.warning("Malformed ACTION tag: {!r}", body)
                return False                        # ← битый тег, не кортеж
            return parts[0], parts[1].strip()       # ← кортеж (tool, arg)

        stripped = buf.lstrip()
        if not stripped:
            return None

        if stripped[0] != "[":
            return False

        if len(stripped) < len(_ACTION_PREFIX):
            return None if _ACTION_PREFIX.startswith(stripped) else False

        if not stripped.startswith(_ACTION_PREFIX):
            return False

        if "]" in stripped:
            logger.warning("Malformed ACTION tag (empty payload): {!r}", stripped)
            return False

        return None

    def _strip_action_tag(self, buf: str) -> str:
        m = _ACTION_RE.match(buf)
        if m:
            return buf[m.end():]
        return buf

    def _dispatch_action(self, tool: str, arg: str) -> None:
        ok, reason = registry.validate(tool, arg)
        if not ok:
            logger.warning("ACTION rejected: {}", reason)
            return
        if self.executor is None:
            logger.warning("Executor не передан в Brain")
            return
        logger.info("ACTION dispatch: {}({})", tool, arg)
        task = asyncio.create_task(self.executor.execute(tool, arg))
        task.add_done_callback(self._on_action_done)

    def _on_action_done(self, task: asyncio.Task) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.exception("ACTION execute failed", exc_info=exc)
