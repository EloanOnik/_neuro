# src/act/services/brain.py
import asyncio
import time
from pathlib import Path

import yaml
from loguru import logger

from act.core.context import ChatContext
from act.core.llm import LLMClient
from act.services.tts_player import TTSPlayer

# src/act/services/brain.py -> parents[0]=services, [1]=act, [2]=src, [3]=корень проекта
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Brain:
    def __init__(
        self,
        tts_player: TTSPlayer,
        controller=None,
        model: str = "qwen2.5:3b", # gemma3:12b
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
        self._maxsize = 10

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
        logger.info("Brain.start: Успешно")
        # запустить фоновую задачу обработки очереди
        self._task = asyncio.create_task(self._process_queue())
        self._started = True

    async def stop(self):
        if not self._started:
            logger.debug("Brain.stop: start не запустился, что бы выполнять stop")
            return
        self._started = False

        # 1. Мгновенно обрываем текущую генерацию LLM и озвучку
        if self.controller:
            self.controller.skip()

        # 2. Дожидаемся выхода из цикла очереди
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        # 3. Штатно выгружаем модель из памяти (теперь Ollama свободна и сделает это за ~1 сек)
        if self.llm_client:
            try:
                await self.llm_client.stop_stream_client()
            finally:
                await self.llm_client.close_stream_client()

        self.queue = None
        self.llm_client = None
        logger.info("Brain: остановлен")
        

    def enqueue(self, user: str, text: str, meta: dict):
        if self.queue is None or not self._started:
            raise RuntimeError("Brain не запущен") 
        if self.controller and self.controller.is_stopped:
            return
            
        payload = {
            "user": user,
            "text": text,
            "meta": meta,
            "ts": time.time(),
        }

        if self.queue.full():
            dropped = 0
            while not self.queue.empty():
                try:
                    self.queue.get_nowait()
                    self.queue.task_done()
                    dropped += 1
                except asyncio.QueueEmpty:
                    break
            print(f"Brain: очередь переполнена, сброшено сообщений: {dropped}")

        self.queue.put_nowait(payload)
        print(f"Brain: enqueue {user}: {text}")

    async def _process_queue(self):
        print("Brain: _process_queue запущен")
        while True:
            try:
                item = await self.queue.get()
                task: asyncio.Task | None = None
                try:
                    if self.controller and self.controller.is_stopped:
                        continue

                    task = asyncio.create_task(self._handle_item(item))
                    if self.controller:
                        self.controller.current_task = task
                    await task
                except asyncio.CancelledError:
                    # Если отменили саму _process_queue (при Shutdown) — отменяем дочернюю задачу и выходим
                    if task is not None and not task.done():
                        task.cancel()
                        try:
                            await task
                        except asyncio.CancelledError:
                            pass
                        raise
                    # Иначе это штатный SKIP/STOP — продолжаем цикл очереди
                    logger.debug("Brain: обработка сообщения прервана контроллером")
                except Exception as e:
                    print(f"{type(e).__name__}: {e}")
                finally:
                    if self.controller:
                        self.controller.current_task = None
                    self.queue.task_done()
            except asyncio.CancelledError:
                logger.info("Brain._process_queue: остановлен")
                break

    async def _handle_item(self, item): # использует другие подметоды
        """Оркестратор Brain: промпт → LLM → TTS → контекст."""
        prompt = self._build_prompt(item) # создать промпт 
        tokens = self._stream_llm(prompt) # просто вывод НЕ ДОБАВЛЯТЬ await
        answer = await self._flush_tts_buffer(tokens) # собирает предложения из токенов -> озвучивает -> выдает полный ответ llm для input context
        self.chat_context.add_user_message(item["text"]) # добавляет наш запрос в context
        self.chat_context.add_assistant_message(answer) # добавляет ответ LLM в контекст

        await self.tts_player.wait_until_done()
        await asyncio.sleep(2.0) # что бы tts не захлебывался 



    def _build_prompt(self, item):# создает промпт, контекст + то что пришло из чата
        """system prompt + context + this prompt"""
        messages = []
        messages.append({"role": "system", "content": self.system_prompt})
        messages.extend(self.chat_context.get_all())
        messages.append({"role": "user", "content": item["text"]})
        return messages


    def _stream_llm(self, prompt): # отправляет элемент из очереди в llm # подумать на счет async, yield
        """output llm (ollama) tokens"""
        return self.llm_client.stream_ask_generator(prompt)
        


    async def _flush_tts_buffer(self, tokens_async_iterator):# получает ответ llm из очереди его ответов
        """join tokens in sentence + speak + full ollama output"""
        #создать буфер для накопления токенов
        #передавать накопленные токены из буфера в tts при накоплении полного предложения
        #накапливать полный ответ LLM для дальнейшой записи в контекстное окно и предачи дальше
        buffer = ""
        full_response = ""

        async for token in tokens_async_iterator:
            print(token, end="", flush=True)
            buffer += token
            full_response += token
            if buffer.endswith(('.', '!', '?')):
                await self.tts_player.speak(buffer)
                buffer = ""
        print()

        if len(buffer) != 0:
            await self.tts_player.speak(buffer)
            buffer = ""

        return full_response

    
