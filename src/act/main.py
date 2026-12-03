import asyncio
from pathlib import Path

from dotenv import load_dotenv

from act.pipeline.stream_loop import StreamLoop
from act.core.setup_loguru import setup_loguru, logger

PROJECT_ROOT = Path(__file__).resolve().parents[2]

async def _async_main() -> None:
    load_dotenv()
    setup_loguru(PROJECT_ROOT / "logs")
    logger.info("Запуск main")

    stream_loop: StreamLoop  | None = None
    stream_loop = None 
    try:
        stream_loop = StreamLoop(PROJECT_ROOT)
        await stream_loop.start()
        await stream_loop.run()
    finally:
        if stream_loop is not None:
            await stream_loop.stop()


def main() -> None:
    """Синхронная точка входа для pyproject.toml (`act = 'act.main:main'`)."""
    try:
        asyncio.run(_async_main())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()