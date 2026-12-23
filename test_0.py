# /// script
# requires-python = ">=3.14"
# dependencies = [
#     "pynput",
#     "redis",
# ]
# ///

import time
from pynput import keyboard, mouse
import redis

r = redis.from_url("redis://localhost:6379", decode_responses=True)
CHANNEL = "act:control"
last_press: dict[str, float] = {}


def send(cmd: str, label: str, cooldown: float = 0.25):
    now = time.monotonic()
    if now - last_press.get(cmd, 0.0) < cooldown:
        return
    last_press[cmd] = now
    r.publish(CHANNEL, cmd)
    print(f"-> {label} ({cmd})")


hotkeys = keyboard.GlobalHotKeys({
    "<home>": lambda: send("talk", "HOME -> TALK MODE"),
    "<end>": lambda: send("skip", "END -> SKIP"),
    "<page_up>": lambda: send("mute", "PG_UP -> MUTE"),
    "<page_down>": lambda: send("stop", "PG_DN -> STOP / RESUME LLM"),
})


def on_press(key):
    if getattr(key, "vk", None) == 255:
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
    print("AI-кнопка [255] / [Home] / [Мышь Назад] -> TALK MODE (Слушать меня)")
    print("[End] / [Мышь Вперёд]                   -> SKIP (Прервать фразу)")
    print("[PgUp]                                  -> MUTE (Звук бота)")
    print("[PgDn]                                  -> STOP / RESUME LLM")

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
