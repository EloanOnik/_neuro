# act/core/stt/listener.py
import asyncio
import os
import queue
import re
import threading
from collections import deque
from collections.abc import Awaitable, Callable
from math import gcd

import numpy as np
import onnx_asr
import sounddevice as sd
from loguru import logger
from scipy.signal import resample_poly

from act.core.stt.vad import SileroVADOnnx, VADIterator

os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

PromptCallback = Callable[[str], None | Awaitable[None]]

# Слова-связки в конце фразы. Знаки препинания сюда не входят:
# они отрезаются перед проверкой отдельно (GigaAM ставит точки/запятые).
_HESITATION_WORD_RE = re.compile(
    r"(?:^|\s)(?:"
    r"э+(?:[-–—]?э+)*м*"
    r"|м+(?:[-–—]?м+)*"
    r"|а+(?:[-–—]?а+)*"
    r"|ну|типа|короче|значит"
    r")$",
    re.IGNORECASE,
)
_TRAILING_PUNCT = ".,!?…"


def _strip_trailing_punct(text: str) -> str:
    return text.strip().rstrip(_TRAILING_PUNCT).rstrip()


def is_hesitation(text: str) -> bool:
    """Заключается ли фраза на слове-связке вроде «эм» / «э-э» / «ну»."""
    core = _strip_trailing_punct(text)
    return bool(_HESITATION_WORD_RE.search(core))


def strip_hesitation(text: str) -> str:
    """Убирает слово-связку в конце фразы (вместе с хвостовой пунктуацией)."""
    stripped = text.strip()
    core = _strip_trailing_punct(stripped)
    match = _HESITATION_WORD_RE.search(core)
    if not match:
        return stripped
    return stripped[: match.start()].rstrip()


