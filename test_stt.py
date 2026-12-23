# /// script
# requires-python = ">=3.14"
# dependencies = [
#     "silero-vad",
#     "onnxruntime",
#     "onnx-asr",
#     "sounddevice",
#     "numpy",
#     "scipy",
# ]
# ///

from collections import deque
import os
import queue
import threading

os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

import numpy as np
import onnx_asr
from scipy.signal import resample_poly
from silero_vad import VADIterator, load_silero_vad
import sounddevice as sd

MIC_INDEX = 19  # 19 = встроенный микрофон WASAPI (48 кГц, 2 канала)
NATIVE_RATE = 48000
TARGET_RATE = 16000
NATIVE_CHUNK = 1536  # 32 мс

vad_model = load_silero_vad(onnx=True)
vad_iterator = VADIterator(
    vad_model,
    threshold=0.55,
    min_silence_duration_ms=700,  # Комфортная пауза, чтобы не перебивала
)

print("Загружаю GigaAM-v3 (максимальное качество + пунктуация)...")
stt_model = onnx_asr.load_model("gigaam-v3-e2e-rnnt")

raw_audio_queue = queue.Queue()
phrase_queue = queue.Queue()

# Глобальный флаг: ставьте True, пока говорит TTS стримерши (если нужно)
is_bot_speaking = False

def audio_callback(indata, frames, time, status):
    if not is_bot_speaking:
        raw_audio_queue.put(indata.copy())

def vad_worker():
    pre_buffer = deque(maxlen=15)  # ~480 мс запаса до начала фразы
    audio_buffer = []
    is_speaking = False

    while True:
        indata = raw_audio_queue.get()

        mono_48k = indata.mean(axis=1) if indata.ndim > 1 else indata[:, 0]
        audio_16k = resample_poly(mono_48k, up=1, down=3).astype(np.float32)

        speech_dict = vad_iterator(audio_16k, return_seconds=False)

        if speech_dict:
            if "start" in speech_dict:
                is_speaking = True
                audio_buffer = list(pre_buffer)
                pre_buffer.clear()
            elif "end" in speech_dict and is_speaking:
                is_speaking = False
                full_audio = np.concatenate(audio_buffer)
                if len(full_audio) > int(TARGET_RATE * 0.4):
                    phrase_queue.put(full_audio)
                audio_buffer = []
                vad_iterator.reset_states()

        if is_speaking:
            audio_buffer.append(audio_16k)
        else:
            pre_buffer.append(audio_16k)

def stt_worker():
    while True:
        full_audio = phrase_queue.get()
        text = stt_model.recognize(full_audio, sample_rate=TARGET_RATE).strip()
        if text:
            print(f"Промпт для стримерши: {text}")
            # ТУТ ПЕРЕДАЁМ `text` В ВАШУ LLM

threading.Thread(target=vad_worker, daemon=True).start()
threading.Thread(target=stt_worker, daemon=True).start()

print("Готов к стриму! Слушаю микрофон...")
with sd.InputStream(
    device=MIC_INDEX,
    samplerate=NATIVE_RATE,
    channels=2,
    dtype="float32",
    blocksize=NATIVE_CHUNK,
    callback=audio_callback,
):
    while True:
        sd.sleep(100)
