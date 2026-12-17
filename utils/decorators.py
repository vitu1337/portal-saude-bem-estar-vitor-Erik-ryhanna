"""Autorização: cada acesso protegido verifica novamente a conta no banco."""
from functools import wraps

from flask import abort, flash, g, jsonify, redirect, request, session, url_for

from services import auth_service


def _quer_json():
    return (request.is_json or request.path.startswith("/api/")
            or request.accept_mimetypes.best == "application/json")


def _sem_acesso(invalida=False):
    if invalida:
        session.clear()
    if _quer_json():
        return jsonify(erro="Sessão inválida." if invalida else "Não autenticado."), 401
    mensagem = ("Sua sessão não é mais válida. Entre novamente." if invalida else
                "Acesso restrito: faça login para acessar seu painel.")
    flash(mensagem, "warning")
    return redirect(url_for("auth.login"))


def login_required(funcao):
    @wraps(funcao)
    def protegido(*args, **kwargs):
        identificador = session.get("user_id")
        if not identificador:
            return _sem_acesso()
        conta = auth_service.buscar_usuario(identificador)
        if not conta or not conta.get("ativo"):
            return _sem_acesso(invalida=True)
        session.update(role=conta.get("role", "user"), nome=conta.get("nome", ""), email=conta.get("email", ""))
        g.usuario = auth_service.usuario_publico(conta)
        return funcao(*args, **kwargs)
    return protegido


def admin_required(funcao):
    @wraps(funcao)
    @login_required
    def protegido(*args, **kwargs):
        if session.get("role") != "admin":
            abort(403)
        return funcao(*args, **kwargs)
    return protegido
