import asyncio
from loguru import logger


class StreamController:
    def __init__(self, tts_player):
        self.tts_player = tts_player
        self.audio_output = tts_player.output
        self.is_muted: bool = False
        self.is_stopped: bool = False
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
        self.tts_player.skip()

    def toggle_stop(self) -> bool:
        self.is_stopped = not self.is_stopped
        if self.is_stopped:
            logger.warning("STOP: поток сообщений в LLM ОСТАНОВЛЕН")
            self.skip()
        else:
            logger.warning("STOP: поток сообщений в LLM ВОЗОБНОВЛЁН")
        return self.is_stopped