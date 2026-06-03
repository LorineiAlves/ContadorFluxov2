from __future__ import annotations

import logging
from dataclasses import dataclass


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EventoEntrada:
    data: str
    horario: str
    id_cliente: int


class EnvioNuvem:
    """Placeholder para envio assíncrono futuro a uma API externa."""

    def __init__(self, enabled: bool = False) -> None:
        self.enabled = enabled

    def enviar_evento(self, evento: EventoEntrada) -> None:
        if not self.enabled:
            return

        logger.info(
            "Envio em nuvem ainda não configurado. Evento pendente: id=%s data=%s horario=%s",
            evento.id_cliente,
            evento.data,
            evento.horario,
        )
