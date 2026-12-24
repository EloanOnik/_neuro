import msvcrt
import threading
import time

import redis

try:
    from pynput import keyboard
except Exception as _pynput_error:  # pragma: no cover - зависит от окружения
    keyboard = None
    _PYNPUT_ERROR = _pynput_error
else:
    _PYNPUT_ERROR = None


def main() -> None:
    r = redis.from_url("redis://localhost:6379", decode_responses=True)
    channel = "act:control"
    lock = threading.Lock()
    last_press: dict[str, float] = {}

    print("=== ПУЛЬТ ACT ===")
    print("[L] Listen (Слушать меня)  |  [S] Skip  |  [M] Mute  |  [Q]"
          " Stop/Resume LLM")
    print("Глобально (из любого окна): [Home] / [AI-кнопка 255] -> Talk mode,"
          " [End] -> Skip, [PgUp] -> Mute, [PgDn] -> Stop/Resume")
    print("[Ctrl+C] в этом терминале — выход")
    print(flush=True)

    def publish(cmd: str, label: str, cooldown: float = 0.25) -> None:
        now = time.monotonic()
        with lock:
            if now - last_press.get(cmd, 0.0) < cooldown:
                return
            last_press[cmd] = now
            try:
                r.publish(channel, cmd)
                print(f"-> {label}", flush=True)
            except redis.RedisError as e:
                print(f"!! Redis недоступен: {e}", flush=True)

    hotkeys = None
    k_listener = None
    if keyboard is not None:
        hotkeys = keyboard.GlobalHotKeys({
            "<home>": lambda: publish("talk", "HOME -> TALK MODE"),
            "<end>": lambda: publish("skip", "END -> SKIP"),
            "<page_up>": lambda: publish("mute", "PG_UP -> MUTE"),
            "<page_down>": lambda: publish("stop", "PG_DN -> STOP / RESUME LLM"),
        })

        def _key_vk(key):
            vk = getattr(key, "vk", None)
            if vk is not None:
                return vk
            return getattr(getattr(key, "value", None), "vk", None)

        def on_press(key):
            if _key_vk(key) == 255:
                publish("talk", "AI-КНОПКА -> TALK MODE")

        hotkeys.start()
        k_listener = keyboard.Listener(on_press=on_press)
        k_listener.start()
    else:
        print(f"!! Глобальные клавиши недоступны: {_PYNPUT_ERROR}", flush=True)
        print("   Установите зависимости: uv sync", flush=True)

    try:
        while True:
            try:
                key = msvcrt.getwch()
            except KeyboardInterrupt:
                break

            # Ctrl+C и Esc в консоли Windows могут приходить как символы
            if key in ("\x03", "\x1b"):
                break
            # Спецклавиши (стрелки и т.п.) приходят двумя символами — пропускаем
            if key in ("\x00", "\xe0"):
                msvcrt.getwch()
                continue

            key = key.lower()
            if key in ("l", "д"):
                publish("talk", "TALK MODE (Переключение прослушки микрофона)")
            elif key in ("s", "ы"):
                publish("skip", "SKIP")
            elif key in ("m", "ь"):
                publish("mute", "MUTE")
            elif key in ("q", "й"):
                publish("stop", "STOP / RESUME")
    finally:
        if hotkeys is not None:
            hotkeys.stop()
        if k_listener is not None:
            k_listener.stop()
        try:
            r.close()
        except Exception:
            pass
        print("\nВыход из пульта.", flush=True)
