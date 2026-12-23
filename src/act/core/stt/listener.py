# act/core/stt/listener.py
import asyncio
from collections import deque
from collections.abc import Awaitable, Callable
import os
import queue
import threading
import re

from loguru import logger
import numpy as np
import onnx_asr
from scipy.signal import resample_poly
from silero_vad import VADIterator, load_silero_vad
import sounddevice as sd


os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

PromptCallback = Callable[[str], None | Awaitable[None]]

# Регулярка ловит "эм", "эээ", "ммм", "ну", "а-а" в самом конце фразы (игнорируя точки/запятые от GigaAM)
_HESITATION_RE = re.compile(
    r"(?:^|\s)(?:э+м*|м+|а+|ну|типа|короче|значит)[.,!?\s…-]*$",
    re.IGNORECASE,
)


class STTListener:

    def __init__(
        self,
        on_prompt: PromptCallback,
        mic_index: int = 19,  # 19 = встроенный микрофон WASAPI (48 кГц, 2 канала)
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

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._running = True

        logger.info("STTListener: загрузка Silero VAD и GigaAM-v3...")
        self.vad_model = load_silero_vad(onnx=True)
        self.vad_iterator = VADIterator(
            self.vad_model, threshold=0.55, min_silence_duration_ms=700
        )
        self.stt_model = onnx_asr.load_model("gigaam-v3-e2e-rnnt")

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
            device=self.mic_index,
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

            if self.native_rate != self.target_rate:
                mono = indata.mean(axis=1) if indata.ndim > 1 else indata[:, 0]
                down = self.native_rate // self.target_rate
                audio_16k = resample_poly(mono, up=1, down=down).astype(
                    np.float32
                )
            else:
                audio_16k = (
                    indata[:, 0] if indata.ndim > 1 else indata
                ).astype(np.float32)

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
        """Проверяет, заканчивается ли фраза на слово-связку ('эм', 'ээ', 'мм' и т.д.)."""
        return bool(_HESITATION_RE.search(text.strip()))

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

            # Убираем само "эм" на конце (или можно оставить, если хотите сохранить живой стиль)
            clean_part = _HESITATION_RE.sub("", text).strip()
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
