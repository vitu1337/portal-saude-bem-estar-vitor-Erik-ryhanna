"""Inicialização do firebase-admin.

Credenciais, em ordem de prioridade:
  1. FIREBASE_CREDENTIALS_JSON  -> conteúdo do JSON da conta de serviço (ou o mesmo JSON em base64).
                                   É o modo usado na Vercel e no Render.
  2. GOOGLE_APPLICATION_CREDENTIALS ou ./firebase_credentials.json -> arquivo local (desenvolvimento).
A inicialização é preguiçosa: importar o módulo não exige credenciais.
"""
import base64
import json
import os
from pathlib import Path
from threading import RLock

from config import settings

from google.api_core.exceptions import AlreadyExists
from utils.erros import ConfiguracaoInvalida, InfraestruturaIndisponivel

_db = None
_db_lock = RLock()


def _carregar_credenciais():
    from firebase_admin import credentials

    bruto = os.getenv("FIREBASE_CREDENTIALS_JSON", "").strip()
    if not bruto:
        externo = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        caminho = settings.BASE_DIR / (externo or "firebase_credentials.json")
        if not caminho.is_file():
            if externo:
                raise ConfiguracaoInvalida("Arquivo de credenciais do Firebase não encontrado.")
            raise ConfiguracaoInvalida("O acesso ao Firebase ainda não foi configurado.")
        try:
            bruto = caminho.read_text(encoding="utf-8-sig").strip()
        except (UnicodeError, OSError):
            raise ConfiguracaoInvalida("Não foi possível ler a configuração do Firebase.") from None
    try:
        if not bruto.startswith(("{", "[")):
            bruto = base64.b64decode(bruto, validate=True).decode()
        dados = json.loads(bruto)
    except (ValueError, UnicodeError, RecursionError):
        raise ConfiguracaoInvalida("O JSON de configuração do Firebase é inválido.") from None
    try:
        if not isinstance(dados, dict) or not dados.get("project_id"):
            raise ValueError
        return credentials.Certificate(dados)
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ConfiguracaoInvalida("Credencial inválida do serviço Firebase.") from None


def get_db():
    global _db
    if _db is not None:
        return _db
    # Só uma thread pode criar o aplicativo e o cliente por processo.
    with _db_lock:
        if _db is None:
            import firebase_admin
            from firebase_admin import firestore

            try:
                app = firebase_admin.get_app()
            except ValueError:
                opcoes = {"storageBucket": settings.FIREBASE_STORAGE_BUCKET} if settings.FIREBASE_STORAGE_BUCKET else None
                try:
                    app = firebase_admin.initialize_app(_carregar_credenciais(), opcoes)
                except ConfiguracaoInvalida:
                    raise
                except ValueError:
                    # Outro módulo pode ter criado o app padrão nesse intervalo.
                    # Se ele não existir, mantenha o erro original (credenciais etc.).
                    try:
                        app = firebase_admin.get_app()
                    except ValueError:
                        raise ConfiguracaoInvalida("Credencial inválida do serviço Firebase.") from None
            try:
                _db = firestore.client(app=app)
            except (ValueError, TypeError):
                raise InfraestruturaIndisponivel("Cliente indisponível") from None
        return _db


def set_db(db) -> None:
    """Permite injetar um banco falso nos testes."""
    global _db
    with _db_lock:
        _db = db


def get_bucket():
    from firebase_admin import storage

    get_db()
    if not settings.FIREBASE_STORAGE_BUCKET:
        raise RuntimeError("Defina FIREBASE_STORAGE_BUCKET para usar STORAGE_BACKEND=storage.")
    return storage.bucket()


def executar_transacao(operacao):
    db = get_db()
    if hasattr(db, "executar_transacao"):
        return db.executar_transacao(operacao)
    from google.cloud import firestore
    try:
        return firestore.transactional(operacao)(db.transaction())
    except ValueError as erro:
        # Após esgotar as tentativas, o SDK encadeia a falha de transação.
        from google.api_core.exceptions import GoogleAPIError
        if isinstance(erro.__cause__, GoogleAPIError):
            raise InfraestruturaIndisponivel() from None
        raise
