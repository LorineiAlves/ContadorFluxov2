from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
from datetime import datetime

import pystray
from PIL import Image, ImageDraw

from app_paths import app_dir, config_path, data_dir
from logging_utils import configurar_logging
from persistencia import GravadorCSV
from status_utils import ler_status


APP_DIR = app_dir()
DATA_DIR = data_dir()


class TrayApp:
    def __init__(self) -> None:
        configurar_logging("tray", "tray.log")
        self.logger = logging.getLogger("tray")
        self.config = self._load_config()
        self.process: subprocess.Popen | None = None
        self.status = "Parado"
        self.ultimo_frame = "-"
        self.health_status: dict = {}
        self.icon_state = ""
        self.total_hoje = self._contar_entradas_hoje()
        self.restart_attempts = 0
        self.manual_stop = False
        self.icon = pystray.Icon(
            "ContadorFluxoV2",
            self._create_icon(),
            self._tooltip(),
            menu=pystray.Menu(
                pystray.MenuItem(lambda _item: f"Status: {self.status}", None, enabled=False),
                pystray.MenuItem(lambda _item: f"Entradas hoje: {self.total_hoje}", None, enabled=False),
                pystray.MenuItem(lambda _item: f"Ultimo frame: {self.ultimo_frame}", None, enabled=False),
                pystray.MenuItem("Atualizar contagem", self.refresh_count),
                pystray.MenuItem("Iniciar contador", self.start_counter, enabled=lambda _item: self.process is None),
                pystray.MenuItem("Parar contador", self.stop_counter, enabled=lambda _item: self.process is not None),
                pystray.MenuItem("Abrir calibrador", self.open_calibrator),
                pystray.MenuItem("Abrir pasta", self.open_folder),
                pystray.MenuItem("Sair", self.exit_app),
            ),
        )

    def run(self) -> None:
        threading.Thread(target=self._refresh_count_loop, daemon=True).start()
        if self.config.get("app", {}).get("auto_start_counter", False):
            self.start_counter()
        self.icon.run()

    def start_counter(self, _icon=None, _item=None) -> None:
        if self.process is not None:
            return

        self.manual_stop = False
        args = []
        if not self.config.get("app", {}).get("show_preview", False):
            args.append("--no-preview")
        command = self._command_for("ContadorFluxoV2.exe", "main.py", args)
        log_path = DATA_DIR / "logs" / "contador_process.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_file = log_path.open("a", encoding="utf-8")
        self.logger.info("Iniciando contador: %s", command)
        self.process = subprocess.Popen(
            command,
            cwd=APP_DIR,
            creationflags=self._creation_flags(),
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )
        self.status = "Iniciando"
        self._update_icon_state("starting")
        threading.Thread(target=self._watch_process, daemon=True).start()
        self.icon.update_menu()

    def stop_counter(self, _icon=None, _item=None) -> None:
        if self.process is None:
            return

        self.logger.info("Parando contador.")
        self.manual_stop = True
        self.process.terminate()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
        self.process = None
        self.status = "Parado"
        self.ultimo_frame = "-"
        self._update_icon_state("stopped")
        self.icon.update_menu()

    def open_calibrator(self, _icon=None, _item=None) -> None:
        command = self._command_for("CalibradorFluxoV2.exe", "calibrador.py", [])
        subprocess.Popen(command, cwd=APP_DIR, creationflags=self._creation_flags())

    def open_folder(self, _icon=None, _item=None) -> None:
        os.startfile(DATA_DIR)

    def refresh_count(self, _icon=None, _item=None) -> None:
        self.total_hoje = self._contar_entradas_hoje()
        self._refresh_health_status()
        self.icon.title = self._tooltip()
        self.icon.update_menu()

    def exit_app(self, _icon=None, _item=None) -> None:
        self.stop_counter()
        self.icon.stop()

    def _watch_process(self) -> None:
        time.sleep(3)
        if self.process is None:
            return

        if self.process.poll() is None:
            self.status = "Em execucao"
            self.restart_attempts = 0
            self.logger.info("Contador em execucao.")
            self._refresh_health_status()
            self.icon.update_menu()
            self._wait_until_process_exits()
            return

        exit_code = self.process.returncode
        self.logger.error("Contador encerrou logo apos iniciar. Codigo: %s", exit_code)
        self.process = None
        self.status = f"Erro ao iniciar ({exit_code})"
        self._update_icon_state("error")
        self.icon.update_menu()
        self._schedule_restart()

    def _wait_until_process_exits(self) -> None:
        if self.process is None:
            return

        exit_code = self.process.wait()
        self.logger.error("Contador encerrado. Codigo: %s", exit_code)
        self.process = None
        self.status = f"Encerrado ({exit_code})"
        self._update_icon_state("error")
        self.icon.update_menu()
        self._schedule_restart()

    def _schedule_restart(self) -> None:
        app_config = self.config.get("app", {})
        if self.manual_stop or not app_config.get("auto_restart_counter", False):
            return

        max_attempts = int(app_config.get("max_restart_attempts", 5))
        if self.restart_attempts >= max_attempts:
            self.status = f"Falha apos {max_attempts} tentativas"
            self._update_icon_state("error")
            self.logger.error("Limite de tentativas de reinicio atingido: %s", max_attempts)
            self.icon.update_menu()
            return

        delay = float(app_config.get("restart_delay_seconds", 10))
        self.restart_attempts += 1
        self.status = f"Reiniciando em {int(delay)}s ({self.restart_attempts}/{max_attempts})"
        self._update_icon_state("starting")
        self.logger.warning("Agendando reinicio do contador em %.1fs. Tentativa %s/%s.", delay, self.restart_attempts, max_attempts)
        self.icon.update_menu()
        threading.Thread(target=self._restart_after_delay, args=(delay,), daemon=True).start()

    def _restart_after_delay(self, delay: float) -> None:
        time.sleep(delay)
        if self.process is None and not self.manual_stop:
            self.start_counter()

    def _refresh_count_loop(self) -> None:
        while True:
            self.refresh_count()
            time.sleep(10)

    def _contar_entradas_hoje(self) -> int:
        csv_path = DATA_DIR / self.config.get("csv_path", "fluxo_entradas.csv")
        data_atual = datetime.now().strftime("%Y-%m-%d")
        return GravadorCSV(csv_path).contar_entradas_por_data(data_atual)

    def _tooltip(self) -> str:
        return f"Contador de FluxoV2 - {self.status} - Entradas hoje: {self.total_hoje}"

    def _refresh_health_status(self) -> None:
        self.health_status = ler_status()
        if self.process is None:
            self.status = "Parado"
            self.ultimo_frame = "-"
            self._update_icon_state("stopped")
            return

        if self.process.poll() is not None:
            self.status = f"Encerrado ({self.process.returncode})"
            self._update_icon_state("error")
            return

        if not self.health_status:
            self.status = "Iniciando"
            self.ultimo_frame = "-"
            self._update_icon_state("starting")
            return

        if self._seconds_since(self.health_status.get("atualizado_em")) > 30:
            self.status = "Status desatualizado"
            self.ultimo_frame = self._format_elapsed(self.health_status.get("ultimo_frame_em"))
            self._update_icon_state("warning")
            return

        if isinstance(self.health_status.get("total_hoje"), int):
            self.total_hoje = self.health_status["total_hoje"]

        ultimo_frame_em = self.health_status.get("ultimo_frame_em")
        self.ultimo_frame = self._format_elapsed(ultimo_frame_em)

        camera_conectada = bool(self.health_status.get("camera_conectada", False))
        if camera_conectada:
            self.status = "Online"
            self._update_icon_state("online")
            return

        mensagem = str(self.health_status.get("mensagem") or "Reconectando RTSP")
        if ultimo_frame_em and self._seconds_since(ultimo_frame_em) >= 15:
            self.status = "Sem sinal da camera"
        else:
            self.status = mensagem
        self._update_icon_state("error")

    def _update_icon_state(self, state: str) -> None:
        if state == self.icon_state:
            return

        self.icon_state = state
        if hasattr(self, "icon"):
            self.icon.icon = self._create_icon(state)

    @staticmethod
    def _seconds_since(value: str | None) -> float:
        if not value:
            return float("inf")
        try:
            timestamp = datetime.fromisoformat(value)
        except ValueError:
            return float("inf")
        return max(0.0, (datetime.now() - timestamp).total_seconds())

    def _format_elapsed(self, value: str | None) -> str:
        elapsed = self._seconds_since(value)
        if elapsed == float("inf"):
            return "nunca"
        if elapsed < 60:
            return f"ha {int(elapsed)}s"
        minutes = int(elapsed // 60)
        if minutes < 60:
            return f"ha {minutes}min"
        hours = int(minutes // 60)
        return f"ha {hours}h"

    @staticmethod
    def _create_icon(state: str = "stopped") -> Image.Image:
        colors = {
            "online": (0, 220, 90),
            "warning": (255, 190, 0),
            "error": (235, 64, 52),
            "starting": (0, 160, 255),
            "stopped": (130, 130, 130),
        }
        color = colors.get(state, colors["stopped"])
        image = TrayApp._load_base_icon()
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((2, 2, 62, 62), radius=8, outline=color, width=4)
        draw.ellipse((39, 39, 63, 63), fill=color, outline=(18, 18, 18), width=3)
        return image

    @staticmethod
    def _load_base_icon() -> Image.Image:
        icon_path = APP_DIR / "app_icon.ico"
        if icon_path.exists():
            with Image.open(icon_path) as icon:
                return icon.convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)

        image = Image.new("RGBA", (64, 64), (18, 18, 18, 255))
        draw = ImageDraw.Draw(image)
        draw.rectangle((12, 14, 52, 50), outline=(220, 220, 220), width=3)
        draw.line((20, 38, 44, 38), fill=(220, 220, 220), width=3)
        draw.ellipse((27, 21, 37, 31), fill=(220, 220, 220))
        return image

    @staticmethod
    def _creation_flags() -> int:
        return subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

    @staticmethod
    def _command_for(exe_name: str, script_name: str, args: list[str]) -> list[str]:
        exe_path = APP_DIR / exe_name
        if exe_path.exists():
            return [str(exe_path), *args]
        return [sys.executable, str(APP_DIR / script_name), *args]

    @staticmethod
    def _load_config() -> dict:
        caminho_config = config_path()
        try:
            with caminho_config.open("r", encoding="utf-8") as arquivo:
                return json.load(arquivo)
        except (OSError, json.JSONDecodeError):
            return {}


if __name__ == "__main__":
    TrayApp().run()
