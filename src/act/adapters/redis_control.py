import asyncio

import redis.asyncio as redis
from loguru import logger


async def listen_control_commands(
    controller,
    redis_url: str = "redis://localhost:6379",
    channel: str = "act:control",
    retry_delay: float = 3.0,
    max_attempts: int = 5,
) -> None:
    """Слушает команды пульта. После max_attempts неудач выходит, не блокируя act."""
    attempts = 0
    while True:
        client = redis.from_url(redis_url, decode_responses=True)
        pubsub = client.pubsub()
        connected = False
        try:
            await pubsub.subscribe(channel)
            connected = True
            attempts = 0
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
            attempts += 1
            if attempts >= max_attempts:
                logger.warning(
                    "Redis-пульт недоступен после {} попыток ({}). "
                    "Продолжаю работу без пульта.",
                    attempts,
                    exc,
                )
                break
            logger.warning(
                "Redis-пульт недоступен ({}, попытка {}/{}), "
                "повтор через {} с",
                exc,
                attempts,
                max_attempts,
                retry_delay,
            )
            try:
                await asyncio.sleep(retry_delay)
            except asyncio.CancelledError:
                break
        finally:
            if connected:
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
