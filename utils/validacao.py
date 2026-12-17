"""Conversão e validação de campos de formulário."""
import math
import re
from datetime import date

from config import settings
from utils.erros import FormularioInvalido


def numero(valor, minimo: float, maximo: float, nome: str) -> float:
    """Aceita '70.5' e '70,5'. Rejeita NaN/infinito e valores fora da faixa."""
    if isinstance(valor, bool):
        raise FormularioInvalido(f"{nome}: valor inválido.")
    texto_numero = str(valor).strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]+(?:[.][0-9]+)?", texto_numero):
        raise FormularioInvalido(f"{nome}: informe um número.")
    n = float(texto_numero)
    if not math.isfinite(n) or not minimo <= n <= maximo:
        raise FormularioInvalido(f"{nome}: informe um valor entre {minimo:g} e {maximo:g}.")
    return n


def inteiro(valor, minimo: int, maximo: int, nome: str) -> int:
    n = numero(valor, minimo, maximo, nome)
    if n != int(n):
        raise FormularioInvalido(f"{nome}: informe um número inteiro.")
    return int(n)


def texto(valor, nome: str, maximo: int = 120) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise FormularioInvalido(f"{nome}: campo obrigatório.")
    valor = valor.strip()
    if len(valor) > maximo:
        raise FormularioInvalido(f"{nome}: use no máximo {maximo} caracteres.")
    return valor


def sexo(valor) -> int:
    """1 = masculino, 0 = feminino (convenção da fórmula de Deurenberg)."""
    v = str(valor).strip().upper()
    if v in ("1", "M"):
        return 1
    if v in ("0", "F"):
        return 0
    raise FormularioInvalido("Sexo: selecione Masculino ou Feminino.")


def medida(tipo, valor):
    nomes = {"peso": "Peso (kg)", "altura": "Altura (m)", "gordura": "Gordura (%)"}
    if tipo not in nomes:
        raise FormularioInvalido("Tipo de medida inválido.")
    return numero(valor, *settings.LIMITES[tipo], nomes[tipo])


def prazo(valor):
    if not valor:
        return None
    try:
        if date.fromisoformat(valor).isoformat() == valor:
            return valor
    except (ValueError, TypeError):
        pass
    raise FormularioInvalido("Prazo inválido. Escolha uma data válida.")


def periodicidade(valor):
    if valor not in settings.PERIODICIDADES:
        raise FormularioInvalido("Periodicidade inválida.")
    return valor
