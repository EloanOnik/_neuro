import asyncio

import redis.asyncio as redis
from loguru import logger


async def listen_control_commands(
    controller,
    redis_url: str = "redis://localhost:6379",
    channel: str = "act:control",
    retry_delay: float = 3.0,
) -> None:
    """Слушает команды пульта с переподключением при обрыве Redis."""
    while True:
        client = redis.from_url(redis_url, decode_responses=True)
        pubsub = client.pubsub()
        try:
            await pubsub.subscribe(channel)
            logger.info("Redis-пульт подключен (канал: {})", channel)

            async for message in pubsub.listen():
                if message["type"] != "message":
                    continue

                cmd = message["data"].strip().lower()
                try:
                    if cmd == "skip":
                        controller.skip()
                    elif cmd == "mute":
                        controller.toggle_mute()
                    elif cmd == "stop":
                        controller.toggle_stop()
                    elif cmd == "talk":
                        controller.toggle_talk()
                except Exception:
                    logger.exception("Redis-пульт: ошибка команды {!r}", cmd)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning(
                "Redis-пульт недоступен ({}), переподключение через {} с",
                exc,
                retry_delay,
            )
            try:
                await asyncio.sleep(retry_delay)
            except asyncio.CancelledError:
                break
        finally:
            try:
                await pubsub.unsubscribe(channel)
            except Exception:
                pass
            try:
                await pubsub.aclose()
            except Exception:
                pass
            try:
                await client.aclose()
            except Exception:
                pass
