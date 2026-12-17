"""Cadastro, autenticação e encerramento da sessão."""
import secrets

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from services import auth_service
from utils.erros import FormularioInvalido, LoginRecusado

auth_bp = Blueprint("auth", __name__)


def _sessao_ativa():
    uid = session.get("user_id")
    if not uid:
        return False
    conta = auth_service.buscar_usuario(uid)
    if conta and conta.get("ativo"):
        return True
    session.clear()
    return False


def _abrir_sessao(conta):
    session.clear()
    session.permanent = True
    session.update(auth_service.dados_da_sessao(conta))
    session["csrf_token"] = secrets.token_urlsafe(24)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if _sessao_ativa():
        return redirect(url_for("user.dashboard"))
    if request.method == "GET":
        return render_template("login.html", email="")
    email = request.form.get("email", "")
    try:
        conta = auth_service.autenticar(email, request.form.get("senha"))
    except FormularioInvalido as erro:
        flash(str(erro), "error")
        return render_template("login.html", email=email), 400
    except LoginRecusado as erro:
        flash(str(erro), "error")
        return render_template("login.html", email=email), 401
    _abrir_sessao(conta)
    return redirect(url_for("public.index"))


def _tela_cadastro(valores=None, status=200):
    pagina = render_template("register.html", valores=valores or {},
                             exige_codigo=auth_service.cadastro_exige_codigo())
    return pagina, status


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if _sessao_ativa():
        return redirect(url_for("user.dashboard"))
    if request.method == "GET":
        return _tela_cadastro()
    try:
        conta = auth_service.cadastrar_usuario(request.form)
    except FormularioInvalido as erro:
        flash(str(erro), "error")
        campos = {k: request.form.get(k, "") for k in ("nome", "email", "idade", "sexo", "altura")}
        return _tela_cadastro(campos, 400)
    mensagem = ("Conta criada! Você é o primeiro usuário e foi definido como administrador."
                if conta["role"] == "admin" else "Conta criada com sucesso. Entre para continuar.")
    flash(mensagem, "success")
    return redirect(url_for("auth.login"))


@auth_bp.post("/logout")
def logout():
    session.clear()
    flash("Você saiu da sua conta.", "success")
    return redirect(url_for("public.index"))
