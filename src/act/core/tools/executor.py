"""Исполнитель действий. Пока — print-заглушка."""

from loguru import logger

from act.adapters.avatar_ws import AvatarClient


class Executor:
    def __init__(self, avatar: AvatarClient):
        self.avatar = avatar

    async def execute(self, tool: str, arg: str) -> None:
        try:
            if tool in ("set_expression", "set_avatar", "set_state"):
                await self.avatar.set_state(arg)
            else:
                logger.warning("Executor: неизвестный tool={}", tool)
                return
            logger.info("ACTION execute: {}({})", tool, arg)
        except Exception:
            logger.exception("ACTION execute failed: {}({})", tool, arg)