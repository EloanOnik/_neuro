import msvcrt
import redis


def main() -> None:
    r = redis.from_url("redis://localhost:6379", decode_responses=True)
    channel = "act:control"

    print("=== ПУЛЬТ ACT ===")
    print(
        "[L] Listen (Слушать меня)  |  [S] Skip  |  [M] Mute  |  [Q]"
        " Stop/Resume LLM  |  [Ctrl+C] Выход"
    )

    while True:
        key = msvcrt.getch().decode("utf-8", errors="ignore").lower()
        if key in ("l", "д"):
            r.publish(channel, "talk")
            print("-> TALK MODE (Переключение прослушки микрофона)")
        elif key in ("s", "ы"):
            r.publish(channel, "skip")
            print("-> SKIP")
        elif key in ("m", "ь"):
            r.publish(channel, "mute")
            print("-> MUTE")
        elif key in ("q", "й"):
            r.publish(channel, "stop")
            print("-> STOP / RESUME")