class STTListener:

    def __init__(
        self,
        on_prompt: PromptCallback,
        mic_index: int | None = None,  # None = автопоиск WASAPI-микрофона
        native_rate: int = 48000,
        channels: int = 2,
    ):
        self.on_prompt = on_prompt
        self.mic_index = mic_index
        self.native_rate = native_rate
        self.target_rate = 16000
        self.channels = channels

        self.muted = True  # По умолчанию выключен, пока не нажмёте [L] на пульте
        self._running = False
        self._raw_queue: queue.Queue[np.ndarray] = queue.Queue()
        self._phrase_queue: queue.Queue[np.ndarray] = queue.Queue()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stream: sd.InputStream | None = None

    def _resolve_mic(self) -> int:
        """Находит входной микрофон, если mic_index не задан или указывает на выход."""
        devices = sd.query_devices()
        if self.mic_index is not None:
            try:
                dev = devices[self.mic_index]
                if dev["max_input_channels"] > 0:
                    self.channels = min(self.channels, int(dev["max_input_channels"]))
                    return self.mic_index
            except (IndexError, TypeError):
                pass
            logger.warning(
                "STTListener: устройство {} не является входом, ищу микрофон",
                self.mic_index,
            )

        best: int | None = None
        default_input = sd.default.device[0]
        if isinstance(default_input, int) and default_input >= 0:
            try:
                if devices[default_input]["max_input_channels"] > 0:
                    best = default_input
            except (IndexError, TypeError):
                pass
        if best is None:
            for i, dev in enumerate(devices):
                if dev["max_input_channels"] > 0:
                    best = i
                    break
        if best is None:
            raise RuntimeError("STTListener: не найден входной аудиомикрофон")

        self.mic_index = best
        dev = devices[best]
        self.channels = min(self.channels, int(dev["max_input_channels"]))
        self.native_rate = int(dev["default_samplerate"])
        logger.info(
            "STTListener: выбран микрофон ID {} ({} Hz, {} ch)",
            best,
            self.native_rate,
            self.channels,
        )
        return best

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._running = True

        logger.info("STTListener: загрузка Silero VAD и GigaAM-v3...")
        self.vad_model = SileroVADOnnx()
        self.vad_iterator = VADIterator(
            self.vad_model, threshold=0.55, min_silence_duration_ms=700
        )
        self.stt_model = onnx_asr.load_model("gigaam-v3-e2e-rnnt")

        mic_index = self._resolve_mic()

        threading.Thread(
            target=self._vad_worker, daemon=True, name="STT-VAD"
        ).start()
        threading.Thread(
            target=self._stt_worker, daemon=True, name="STT-Worker"
        ).start()

        chunk_size = int(
            512 * (self.native_rate / self.target_rate)
        )  # 1536 для 48 кГц
        self._stream = sd.InputStream(
            device=mic_index,
            samplerate=self.native_rate,
            channels=self.channels,
            dtype="float32",
            blocksize=chunk_size,
            callback=self._audio_callback,
        )
        self._stream.start()
        logger.success(
            f"STTListener: готов (device={self.mic_index}, режим ожидания"
            " пульта)"
        )

    def stop(self) -> None:
        self._running = False
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def set_active(self, active: bool) -> None:
        """Включает или выключает прослушивание микрофона по команде с пульта."""
        self.muted = not active
        if not active:
            while not self._raw_queue.empty():
                try:
                    self._raw_queue.get_nowait()
                except queue.Empty:
                    break
            if hasattr(self, "vad_iterator"):
                self.vad_iterator.reset_states()

    def _emit_prompt(self, text: str) -> None:
        if self._loop is None:
            return

        def _schedule():
            res = self.on_prompt(text)
            if asyncio.iscoroutine(res):
                asyncio.create_task(res)

        self._loop.call_soon_threadsafe(_schedule)

    def _audio_callback(self, indata, frames, time, status) -> None:
        if self._running and not self.muted:
            self._raw_queue.put(indata.copy())

    def _vad_worker(self) -> None:
        pre_buffer = deque(maxlen=15)
        audio_buffer: list[np.ndarray] = []
        is_speaking = False

        while self._running:
            indata = self._raw_queue.get()
            if self.muted:
                is_speaking = False
                audio_buffer.clear()
                pre_buffer.clear()
                continue

            mono = indata.mean(axis=1) if indata.ndim > 1 else indata
            if self.native_rate != self.target_rate:
                g = gcd(self.native_rate, self.target_rate)
                audio_16k = resample_poly(
                    mono,
                    up=self.target_rate // g,
                    down=self.native_rate // g,
                ).astype(np.float32)
            else:
                audio_16k = mono.astype(np.float32)

            speech_dict = self.vad_iterator(audio_16k, return_seconds=False)

            if speech_dict:
                if "start" in speech_dict:
                    is_speaking = True
                    audio_buffer = list(pre_buffer)
                    pre_buffer.clear()
                elif "end" in speech_dict and is_speaking:
                    is_speaking = False
                    full_audio = np.concatenate(audio_buffer)
                    if len(full_audio) > int(self.target_rate * 0.4):
                        self._phrase_queue.put(full_audio)
                    audio_buffer = []
                    self.vad_iterator.reset_states()

            if is_speaking:
                audio_buffer.append(audio_16k)
            else:
                pre_buffer.append(audio_16k)

    def _is_hesitation(self, text: str) -> bool:
        """Проверяет, заканчивается ли фраза на слово-связку ('эм', 'э-э' и т.д.)."""
        return is_hesitation(text)

    def _stt_worker(self) -> None:
        pending_parts: list[str] = []

        while self._running:
            full_audio = self._phrase_queue.get()

            # Если вы выключили режим диалога кнопкой, сбрасываем незаконченную фразу
            if self.muted:
                pending_parts.clear()
                continue

            text = self.stt_model.recognize(
                full_audio, sample_rate=self.target_rate
            ).strip()
            if not text:
                continue

            clean_part = strip_hesitation(text)
            if clean_part:
                pending_parts.append(clean_part)

            if self._is_hesitation(text):
                logger.debug(
                    f"STT: пауза на слове-связке ({text!r}), жду продолжения..."
                )
                continue

            # Фраза закончена (нет "эм" на конце) — склеиваем всё накопленное и шлём в LLM!
            final_prompt = " ".join(pending_parts).strip()
            pending_parts.clear()

            if final_prompt:
                logger.info(f"STT -> полный промпт: {final_prompt!r}")
                self._emit_prompt(final_prompt)
