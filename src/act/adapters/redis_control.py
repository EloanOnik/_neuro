import asyncio
import redis.asyncio as redis
from loguru import logger

async def listen_control_commands(
    controller,
    redis_url: str = "redis://localhost:6379",
    channel: str = "act:control",
) -> None:
    client = redis.from_url(redis_url, decode_responses=True)
    pubsub = client.pubsub()
    await pubsub.subscribe(channel)
    logger.info("Redis-пульт подключен (канал: {})", channel)

    try:
        async for message in pubsub.listen():
            if controller.stop_event.is_set():
                break
            if message["type"] != "message":
                continue

            cmd = message["data"].strip().lower()
            if cmd == "skip":
                controller.skip()
            elif cmd == "mute":
                controller.toggle_mute()
            elif cmd == "stop":
                controller.stop()
                break
    except asyncio.CancelledError:
        pass
    finally:
        await pubsub.unsubscribe(channel)
        await client.aclose()