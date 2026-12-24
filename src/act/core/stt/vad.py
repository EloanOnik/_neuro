"""Silero VAD ONNX без зависимости от torch.

Модель `assets/silero_vad.onnx` — та же Silero VAD, что использует пакет
`silero-vad`, но запускается напрямую через onnxruntime.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import numpy as np
import onnxruntime as ort

_DEFAULT_MODEL = Path(__file__).resolve().parent / "assets" / "silero_vad.onnx"


class SileroVADOnnx:
    """Состояful-обёртка над Silero VAD ONNX (input/state/sr)."""

    def __init__(self, model_path: str | Path | None = None):
        path = Path(
            model_path
            or os.getenv("SILERO_VAD_MODEL")
            or _DEFAULT_MODEL
        )
        if not path.is_file():
            raise FileNotFoundError(
                f"Silero VAD модель не найдена: {path}. "
                "Положите silero_vad.onnx в src/act/core/stt/assets/ "
                "или задайте SILERO_VAD_MODEL."
            )
        self.model_path = path

        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        providers = ["CPUExecutionProvider"]
        if "CPUExecutionProvider" not in ort.get_available_providers():
            providers = ort.get_available_providers()
        self.session = ort.InferenceSession(
            str(path), sess_options=opts, providers=providers
        )
        self._lock = threading.Lock()
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, 64), dtype=np.float32)
        self._last_sr = 0
        self._last_batch_size = 0

    def reset_states(self, batch_size: int = 1) -> None:
        with self._lock:
            self._state = np.zeros((2, batch_size, 128), dtype=np.float32)
            self._context = np.zeros((batch_size, 64), dtype=np.float32)
            self._last_sr = 0
            self._last_batch_size = 0

    def __call__(self, x: np.ndarray, sr: int = 16000) -> np.ndarray:
        arr = np.asarray(x, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr[None, :]
        if arr.ndim != 2:
            raise ValueError(f"Ожидался 1D/2D аудио-чанк, получено {arr.shape}")
        if sr not in (8000, 16000):
            raise ValueError(f"Silero VAD: неподдерживаемая частота {sr}")

        num_samples = 512 if sr == 16000 else 256
        context_size = 64 if sr == 16000 else 32
        if arr.shape[1] != num_samples:
            raise ValueError(
                f"Silero VAD: нужно {num_samples} сэмплов на чанк, "
                f"получено {arr.shape[1]}"
            )

        batch_size = arr.shape[0]
        with self._lock:
            if (self._last_sr and self._last_sr != sr) or (
                self._last_batch_size and self._last_batch_size != batch_size
            ):
                self._state = np.zeros((2, batch_size, 128), dtype=np.float32)
                self._context = np.zeros(
                    (batch_size, context_size), dtype=np.float32
                )
                self._last_sr = 0
                self._last_batch_size = 0

            if self._context.shape != (batch_size, context_size):
                self._context = np.zeros(
                    (batch_size, context_size), dtype=np.float32
                )

            combined = np.concatenate([self._context, arr], axis=1)
            ort_inputs = {
                "input": combined,
                "state": self._state,
                "sr": np.array(sr, dtype=np.int64),
            }
            out, state = self.session.run(None, ort_inputs)
            self._state = state.astype(np.float32, copy=False)
            self._context = combined[:, -context_size:].astype(
                np.float32, copy=False
            )
            self._last_sr = sr
            self._last_batch_size = batch_size

        return np.asarray(out, dtype=np.float32)


class VADIterator:
    """Потоковый детектор речи, порт логики Silero `VADIterator` без torch."""

    def __init__(
        self,
        model: SileroVADOnnx,
        threshold: float = 0.5,
        sampling_rate: int = 16000,
        min_silence_duration_ms: int = 100,
        speech_pad_ms: int = 30,
        neg_threshold: float | None = None,
    ):
        self.model = model
        self.threshold = threshold
        if neg_threshold is None:
            neg_threshold = max(threshold - 0.15, 0.01)
        self.neg_threshold = neg_threshold
        self.sampling_rate = sampling_rate
        if sampling_rate not in (8000, 16000):
            raise ValueError(
                "VADIterator поддерживает только 8000 и 16000 Гц"
            )
        self.min_silence_samples = sampling_rate * min_silence_duration_ms / 1000
        self.speech_pad_samples = sampling_rate * speech_pad_ms / 1000
        self._reset_fields()

    def _reset_fields(self) -> None:
        self.triggered = False
        self.temp_end = 0
        self.current_sample = 0
        self.last_speech_end = 0

    def reset_states(self) -> None:
        self.model.reset_states()
        self._reset_fields()

    def __call__(
        self,
        x: np.ndarray,
        return_seconds: bool = False,
        time_resolution: int = 1,
    ) -> dict | None:
        audio = np.asarray(x, dtype=np.float32)
        if audio.ndim == 2 and audio.shape[0] == 1:
            audio = audio[0]
        if audio.ndim != 1:
            raise ValueError(f"Ожидался 1D аудио-чанк, получено {audio.shape}")

        window_size_samples = len(audio)
        self.current_sample += window_size_samples
        speech_prob = float(
            self.model(audio, self.sampling_rate).reshape(-1)[0]
        )

        if speech_prob >= self.threshold and self.temp_end:
            self.temp_end = 0

        if speech_prob >= self.threshold and not self.triggered:
            self.triggered = True
            speech_start = max(
                self.last_speech_end,
                self.current_sample
                - self.speech_pad_samples
                - window_size_samples,
            )
            if return_seconds:
                return {
                    "start": round(
                        speech_start / self.sampling_rate, time_resolution
                    )
                }
            return {"start": int(speech_start)}

        if speech_prob < self.neg_threshold and self.triggered:
            if not self.temp_end:
                self.temp_end = self.current_sample
            if (
                self.current_sample - self.temp_end
                < self.min_silence_samples
            ):
                return None
            speech_end = (
                self.temp_end
                + self.speech_pad_samples
                - window_size_samples
            )
            self.temp_end = 0
            self.triggered = False
            self.last_speech_end = speech_end
            if return_seconds:
                return {
                    "end": round(speech_end / self.sampling_rate, time_resolution)
                }
            return {"end": int(speech_end)}

        return None
