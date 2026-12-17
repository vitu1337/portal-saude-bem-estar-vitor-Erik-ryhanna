"""Coleções 'historico_medidas' e 'metas' (nível raiz, ligadas por user_id).

Para evitar índice composto no Firestore, as consultas usam só filtro por user_id
e a ordenação é feita em Python.
"""
import math
import secrets
from uuid import uuid4
from werkzeug.exceptions import NotFound

from google.cloud.firestore_v1.base_query import FieldFilter

from config import settings
from utils.erros import FormularioInvalido
from config.firebase_config import get_db
from utils import validacao
from utils.tempo import agora, agora_str, formatar_br


def _historico():
    return get_db().collection("historico_medidas")


def _metas():
    return get_db().collection("metas")


# --- Histórico de medidas ----------------------------------------------------------------
def novo_historico_id(user_id: str) -> str:
    """hist_<user_id>_<AAAAMMDDHHMMSS>_<sufixo>. O sufixo aleatório torna a URL da foto imprevisível."""
    return f"hist_{user_id}_{agora().strftime('%Y%m%d%H%M%S')}_{secrets.token_hex(10)}"


def preparar_medicao(user_id, historico_id, metricas, periodicidade, url_foto, observacoes) -> dict:
    validacao.periodicidade(periodicidade)
    validacao.medida("peso", metricas["peso"])
    validacao.medida("altura", metricas["altura"])
    if len(observacoes or "") > 300:
        raise FormularioInvalido("Use até 300 caracteres nas observações.")
    instante = agora()
    doc = {
        "historico_id": historico_id, "user_id": user_id,
        "peso": metricas["peso"], "altura": metricas["altura"],
        "imc": metricas["imc"], "classificacao_imc": metricas["classificacao_imc"],
        "percentual_gordura": metricas["percentual_gordura"],
        "classificacao_gordura": metricas["classificacao_gordura"],
        "periodicidade": periodicidade, "url_foto": url_foto,
        "observacoes": (observacoes or "").strip(),
        "data_registro": instante.strftime("%Y-%m-%d %H:%M:%S"), "ordem": instante.microsecond,
    }
    return doc


def registrar_medicao(doc):
    _historico().document(doc["historico_id"]).create(doc)


def registro_existe(historico_id):
    return _historico().document(historico_id).get().exists


def listar_historico(user_id: str) -> list[dict]:
    registros = [s.to_dict() for s in _historico().where(filter=FieldFilter("user_id", "==", user_id)).stream()]
    return sorted(registros, key=lambda x: (x["data_registro"], x.get("ordem", 0)))  # mais antigo -> mais recente


def contar_registros() -> int:
    try:
        return int(_historico().count().get()[0][0].value)
    except (AttributeError, NotImplementedError):
        return len(list(_historico().stream()))


# --- Metas ---------------------------------------------------------------------------------
def _valor_atual(tipo, registros):
    campo = "peso" if tipo == "peso" else "percentual_gordura"
    for registro in reversed(registros):
        valor = registro.get(campo)
        if isinstance(valor, (float, int)) and math.isfinite(valor):
            return valor
    return None


def criar_meta(user_id, form, registros) -> dict:
    tipo = form.get("tipo")
    if tipo not in ("peso", "gordura"):
        raise FormularioInvalido("Tipo da meta inválido.")
    prazo = validacao.prazo(form.get("prazo"))
    meta_id = "meta_" + uuid4().hex
    # valor_inicial: ponto de partida usado para calcular o % de progresso
    inicial = _valor_atual(tipo, registros)
    doc = {
        "meta_id": meta_id, "user_id": user_id,
        "titulo": validacao.texto(form.get("titulo"), "Meta"),
        "tipo": tipo,
        "valor_alvo": validacao.medida(tipo, form.get("valor_alvo")),
        "valor_inicial": inicial,
        "prazo": prazo or None, "concluida": False, "data_criacao": agora_str(),
    }
    _metas().document(meta_id).create(doc)
    return doc


def listar_metas(user_id: str) -> list[dict]:
    metas = [s.to_dict() for s in _metas().where(filter=FieldFilter("user_id", "==", user_id)).stream()]
    return sorted(metas, key=lambda m: m["data_criacao"])


def _meta_do_usuario(user_id, meta_id):
    snap = _metas().document(meta_id).get()
    meta = snap.to_dict() if snap.exists else None
    if not meta or meta.get("user_id") != user_id:
        raise NotFound()
    return meta


def alternar_meta(user_id, meta_id) -> None:
    meta = _meta_do_usuario(user_id, meta_id)
    _metas().document(meta_id).update({"concluida": not meta.get("concluida", False)})


def excluir_meta(user_id, meta_id) -> None:
    _meta_do_usuario(user_id, meta_id)
    _metas().document(meta_id).delete()


def progresso_meta(meta: dict, registros: list[dict]) -> int:
    """0-100: quanto do caminho entre o valor inicial e o alvo já foi percorrido."""
    if meta.get("concluida"):
        return 100
    atual = _valor_atual(meta.get("tipo"), registros or [])
    inicial = meta.get("valor_inicial")
    if inicial is None and registros:
        inicial = _valor_atual(meta.get("tipo"), registros[::-1])
    alvo = meta.get("valor_alvo")
    if not all(isinstance(v, (float, int)) and math.isfinite(v) for v in (atual, inicial, alvo)):
        return 0
    if inicial == alvo:
        return 100 if atual == alvo else 0
    return max(0, min(100, round((inicial - atual) / (inicial - alvo) * 100)))


def metas_com_progresso(metas, registros) -> list[dict]:
    return [{**m, "progresso": progresso_meta(m, registros),
             "prazo_br": formatar_br(m["prazo"]) if m.get("prazo") else ""} for m in metas]


def dados_grafico(registros, metas) -> dict:
    """Estrutura JSON consumida por static/js/charts.js."""
    return {
        "registros": [{"data": formatar_br(r["data_registro"]), "periodicidade": r["periodicidade"],
                       "peso": r["peso"], "gordura": r["percentual_gordura"]} for r in registros],
        "metas": [{"titulo": m["titulo"], "tipo": m.get("tipo", "gordura"), "valor_alvo": m["valor_alvo"]}
                  for m in metas if not m.get("concluida")],
    }
