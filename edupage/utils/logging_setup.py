import logging
from logging import FileHandler, StreamHandler, Formatter
from . import io  # optional, but ensures package import ok


def get_logger(name: str, debug_dir, level: int) -> logging.Logger:
    log = logging.getLogger(name)
    log.setLevel(level)
    log.handlers.clear()
    fmt = Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s", datefmt="%H:%M:%S"
    )
    fh = FileHandler(debug_dir / "run.log", encoding="utf-8")
    fh.setLevel(level)
    fh.setFormatter(fmt)
    ch = StreamHandler()
    ch.setLevel(level)
    ch.setFormatter(fmt)
    log.addHandler(fh)
    log.addHandler(ch)
    return log
