# act/adapters/avatar_ws.py
import asyncio
import websockets
from loguru import logger
import json


class AvatarClient:
    def __init__(self, url: str = "ws://127.0.0.1:55639?n=LatencyTest"):
        self._url = url
        self._ws = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        try:
            self._ws = await websockets.connect(self._url)
            # пропустить приветствие instance
            try:
                await asyncio.wait_for(self._ws.recv(), timeout=2.0)
            except asyncio.TimeoutError:
                pass
            logger.info("AvatarClient: подключён")
        except Exception:
            logger.exception("AvatarClient: не удалось подключиться")
            self._ws = None  # не падаем — аватар не критичен

    async def stop(self) -> None:
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                logger.exception("AvatarClient: ошибка при закрытии")
            self._ws = None

    async def set_state(self, state: str) -> None:
        ws = self._ws
        if ws is None:
            return  # тихо игнорируем — аватар недоступен
        msg = {
            "event": "payload", "type": "stateEvents", "id": "mini",
            "payload": {"event": "set", "state": state},
        }
        try:
            await ws.send("nodes:" + json.dumps(msg))
        except Exception:
            logger.exception("AvatarClient: не удалось отправить state=%s", state)