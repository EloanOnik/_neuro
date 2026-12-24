from act.core.setup_loguru import logger
from act.core.tts.config import TTSConfig
from act.core.tts.registry import create_engine


def build_engine(cfg: TTSConfig):
    engine = create_engine(cfg.engine, **cfg.engine_kwargs(cfg.engine))
    logger.info(f"TTS: выбран движок '{cfg.engine}'")
    return engine