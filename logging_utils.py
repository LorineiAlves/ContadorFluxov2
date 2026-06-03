from __future__ import annotations

import logging
from pathlib import Path

from app_paths import data_dir


def configurar_logging(nome: str, arquivo: str) -> None:
    log_dir = data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.FileHandler(log_dir / arquivo, encoding="utf-8"),
            logging.StreamHandler(),
        ],
        force=True,
    )
    logging.getLogger(nome).info("Log iniciado em %s", Path(log_dir / arquivo))
