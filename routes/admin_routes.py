"""Rotas @admin_required: /admin/dashboard e /admin/usuario/...

Quem pode o quê:
  * qualquer administrador: ver a lista, criar usuário comum, ativar/desativar usuários comuns;
  * somente o administrador inicial (o primeiro cadastrado): promover/rebaixar e gerir outros admins.
"""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from services import auth_service, tracking_service
from utils.decorators import admin_required
from utils.erros import FormularioInvalido

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _voltar():
    return redirect(url_for("admin.dashboard"))


def _executar_acao(acao, mensagem):
    acao()
    flash(mensagem, "success")
    return _voltar()


@admin_bp.get("")
@admin_bp.get("/dashboard")
@admin_required
def dashboard():
    usuarios = auth_service.listar_usuarios()
    dono_id = auth_service.admin_inicial_id()
    return render_template(
        "admin_dashboard.html", usuarios=usuarios, dono_id=dono_id,
        sou_dono=g.usuario["user_id"] == dono_id,
        total=len(usuarios), admins=sum(u["role"] == "admin" for u in usuarios),
        ativos=sum(u["ativo"] for u in usuarios), registros=tracking_service.contar_registros())


@admin_bp.post("/usuario/novo")
@admin_required
def usuario_novo():
    role = request.form.get("role", "user")
    if role == "admin" and not auth_service.eh_dono(g.usuario["user_id"]):
        abort(403)
    if role not in ("admin", "user"):
        abort(400)
    auth_service.cadastrar_usuario(request.form, role=role, ator=g.usuario)
    flash("Usuário criado.", "success")
    return _voltar()


@admin_bp.post("/usuario/<user_id>/perfil")
@admin_required
def usuario_perfil(user_id):
    return _executar_acao(
        lambda: auth_service.definir_role(user_id, request.form.get("role", ""), g.usuario),
        "Perfil atualizado.",
    )


@admin_bp.post("/usuario/<user_id>/status")
@admin_required
def usuario_status(user_id):
    if request.form.get("ativo") not in {"0", "1"}:
        abort(400)
    return _executar_acao(
        lambda: auth_service.definir_status(user_id, request.form.get("ativo") == "1", g.usuario),
        "Status atualizado.",
    )


@admin_bp.route("/usuario/<user_id>/editar", methods=["GET", "POST"])
@admin_required
def usuario_editar(user_id):
    alvo = auth_service.buscar_usuario(user_id)
    if not alvo:
        abort(404)
    if alvo.get("role") == "admin" and not auth_service.eh_dono(g.usuario["user_id"]):
        abort(403)
    if request.method == "POST":
        try:
            auth_service.atualizar_perfil(user_id, request.form, ator=g.usuario)
            flash("Usuário atualizado.", "success")
            return _voltar()
        except FormularioInvalido as erro:
            flash(str(erro), "error")
            return render_template("admin_editar.html", usuario=auth_service.usuario_publico(alvo)), 400
    return render_template("admin_editar.html", usuario=auth_service.usuario_publico(alvo))
