"""Aplicação Flask e configuração dos recursos compartilhados entre as páginas."""
import hmac
import secrets
from datetime import timedelta

from flask import Flask, abort, render_template, request, session, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

from config import settings
from routes import registrar_blueprints


def token_formulario():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(24)
    return session["csrf_token"]


def validar_requisicao():
    arquivo = (request.view_args or {}).get("filename", "")
    primeiro_diretorio = arquivo.partition("/")[0]
    if request.endpoint == "static" and (
        primeiro_diretorio not in {"css", "js", "images"}
        or arquivo.count("/") != 1 or "\\" in arquivo
    ):
        abort(404)
    if request.method != "POST":
        return None
    esperado = session.get("csrf_token", "")
    recebido = request.form.get("csrf_token", "")
    if not esperado or not hmac.compare_digest(esperado.encode(), recebido.encode()):
        abort(400, description="Formulário expirado ou inválido. Recarregue a página e tente de novo.")


def contexto_global():
    return {
        "csrf_token": token_formulario,
        "foto_url": lambda caminho: url_for("user.midia", caminho=caminho),
        "limites": settings.LIMITES,
        "PERIODICIDADES": settings.PERIODICIDADES,
        "logado": bool(session.get("user_id")),
        "sessao_nome": session.get("nome", ""),
        "sessao_role": session.get("role", ""),
    }


def cabecalhos_resposta(resposta):
    if request.endpoint != "static":
        resposta.headers["Cache-Control"] = "no-store"
    resposta.headers["X-Content-Type-Options"] = "nosniff"
    return resposta


def configurar_erros(app):
    from google.api_core import exceptions as api
    from google.auth.exceptions import GoogleAuthError, TransportError
    from firebase_admin.exceptions import FirebaseError
    from utils.erros import ConfiguracaoInvalida, FormularioInvalido

    @app.errorhandler(FormularioInvalido)
    def formulario(erro):
        return render_template("erro.html", codigo=400, titulo="Confira os dados",
                               mensagem=str(erro)), 400

    def indisponivel(erro):
        mensagem = "Serviço temporariamente indisponível. Tente novamente mais tarde."
        if isinstance(erro, ConfiguracaoInvalida):
            mensagem = str(erro)
        elif isinstance(erro, (api.Forbidden, PermissionError)):
            mensagem = "O serviço não tem permissão para acessar os dados."
        elif isinstance(erro, (TransportError, api.DeadlineExceeded, OSError)):
            mensagem = "Falha de comunicação com o serviço. Tente novamente."
        elif isinstance(erro, (GoogleAuthError, api.Unauthorized)):
            mensagem = "A credencial do serviço não foi aceita."
        app.logger.error("Serviço indisponível em %s (%s)", request.endpoint, type(erro).__name__)
        return render_template("erro.html", codigo=503, titulo="Serviço indisponível",
                               mensagem=mensagem), 503

    for classe in (api.GoogleAPIError, GoogleAuthError, FirebaseError, RuntimeError,
                   OSError, ConfiguracaoInvalida):
        app.register_error_handler(classe, indisponivel)

    mensagens = {
        400: ("Requisição inválida", "Requisição inválida."),
        401: ("Autenticação necessária", "Entre novamente."),
        403: ("Acesso Negado", "Você não tem permissão para esta ação."),
        404: ("Página não encontrada", "O endereço não existe ou foi removido."),
        413: ("Arquivo grande demais", f"O envio deve ter no máximo {settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB."),
        500: ("Erro interno", "Algo deu errado. Tente novamente em instantes."),
    }

    def construir_pagina(codigo):
        def exibir(erro):
            titulo, mensagem = mensagens[codigo]
            if codigo == 400:
                mensagem = getattr(erro, "description", mensagem)
            return render_template("erro.html", codigo=codigo, titulo=titulo, mensagem=mensagem), codigo
        return exibir

    for codigo in mensagens:
        app.register_error_handler(codigo, construir_pagina(codigo))


def create_app() -> Flask:
    aplicativo = Flask(__name__)
    aplicativo.config.from_mapping(
        SESSION_COOKIE_NAME="sessao_VitalCore",
        SECRET_KEY=settings.obter_secret_key(),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=settings.COOKIE_SECURE,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=settings.MAX_UPLOAD_BYTES,
    )
    if settings.EM_PRODUCAO:
        aplicativo.wsgi_app = ProxyFix(aplicativo.wsgi_app, x_for=1, x_proto=1, x_host=1)
    aplicativo.before_request(validar_requisicao)
    aplicativo.context_processor(contexto_global)
    aplicativo.after_request(cabecalhos_resposta)
    registrar_blueprints(aplicativo)
    configurar_erros(aplicativo)
    return aplicativo


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=settings.porta(), debug=False)
