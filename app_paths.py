from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


APP_DATA_DIR_NAME = "ContadorFluxoV2"


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def data_dir() -> Path:
    if getattr(sys, "frozen", False) and os.name == "nt":
        return Path(os.environ.get("PROGRAMDATA", app_dir())) / APP_DATA_DIR_NAME
    return app_dir()


def ensure_data_files() -> Path:
    dados_dir = data_dir()
    dados_dir.mkdir(parents=True, exist_ok=True)

    destino_config = dados_dir / "config.json"
    origem_config = app_dir() / "config.json"
    if not destino_config.exists() and origem_config.exists():
        shutil.copy2(origem_config, destino_config)

    return dados_dir


def config_path() -> Path:
    return ensure_data_files() / "config.json"
