import asyncio
from collections.abc import Awaitable, Callable
import inspect
from loguru import logger

Subscriber = Callable[[str | None], None | Awaitable[None]]


class SubtitleService:

  def __init__(self):
    self.text: str | None = None
    self._subscribers: set[Subscriber] = set()

  def subscribe(self, callback: Subscriber) -> None:
    """Подписать внешний обработчик (например, отправку по WebSocket или обновление UI)."""
    self._subscribers.add(callback)

  def unsubscribe(self, callback: Subscriber) -> None:
    self._subscribers.discard(callback)

  async def _notify(self) -> None:
    for cb in list(self._subscribers):
      try:
        res = cb(self.text)
        if inspect.isawaitable(res):
          await res
      except Exception:
        logger.exception("SubtitleService: ошибка при отправке субтитра")

  async def on_phrase_started(self, text: str) -> None:
    self.text = text
    logger.debug(f"[SUBTITLE SHOW]: {text}")
    await self._notify()

  async def on_phrase_finished(self, text: str) -> None:
    # Очищаем только если текущий текст совпадает с завершённой фразой,
    # чтобы случайно не стереть уже начавшуюся следующую фразу
    if self.text == text:
      self.text = None
      logger.debug("[SUBTITLE HIDE]")
      await self._notify()

  async def on_clear(self) -> None:
    """Вызывать при skip() или stop() плеера."""
    if self.text is not None:
      self.text = None
      logger.debug("[SUBTITLE CLEAR]")
      await self._notify()
