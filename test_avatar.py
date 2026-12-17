import asyncio
import json
import time
import websockets

WS_URL = "ws://127.0.0.1:55639?n=LatencyTest"
STATE_TO = "Talking"
STATE_FROM = "Neutral"
NUM_TRIALS = 10


async def send_set(ws, state):
    msg = {
        "event": "payload", "type": "stateEvents", "id": "mini",
        "payload": {"event": "set", "state": state}
    }
    await ws.send("nodes:" + json.dumps(msg))


async def peek_state(ws):
    msg = {
        "event": "payload", "type": "stateEvents", "id": "mini",
        "payload": {"event": "peek"}
    }
    await ws.send("nodes:" + json.dumps(msg))
    # читаем, пока не придёт ответ именно на peek
    while True:
        raw = await ws.recv()
        if '"type":"stateEvents"' in raw and '"peek"' in raw:
            data = json.loads(raw.split("nodes:", 1)[1])
            return data["payload"]["state"]


async def measure_once(ws):
    # сброс в исходное
    await send_set(ws, STATE_FROM)
    await asyncio.sleep(0.1)

    # замер
    t0 = time.perf_counter()
    await send_set(ws, STATE_TO)

    while True:
        state = await peek_state(ws)
        if state == STATE_TO:
            return (time.perf_counter() - t0) * 1000  # мс


async def main():
    async with websockets.connect(WS_URL) as ws:
        await ws.recv()  # пропускаем instance-приветствие

        results = []
        for i in range(NUM_TRIALS):
            ms = await measure_once(ws)
            results.append(ms)
            print(f"Прогон {i+1}: {ms:.2f} мс")
            await asyncio.sleep(0.2)

        print(f"\nСреднее: {sum(results)/len(results):.2f} мс")
        print(f"Мин:     {min(results):.2f} мс")
        print(f"Макс:    {max(results):.2f} мс")


if __name__ == "__main__":
    asyncio.run(main())