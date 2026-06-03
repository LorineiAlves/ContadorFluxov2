from __future__ import annotations

import csv
from pathlib import Path

from envio_nuvem import EventoEntrada


class GravadorCSV:
    def __init__(self, csv_path: str | Path) -> None:
        self.csv_path = Path(csv_path)
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        self._garantir_cabecalho()

    def _garantir_cabecalho(self) -> None:
        if self.csv_path.exists() and self.csv_path.stat().st_size > 0:
            return

        with self.csv_path.open("w", newline="", encoding="utf-8") as arquivo:
            writer = csv.DictWriter(arquivo, fieldnames=["data", "horario", "id_cliente"])
            writer.writeheader()

    def registrar_entrada(self, evento: EventoEntrada) -> None:
        with self.csv_path.open("a", newline="", encoding="utf-8") as arquivo:
            writer = csv.DictWriter(arquivo, fieldnames=["data", "horario", "id_cliente"])
            writer.writerow(
                {
                    "data": evento.data,
                    "horario": evento.horario,
                    "id_cliente": evento.id_cliente,
                }
            )

    def contar_entradas_por_data(self, data: str) -> int:
        if not self.csv_path.exists() or self.csv_path.stat().st_size == 0:
            return 0

        with self.csv_path.open("r", newline="", encoding="utf-8") as arquivo:
            reader = csv.DictReader(arquivo)
            return sum(1 for row in reader if row.get("data") == data)
