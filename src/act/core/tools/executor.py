"""Исполнитель действий. Пока — print-заглушка."""

from loguru import logger


async def execute(tool: str, arg: str) -> None:
    """
    Точка расширения. Сейчас — только лог + print.
    Потом здесь будут:
      - set_avatar   → WebSocket к VTube Studio / VRM
      - play_sound   → sounddevice в отдельный поток
      - change_scene → OBS WebSocket
    """
    try:
        logger.info("ACTION execute: {}({})", tool, arg)
        print(f">>> ACTION: {tool}({arg})", flush=True)
    except Exception:
        logger.exception("ACTION execute failed: {}({})", tool, arg)