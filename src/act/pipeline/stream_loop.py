import asyncio
from pathlib import Path
import queue

from act.adapters.avatar_ws import AvatarClient
from act.adapters.chat.twitch import TwitchChat
from act.adapters.redis_control import listen_control_commands
from act.core.audio.output import AudioOutput
from act.core.controller import StreamController
from act.core.setup_loguru import logger
from act.core.stt.listener import STTListener
from act.core.tools.executor import Executor
from act.core.tts.config import TTSConfig
from act.core.tts.factory import build_engine
from act.filter.filter_twitch_chat import FilterTwitchChat
from act.services.brain import Brain
from act.services.subtitles import SubtitleService
from act.services.tts_player import TTSPlayer


class StreamLoop:

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.tts = None
        self.brain = None
        self.chat = None
        self.controller = None
        self.control_task = None
        self.avatar = None
        self.chat_filter = FilterTwitchChat()
        self.subtitles = None
        self.stt = None

    async def stop(self):
        logger.info("stop: останавливаю сервисы")

        if self.control_task is not None:
            self.control_task.cancel()

        try:
            if self.brain is not None:
                try:
                    await self.brain.stop()
                    logger.info("Brain: остановлен")
                except Exception:
                    logger.exception("Brain: ошибка при остановке")

            if self.tts is not None:
                try:
                    await self.tts.stop()
                    logger.info("TTS: остановлен")
                except Exception:
                    logger.exception("TTS: ошибка при остановке")

            if self.subtitles is not None:
                await self.subtitles.on_clear()

            if self.chat is not None:
                try:
                    self.chat.stop()
                    logger.info("TwitchChat: остановлен")
                except Exception:
                    logger.exception("TwitchChat: ошибка при остановке")

            # ИСПРАВЛЕНО: останавливаем self.stt, а не self.chat
            if self.stt is not None:
                try:
                    self.stt.stop()
                    logger.info("STT: остановлен")
                except Exception:
                    logger.exception("STT: ошибка при остановке")

            if self.avatar is not None:
                try:
                    await self.avatar.stop()
                except Exception:
                    logger.exception("AvatarClient: ошибка при остановке")

            logger.info("stop завершён")
        finally:
            if self.control_task is not None:
                try:
                    await asyncio.wait_for(self.control_task, timeout=3.0)
                except (asyncio.CancelledError, TimeoutError):
                    pass
                except Exception as exc:
                    logger.warning("Redis-пульт: {}", exc)

    def _on_creator_prompt(self, text: str) -> None:
        """Коллбэк от STT: сразу отправляет ваш голос в Brain с пометкой creator."""
        if self.brain is None:
            return
        try:
            self.brain.enqueue(
                user="Создатель",  # или ваш ник стримера
                text=text,
                meta={"source": "creator", "priority": True},
            )
        except Exception:
            logger.exception("Не удалось отправить промпт STT в Brain")

    async def run(self):
        while True:
            try:
                raw = await asyncio.to_thread(
                    self.chat.message_queue.get, True, 2
                )
            except queue.Empty:
                continue

            # Если на пульте включен режим диалога с вами ([L]), сообщения Twitch не пускаем в Brain
            if getattr(self.controller, "talk_mode", False):
                continue

            msg = self.chat_filter.filter_one(raw)
            if msg is None:
                logger.debug(f"Пропущено невалидное сообщение: {raw!r}")
                continue

            logger.debug(f"Сообщение от {msg.user}: {msg.text!r}")

            try:
                self.brain.enqueue(
                    user=msg.user, text=msg.text, meta={"source": "twitch"}
                )
            except Exception:
                logger.exception(
                    f"Не удалось обработать сообщение от {msg.user}"
                )

    async def start(self):
        self.cfg = TTSConfig.load(self.project_root / "config" / "tts.yaml")
        self.output = AudioOutput(
            target_sr=self.cfg.audio.get("target_sr", 48000),
            target_ch=self.cfg.audio.get("target_ch", 2),
            device_index=self.cfg.audio.get("device_index"),
        )
        engine = build_engine(self.cfg)
        self.subtitles = SubtitleService()
        self.tts = TTSPlayer(
            engine=engine,
            output=self.output,
            on_phrase_started=self.subtitles.on_phrase_started,
            on_phrase_finished=self.subtitles.on_phrase_finished,
            on_clear=self.subtitles.on_clear,
        )
        await self.tts.start()
        logger.info(f"TTSPlayer запущен (engine={engine.name})")

        # Создаём STT до StreamController, чтобы пульт мог переключать self.stt.set_active()
        self.stt = STTListener(on_prompt=self._on_creator_prompt)
        loop = asyncio.get_running_loop()
        await asyncio.to_thread(self.stt.start, loop)

        # Передаём stt в StreamController (чтобы команда "talk" с пульта включала/выключала микрофон)
        self.controller = StreamController(self.tts, stt=self.stt)
        self.control_task = asyncio.create_task(
            listen_control_commands(self.controller)
        )

        self.avatar = AvatarClient()
        await self.avatar.start()
        self.executor = Executor(self.avatar)

        self.brain = Brain(
            tts_player=self.tts,
            controller=self.controller,
            executor=self.executor,
        )
        await self.brain.start()
        logger.info("Brain запущен")

        self.chat = TwitchChat()
        self.chat.start()
        logger.info("TwitchChat подключён, слушаю")

        self.chat_filter = FilterTwitchChat(banned_words=[])
