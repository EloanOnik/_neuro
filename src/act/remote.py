import msvcrt
import redis

def main() -> None:
    r = redis.from_url("redis://localhost:6379", decode_responses=True)
    channel = "act:control"

    print("=== ПУЛЬТ ACT ===")
    print("[S] Skip  |  [M] Mute  |  [Q] Stop")

    while True:
        key = msvcrt.getch().decode("utf-8", errors="ignore").lower()
        if key == "s" or key == "ы":
            r.publish(channel, "skip")
            print("-> SKIP")
        elif key == "m" or key == "ь":
            r.publish(channel, "mute")
            print("-> MUTE")
        elif key == "q" or key == "й":
            r.publish(channel, "stop")
            print("-> STOP")
            break

if __name__ == "__main__":
    main()