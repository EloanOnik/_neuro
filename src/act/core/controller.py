import asyncio
from loguru import logger

class StreamController:
    def __init__(self, audio_output):
        self.audio_output = audio_output
        self.is_muted: bool = False
        self.stop_event = asyncio.Event()
        self.current_task: asyncio.Task | None = None

    def toggle_mute(self) -> bool:
        self.is_muted = not self.is_muted
        self.audio_output.set_volume(0.0 if self.is_muted else 1.0)
        logger.warning("MUTE: {}", "ВКЛЮЧЕН" if self.is_muted else "ВЫКЛЮЧЕН")
        return self.is_muted

    def skip(self) -> None:
        logger.warning("SKIP: прерываю текущую фразу")
        if self.current_task and not self.current_task.done():
            self.current_task.cancel()
        self.audio_output.abort()

    def stop(self) -> None:
        logger.warning("STOP: завершаю пайплайн")
        self.skip()
        self.stop_event.set()