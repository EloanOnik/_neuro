# /// script
# requires-python = ">=3.14"
# dependencies = [
#     "pynput",
#     "redis",
# ]
# ///

import sys
import time

import redis
from pynput import keyboard, mouse

DEBUG_KEYS = "--debug-keys" in sys.argv

r = redis.from_url("redis://localhost:6379", decode_responses=True)
CHANNEL = "act:control"
last_press: dict[str, float] = {}


def send(cmd: str, label: str, cooldown: float = 0.25):
    now = time.monotonic()
    if now - last_press.get(cmd, 0.0) < cooldown:
        return
    last_press[cmd] = now
    try:
        r.publish(CHANNEL, cmd)
        print(f"-> {label} ({cmd})", flush=True)
    except redis.RedisError as e:
        print(f"!! Redis недоступен: {e}", flush=True)


hotkeys = keyboard.GlobalHotKeys({
    "<home>": lambda: send("talk", "HOME -> TALK MODE"),
    "<end>": lambda: send("skip", "END -> SKIP"),
    "<page_up>": lambda: send("mute", "PG_UP -> MUTE"),
    "<page_down>": lambda: send("stop", "PG_DN -> STOP / RESUME LLM"),
    "<f8>": lambda: send("talk", "F8 -> TALK MODE"),
    "<f9>": lambda: send("skip", "F9 -> SKIP"),
    "<f10>": lambda: send("mute", "F10 -> MUTE"),
    "<f11>": lambda: send("stop", "F11 -> STOP / RESUME LLM"),
})


def on_press(key):
    vk = getattr(key, "vk", None)
    if DEBUG_KEYS:
        print(f"KEY: {key!r} vk={vk}", flush=True)
    if vk == 255:
        send("talk", "AI-КНОПКА НОУТБУКА -> TALK MODE")


def on_click(x, y, button, pressed):
    if not pressed:
        return
    if button == mouse.Button.x1:
        send("talk", "МЫШЬ НАЗАД -> TALK MODE")
    elif button == mouse.Button.x2:
        send("skip", "МЫШЬ ВПЕРЁД -> SKIP")


if __name__ == "__main__":
    print("=== ГЛОБАЛЬНЫЙ ПУЛЬТ ACT ЗАПУЩЕН ===")
    print("AI-кнопка [255] / [Home] / [F8] / [Мышь Назад] -> TALK MODE (Слушать меня)")
    print("[End] / [F9] / [Мышь Вперёд]                  -> SKIP (Прервать фразу)")
    print("[PgUp] / [F10]                               -> MUTE (Звук бота)")
    print("[PgDn] / [F11]                               -> STOP / RESUME LLM")
    print("Запуск с --debug-keys печатает vk каждой нажатой клавиши.")

    hotkeys.start()
    k_listener = keyboard.Listener(on_press=on_press)
    k_listener.start()

    try:
        with mouse.Listener(on_click=on_click) as m_listener:
            m_listener.join()
    except KeyboardInterrupt:
        print("\nПульт остановлен.")
    finally:
        hotkeys.stop()
        k_listener.stop()
