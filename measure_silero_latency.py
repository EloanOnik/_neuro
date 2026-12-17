"""
Замер задержки "TTS text -> first audio" для Silero (silero_onnx).

Запуск:
    python measure_silero_latency.py
    python measure_silero_latency.py --text "Привет, это тест." --trials 20
    python measure_silero_latency.py --split-sentences
    python measure_silero_latency.py --model-dir ./models/silero_v5_ru --speaker xenia
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import time
from pathlib import Path

import numpy as np
from num2words import num2words
from silero_onnx import SileroTTS


# ---------- Предобработка текста (та же, что в SileroEngine) ----------

def _prepare_ru_text(text: str) -> str:
    if not text:
        return ""

    def _num_repl(match: re.Match) -> str:
        raw = match.group()
        if len(raw) > 12:
            return " ".join(num2words(int(d), lang="ru") for d in raw)
        try:
            return num2words(int(raw), lang="ru")
        except Exception:
            return ""

    text = re.sub(r"\d+", _num_repl, text)
    text = re.sub(r"[^а-яА-ЯёЁ\s.,!?;:\-—]", " ", text)
    text = re.sub(r"([.,!?;:\-—])\1+", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


_SENTENCE_RE = re.compile(r"[^.!?]+[.!?]?")


def _split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_RE.findall(text) if s.strip()]


# ---------- Синтез и замер ----------

def _synthesize_sync(tts: SileroTTS, text: str, speaker: str) -> np.ndarray | None:
    result = tts.synthesize(text, speaker=speaker)
    audio = result[0] if isinstance(result, tuple) else result
    if audio is None:
        return None
    arr = np.asarray(audio, dtype=np.float32).squeeze()
    return arr if arr.size > 0 else None


async def measure_once(
    tts: SileroTTS,
    text: str,
    speaker: str,
    split_sentences: bool = False,
) -> dict:
    """
    Один замер. Возвращает dict с полями:
      - preprocess_ms: время предобработки текста
      - first_audio_ms: время от начала синтеза до первого аудио
      - total_ms: время от начала предобработки до первого аудио (end-to-end)
      - audio_seconds: длительность первого чанка аудио
      - sentences: сколько предложений было синтезировано (при split)
    """
    t0 = time.perf_counter()
    clean_text = _prepare_ru_text(text)
    t_prep = time.perf_counter()
    preprocess_ms = (t_prep - t0) * 1000

    if not re.search(r"[а-яА-ЯёЁ]", clean_text):
        return {"error": "нет русских букв после предобработки"}

    if split_sentences:
        sentences = _split_sentences(clean_text)
        if not sentences:
            return {"error": "не удалось разбить на предложения"}
        first_sentence = sentences[0]
    else:
        first_sentence = clean_text

    audio = await asyncio.to_thread(_synthesize_sync, tts, first_sentence, speaker)
    t_audio = time.perf_counter()

    if audio is None:
        return {"error": "синтез вернул пустое аудио"}

    return {
        "preprocess_ms": preprocess_ms,
        "first_audio_ms": (t_audio - t_prep) * 1000,
        "total_ms": (t_audio - t0) * 1000,
        "audio_seconds": len(audio) / 48000.0,
        "chars": len(first_sentence),
        "sentences": len(_split_sentences(clean_text)) if split_sentences else 1,
    }


async def run_benchmark(
    text: str,
    model_dir: Path,
    speaker: str,
    trials: int,
    warmup: int,
    split_sentences: bool,
    sample_rate: int,
) -> dict:
    print(f"Загрузка SileroTTS из {model_dir} ...")
    t_load = time.perf_counter()
    tts = await asyncio.to_thread(SileroTTS, model_dir=str(model_dir))
    print(f"Модель загружена за {(time.perf_counter() - t_load) * 1000:.0f} мс")

    # Прогрев: первый синтез может быть в 2-3 раза медленнее из-за ленивой инициализации ONNX
    print(f"Прогрев ({warmup} вызов)...")
    for _ in range(warmup):
        await asyncio.to_thread(_synthesize_sync, tts, "а", speaker)

    print(f"Замер: {trials} прогонов, speaker={speaker}, split={split_sentences}")
    print(f"Текст ({len(text)} симв.): {text[:80]}{'...' if len(text) > 80 else ''}\n")

    results = []
    for i in range(trials):
        r = await measure_once(tts, text, speaker, split_sentences)
        if "error" in r:
            print(f"  [{i+1:02d}] ОШИБКА: {r['error']}")
            continue
        results.append(r)
        print(
            f"  [{i+1:02d}] first_audio={r['first_audio_ms']:7.1f} мс  "
            f"prep={r['preprocess_ms']:5.1f} мс  "
            f"total={r['total_ms']:7.1f} мс  "
            f"audio={r['audio_seconds']:.2f} с  "
            f"chars={r['chars']}"
        )

    if not results:
        return {"error": "нет успешных замеров"}

    first_audio = [r["first_audio_ms"] for r in results]
    total = [r["total_ms"] for r in results]
    prep = [r["preprocess_ms"] for r in results]

    summary = {
        "trials": len(results),
        "first_audio_ms": {
            "mean": statistics.mean(first_audio),
            "median": statistics.median(first_audio),
            "min": min(first_audio),
            "max": max(first_audio),
            "stdev": statistics.stdev(first_audio) if len(first_audio) > 1 else 0.0,
        },
        "total_ms": {
            "mean": statistics.mean(total),
            "median": statistics.median(total),
            "min": min(total),
            "max": max(total),
        },
        "preprocess_ms": {
            "mean": statistics.mean(prep),
        },
        "audio_seconds_mean": statistics.mean(r["audio_seconds"] for r in results),
        "chars": results[0]["chars"],
        "split_sentences": split_sentences,
    }

    print("\n=== Итого ===")
    fa = summary["first_audio_ms"]
    print(f"first_audio: mean={fa['mean']:.1f}  median={fa['median']:.1f}  "
          f"min={fa['min']:.1f}  max={fa['max']:.1f}  stdev={fa['stdev']:.1f} мс")
    t = summary["total_ms"]
    print(f"total:       mean={t['mean']:.1f}  median={t['median']:.1f}  "
          f"min={t['min']:.1f}  max={t['max']:.1f} мс")
    print(f"preprocess:  mean={summary['preprocess_ms']['mean']:.2f} мс")
    print(f"audio:       ~{summary['audio_seconds_mean']:.2f} с")

    return summary


def main() -> None:
    p = argparse.ArgumentParser(description="Замер TTS text→first audio для Silero")
    p.add_argument(
        "--text",
        default="Привет! Это тестовый текст для замера задержки синтеза речи.",
        help="Текст для синтеза",
    )
    p.add_argument(
        "--model-dir",
        default="./models/silero_v5_ru",
        help="Путь к папке с ONNX-моделью Silero",
    )
    p.add_argument("--speaker", default="xenia", help="Голос (xenia, aidar, baya, ...)")
    p.add_argument("--trials", type=int, default=10, help="Число замеров")
    p.add_argument("--warmup", type=int, default=2, help="Число прогревочных вызовов")
    p.add_argument(
        "--split-sentences",
        action="store_true",
        help="Синтезировать только первое предложение (псевдо-стриминг)",
    )
    p.add_argument("--sample-rate", type=int, default=48000)
    p.add_argument("--json", action="store_true", help="Вывести итог в JSON")
    args = p.parse_args()

    summary = asyncio.run(
        run_benchmark(
            text=args.text,
            model_dir=Path(args.model_dir),
            speaker=args.speaker,
            trials=args.trials,
            warmup=args.warmup,
            split_sentences=args.split_sentences,
            sample_rate=args.sample_rate,
        )
    )

    if args.json and "error" not in summary:
        print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()