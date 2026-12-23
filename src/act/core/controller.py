import asyncio
from loguru import logger


class StreamController:

    def __init__(self, tts_player, stt=None):
        self.tts_player = tts_player
        self.audio_output = tts_player.output
        self.is_muted: bool = False
        self.is_stopped: bool = False
        self.current_task: asyncio.Task | None = None
        self.stt = stt
        self.brain = None  # привяжем при старте Brain
        self.talk_mode: bool = False

    def toggle_talk(self) -> bool:
        self.talk_mode = not self.talk_mode
        if self.stt is not None:
            self.stt.set_active(self.talk_mode)

        if self.talk_mode:
            logger.success(
                "TALK MODE: ВКЛЮЧЕН (слушаю создателя, чат на паузе)"
            )
            # 1. Сбрасываем старые сообщения из чата в очереди Brain
            if self.brain is not None:
                self.brain.clear_queue()
            # 2. Прерываем генерацию ответа зрителю, если она сейчас идет в Colab
            if self.current_task and not self.current_task.done():
                self.current_task.cancel()
            # 3. Мягко очищаем хвост предложений TTS (договорит текущее и замолчит)
            self.tts_player._clear_queue()
        else:
            logger.info("TALK MODE: ВЫКЛЮЧЕН (возвращаюсь к чату стрима)")

        return self.talk_mode
