import asyncio
import queue
import threading
from collections.abc import AsyncIterator
from ctypes import POINTER, cast
from math import gcd

import comtypes
import numpy as np
import sounddevice as sd
from comtypes import CLSCTX_ALL
from loguru import logger
from pycaw.pycaw import DEVICE_STATE, AudioUtilities, EDataFlow, IAudioEndpointVolume
from scipy.signal import resample_poly


class _AudioWriter:
    """Отдельный поток: держит OutputStream и пишет в него из очереди."""

    def __init__(self, owner: AudioOutput, device_index: int, samplerate: int, channels: int):
        self._queue: queue.Queue[np.ndarray | None] = queue.Queue()
        self._device = device_index
        self._samplerate = samplerate
        self._channels = channels
        self._stream: sd.OutputStream | None = None
        self._aborted = threading.Event()
        self._done = threading.Event()
        self._exc: BaseException | None = None
        self._owner = owner
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="AudioWriter"
        )

    def start(self) -> None:
        self._thread.start()

    def _run(self) -> None:
        try:
            with sd.OutputStream(
                samplerate=self._samplerate,
                channels=self._channels,
                dtype="float32",
                device=self._device,
            ) as out:
                self._stream = out
                while not self._aborted.is_set():
                    chunk = self._queue.get()
                    if chunk is None or self._aborted.is_set():
                        break
                    if self._owner.muted:
                        chunk = np.zeros_like(chunk)
                    out.write(chunk)
        except sd.PortAudioError:
            # Возникает при синхронном out.abort() во время out.write() — это штатно
            if not self._aborted.is_set():
                raise
        except BaseException as e:
            self._exc = e
        finally:
            self._stream = None
            self._done.set()

    def write(self, chunk: np.ndarray) -> None:
        if self._aborted.is_set():
            return
        if self._exc is not None:
            raise self._exc
        self._queue.put(chunk)

    @property
    def is_aborted(self) -> bool:
        return self._aborted.is_set()
    
    def abort(self) -> None:
        """Синхронно обрывает стрим и очищает очередь."""
        if self._aborted.is_set():
            return
        self._aborted.set()
        
        # Очищаем очередь и разблокируем self._queue.get()
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        self._queue.put(None)

        # Мгновенно сбрасываем буфер PortAudio/WASAPI
        stream = self._stream
        if stream is not None:
            try:
                stream.abort()
            except Exception as e:
                logger.debug("Ошибка при stream.abort(): %s", e)

    async def finish(self) -> None:
        self._queue.put(None)
        await asyncio.to_thread(self._done.wait)
        if self._exc is not None and not self._aborted.is_set():
            raise self._exc


class AudioOutput:
    """Приводит аудио-чанки любого движка к формату VB-Cable и пишет в него."""

    def __init__(
        self,
        target_sr: int = 48000,
        target_ch: int = 2,
        device_index: int | None = None,
    ):
        self.target_sr = target_sr
        self.target_ch = target_ch
        self.device_index = device_index
        self.muted: bool = False
        self._active_writer: _AudioWriter | None = None
        self._volume_ctrl: POINTER(IAudioEndpointVolume) | None = None

    def find_vbcable_devices(self) -> bool:
        self.device_index = None
        self._volume_ctrl = None
        for i, dev in enumerate(sd.query_devices()):
            hostapi = sd.query_hostapis(dev["hostapi"])["name"]
            if (
                "HI-FI CABLE INPUT" in dev["name"].upper()
                and hostapi == "Windows WASAPI"
                and dev["max_output_channels"] >= self.target_ch
            ):
                self.device_index = i
                self.target_sr = int(dev["default_samplerate"])
                self._bind_volume_control(dev["name"])
                logger.info("AudioOutput: VB-Cable найден: ID %d (%d Hz)", i, self.target_sr)
                return True
        logger.warning("AudioOutput: подходящее устройство VB-Cable не найдено")
        return False

    def _bind_volume_control(self, sd_device_name: str) -> None:
        try:
            comtypes.CoInitialize()
            devices = AudioUtilities.GetAllDevices(
                data_flow=EDataFlow.eRender.value,
                device_state=DEVICE_STATE.ACTIVE.value,
            )
            for device in devices:
                if device.FriendlyName and device.FriendlyName.upper() == sd_device_name.upper():
                    interface = device._dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                    self._volume_ctrl = cast(interface, POINTER(IAudioEndpointVolume))
                    return
        except Exception as e:
            logger.error("Не удалось привязать IAudioEndpointVolume: %s", e)

    def set_volume(self, volume: float) -> None:
        """0.0..1.0. Синхронный. Немедленно применяется к устройству."""
        self.muted = float(volume) <= 0.0
        volume = max(0.0, min(1.0, float(volume)))
        if self._volume_ctrl is None and self.device_index is not None:
            self._bind_volume_control(sd.query_devices(self.device_index)["name"])

        if self._volume_ctrl is not None:
            try:
                # Используем Scalar, чтобы поддерживать любые значения 0.0..1.0 (включая 0.0 для pause)
                self._volume_ctrl.SetMasterVolumeLevelScalar(volume, None)
                # На случай, если устройство было системно замьючено пользователем
                if volume > 0 and self._volume_ctrl.GetMute():
                    self._volume_ctrl.SetMute(0, None)
            except Exception as e:
                logger.error("Ошибка при set_volume(%s): %s", volume, e)

    def abort(self) -> None:
        """Синхронный. Дропает буфер и останавливает воспроизведение. Идемпотентен."""
        writer = self._active_writer
        if writer is not None:
            try:
                writer.abort()
            except Exception as e:
                logger.debug("Исключение в AudioOutput.abort(): %s", e)

    async def play(self, chunks: AsyncIterator[tuple[np.ndarray, int]]) -> None:
        if self.device_index is None:
            raise RuntimeError("AudioOutput: device_index не задан")

        writer = _AudioWriter(self, self.device_index, self.target_sr, self.target_ch)
        self._active_writer = writer
        writer.start()

        stream_failed = False
        try:
            async for audio, sr in chunks:
                if writer.is_aborted:
                    break
                if audio is None or len(audio) == 0:
                    continue

                audio = np.asarray(audio, dtype=np.float32).reshape(-1)

                if sr != self.target_sr:
                    g = gcd(sr, self.target_sr)
                    audio = resample_poly(audio, self.target_sr // g, sr // g)

                if self.target_ch == 2 and audio.ndim == 1:
                    audio = np.column_stack((audio, audio))
                elif self.target_ch == 1 and audio.ndim == 2:
                    audio = audio.mean(axis=1)

                writer.write(audio.astype(np.float32, copy=False))
        except BaseException:
            stream_failed = True
            raise
        finally:
            try:
                await writer.finish()
            except BaseException:
                if not stream_failed:
                    raise
            finally:
                if self._active_writer is writer:
                    self._active_writer = None
