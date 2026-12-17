"""Datas no fuso de Brasília (UTC-3), gravadas como texto 'AAAA-MM-DD HH:MM:SS'."""
from datetime import datetime, timedelta, timezone

FUSO = timezone(timedelta(hours=-3))
FORMATO = "%Y-%m-%d %H:%M:%S"


def agora() -> datetime:
    return datetime.now(FUSO)


def agora_str() -> str:
    return agora().strftime(FORMATO)


def formatar_br(valor: str, com_hora: bool = False) -> str:
    try:
        d = datetime.strptime(valor, FORMATO)
    except (TypeError, ValueError):
        try:
            d = datetime.strptime(valor, "%Y-%m-%d")
        except (TypeError, ValueError):
            return valor or ""
    return d.strftime("%d/%m/%Y %H:%M" if com_hora else "%d/%m/%Y")
