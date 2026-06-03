from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from app_paths import data_dir


STATUS_FILE_NAME = "status_contador.json"


def status_path() -> Path:
    return data_dir() / STATUS_FILE_NAME


def agora_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def escrever_status(status: dict[str, Any]) -> None:
    caminho = status_path()
    caminho.parent.mkdir(parents=True, exist_ok=True)

    payload = {"atualizado_em": agora_iso(), **status}
    temp_path = caminho.with_suffix(".tmp")
    with temp_path.open("w", encoding="utf-8") as arquivo:
        json.dump(payload, arquivo, ensure_ascii=False, indent=2)
    os.replace(temp_path, caminho)


def ler_status() -> dict[str, Any]:
    caminho = status_path()
    if not caminho.exists():
        return {}

    try:
        with caminho.open("r", encoding="utf-8") as arquivo:
            return json.load(arquivo)
    except (OSError, json.JSONDecodeError):
        return {}
