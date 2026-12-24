import asyncio
import inspect
from collections.abc import Awaitable, Callable
from contextlib import aclosing

from loguru import logger

from act.core.audio.output import AudioOutput
from act.core.tts.base import TTSEngine

SubtitleCallback = Callable[[str], None | Awaitable[None]]
ClearCallback = Callable[[], None | Awaitable[None]]

class TTSPlayer:
    def __init__(
        self,
        engine: TTSEngine,
        output: AudioOutput,
        maxsize: int = 10,
        sentence_pause: float = 0.3,
        on_phrase_started: SubtitleCallback | None = None,
        on_phrase_finished: SubtitleCallback | None = None,
        on_clear: ClearCallback | None = None,
    ):
        self.engine = engine
        self.output = output
        self.sentence_pause = sentence_pause
        self.on_phrase_started = on_phrase_started
        self.on_phrase_finished = on_phrase_finished
        self.on_clear = on_clear
        self.queue: asyncio.Queue[str] | None = None
        self._task: asyncio.Task | None = None
        self._bg_tasks: set[asyncio.Task] = set()
        self._started = False
        self._maxsize = maxsize
        self._lock = asyncio.Lock()

    def _emit(
        self,
        callback: SubtitleCallback | ClearCallback | None,
        text: str | None = None,
    ) -> None:
        """Вызывает коллбэк субтитров без блокировки цикла воспроизведения."""
        if callback is None:
            return
        try:
            res = callback() if text is None else callback(text)
            if inspect.isawaitable(res):
                task = asyncio.create_task(res)
                self._bg_tasks.add(task)
                task.add_done_callback(self._bg_tasks.discard)
        except Exception:
            logger.exception("TTSPlayer: ошибка в коллбэке субтитров")

    def skip(self) -> None:
        """Очистить очередь предложений и мгновенно оборвать текущий звук."""
        self._clear_queue()
        self.output.abort()
        self._emit(self.on_clear)

    async def start(self) -> None:
        async with self._lock:
            if self._started:
                return
            if not self.output.find_vbcable_devices():
                raise RuntimeError("TTSPlayer: VB-Cable не найден")

            await self.engine.load()
            try:
                self.queue = asyncio.Queue(maxsize=self._maxsize)
                self._task = asyncio.create_task(self._process_queue())
                self._started = True
                logger.info(f"TTSPlayer: запущен (engine={self.engine.name})")
            except Exception:
                await self.engine.unload()
                raise

    async def stop(self) -> None:
        async with self._lock:
            if not self._started:
                return
            self._started = False
            self.output.abort()
            if self._task:
                self._task.cancel()
                try:
                    await self._task
                except asyncio.CancelledError:
                    pass
                self._task = None
            if self.queue is not None:
                self._clear_queue()
                self.queue = None
            await self.engine.unload()
            logger.info("TTSPlayer: остановлен")

    async def speak(self, text: str) -> None:
        q = self.queue
        if q is None or not self._started:
            raise RuntimeError("TTSPlayer: не запущен")

        if not text or not any(ch.isalnum() for ch in text):
            return

        await q.put(text.strip())

    async def wait_until_done(self) -> None:
        """Дождаться озвучивания всех фраз в очереди."""
        q = self.queue
        if q is not None and self._started:
            await q.join()

    async def _process_queue(self) -> None:
        q = self.queue
        assert q is not None
        while True:
            text = await q.get()
            started = False
            try:
                stream = self.engine.synthesize(text)
                if inspect.isawaitable(stream):
                    stream = await stream

                # Показываем субтитр ровно в момент начала воспроизведения звука
                self._emit(self.on_phrase_started, text)
                started = True

                if hasattr(stream, "__aiter__"):
                    async with aclosing(stream) as safe_stream:
                        await self.output.play(safe_stream)
                else:
                    await self.output.play(stream)

                # Небольшая естественная пауза между фразами, если в очереди есть ещё текст
                if self.sentence_pause > 0 and not q.empty():
                    await asyncio.sleep(self.sentence_pause)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.exception(f"[TTS {self.engine.name}] Ошибка на тексте {text!r}: {e}")
            finally:
                 # Убираем субтитр только если фраза реально начинала играть
                if started:
                    self._emit(self.on_phrase_finished, text)
                q.task_done()

    def _clear_queue(self) -> None:
        if self.queue is None:
            return
        while not self.queue.empty():
            try:
                self.queue.get_nowait()
                self.queue.task_done()
            except asyncio.QueueEmpty:
                break