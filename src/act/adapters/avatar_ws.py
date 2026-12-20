# act/adapters/avatar_ws.py
import asyncio
import json

import websockets
import websockets.exceptions as wse
from loguru import logger


class AvatarClient:
    def __init__(self, url: str = "ws://127.0.0.1:55402?n=LatencyTest"):
        self._url = url
        self._ws = None
        self._lock = asyncio.Lock()
        # флаги состояния — читать можно, возвраты методов всегда None
        self._connected = False
        self._last_state_ok = False

    @property
    def connected(self) -> bool:
        """Живо ли соединение с аватаром (по последнему start/stop/send)."""
        return self._connected

    @property
    def last_state_ok(self) -> bool:
        """Успешен ли последний set_state()."""
        return self._last_state_ok

    async def start(self) -> None:
        async with self._lock:
            if self._ws is not None:
                logger.warning("AvatarClient: уже подключён, переподключаюсь")
                await self._close_locked()

            try:
                ws = await websockets.connect(self._url)
            except Exception:
                logger.exception("AvatarClient: не удалось подключиться")
                self._ws = None
                self._connected = False
                return

            try:
                await asyncio.wait_for(ws.recv(), timeout=2.0)
            except Exception as e:
                logger.warning("AvatarClient: не получил приветствие (%s)", e)
                try:
                    await ws.close()
                except Exception:
                    logger.exception(
                        "AvatarClient: ошибка при закрытии после таймаута"
                    )
                self._ws = None
                self._connected = False
                return

            self._ws = ws
            self._connected = True
            logger.info("AvatarClient: подключён")

    async def stop(self) -> None:
        async with self._lock:
            await self._close_locked()

    async def _close_locked(self) -> None:
        """Закрыть сокет. Вызывается только под self._lock."""
        ws = self._ws
        self._ws = None
        self._connected = False
        if ws is None:
            return
        try:
            await ws.close()
        except Exception:
            logger.exception("AvatarClient: ошибка при закрытии")

    async def set_state(self, state: str) -> None:
        ws = self._ws
        if ws is None:
            logger.error("AvatarClient: set_state(%s) — _ws is None", state)
            self._last_state_ok = False
            self._connected = False
            return

        msg = {
            "event": "payload",
            "type": "stateEvents",
            "id": "mini",
            "payload": {"event": "set", "state": state},
        }
        # сериализация до try — TypeError от json.dumps не должен маскироваться
        payload = "nodes:" + json.dumps(msg, ensure_ascii=False)

        try:
            await ws.send(payload)
        except (wse.WebSocketException, OSError):
            logger.exception("AvatarClient: не удалось отправить state=%s", state)
            self._last_state_ok = False
            # сокет мог отвалиться — сбрасываем, чтобы stop()/start() переподключили
            if self._ws is ws:
                self._ws = None
                self._connected = False
            return

        self._last_state_ok = True