"""Rotas @login_required: /dashboard, /perfil, /historico/novo, /metas e mídia das fotos."""
import re
import logging

from flask import (Blueprint, Response, abort, flash, g, redirect, render_template,
                   request, session, url_for)

from config import settings
from utils.erros import FormularioInvalido, InfraestruturaIndisponivel
from services import auth_service, saude_service, storage_service, tracking_service
from utils import validacao
from utils.decorators import login_required
from utils.tempo import formatar_br
from services.painel import resumo

user_bp = Blueprint("user", __name__)
_CAMINHO_FOTO = re.compile(
    r"^uploads/evolucao/(?P<uid>usr-[0-9a-f]{16})/hist_[A-Za-z0-9_\-]+\.(jpg|jpeg|png|webp)$")


def _voltar():
    return redirect(url_for("user.dashboard"))


@user_bp.get("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html", **_contexto_painel(g.usuario))


def _contexto_painel(usuario):
    uid = usuario["user_id"]
    registros = tracking_service.listar_historico(uid)
    metas = tracking_service.metas_com_progresso(tracking_service.listar_metas(uid), registros)
    timeline = []
    for registro in reversed(registros):
        periodo = registro["periodicidade"]
        timeline.append(dict(registro, data_br=formatar_br(registro["data_registro"]),
                             periodicidade_nome=settings.PERIODICIDADES.get(periodo, periodo)))
    return dict(extra=resumo(timeline), usuario=auth_service.usuario_publico(usuario), timeline=timeline,
                ultimo=registros[-1] if registros else None,
                peso_ideal=saude_service.peso_ideal(usuario["altura"]), metas=metas,
                dados_grafico=tracking_service.dados_grafico(registros, metas))


@user_bp.post("/historico/novo")
@login_required
def historico_novo():
    usuario = g.usuario
    peso = validacao.medida("peso", request.form.get("peso"))
    periodo = validacao.periodicidade(request.form.get("periodicidade"))
    observacoes = request.form.get("observacoes", "")
    if len(observacoes) > 300:
        raise FormularioInvalido("Use até 300 caracteres nas observações.")
    arquivo = request.files.get("foto")
    if not arquivo or not arquivo.filename:
        raise FormularioInvalido("A foto é obrigatória em cada medição.")
    uid = usuario["user_id"]
    metricas = saude_service.calcular_metricas(peso, usuario["altura"], usuario["idade"], usuario["sexo"])
    identificador = tracking_service.novo_historico_id(uid)
    caminho, dados = storage_service.preparar_foto(arquivo, uid, identificador)
    doc = tracking_service.preparar_medicao(uid, identificador, metricas, periodo, caminho, observacoes)
    storage_service.salvar_foto(caminho, dados)
    try:
        tracking_service.registrar_medicao(doc)
    except Exception as erro:
        # Um timeout pode ocorrer depois da confirmação no servidor.
        _compensar(doc)
        if isinstance(erro, FormularioInvalido):
            raise
        if isinstance(erro, ValueError):
            raise InfraestruturaIndisponivel() from None
        raise
    flash("Medição e foto salvas com sucesso.", "success")
    return _voltar()


def _compensar(doc):
    try:
        existe = tracking_service.registro_existe(doc["historico_id"])
        if existe is False:
            storage_service.remover_foto(doc["url_foto"])
    except Exception as erro:
        logging.warning("Não foi possível confirmar a compensação (%s)", type(erro).__name__)


@user_bp.post("/metas")
@login_required
def metas_nova():
    uid = g.usuario["user_id"]
    tracking_service.criar_meta(uid, request.form, tracking_service.listar_historico(uid))
    flash("Meta adicionada.", "success")
    return _voltar()


@user_bp.post("/metas/<meta_id>/alternar")
@login_required
def metas_alternar(meta_id):
    tracking_service.alternar_meta(g.usuario["user_id"], meta_id)
    flash("Meta atualizada.", "success")
    return _voltar()


@user_bp.post("/metas/<meta_id>/excluir")
@login_required
def metas_excluir(meta_id):
    tracking_service.excluir_meta(g.usuario["user_id"], meta_id)
    flash("Meta removida.", "success")
    return _voltar()


@user_bp.route("/perfil", methods=["GET", "POST"])
@login_required
def perfil():
    if request.method == "POST":
        auth_service.atualizar_perfil(g.usuario["user_id"], request.form)
        flash("Perfil atualizado.", "success")
        return redirect(url_for("user.perfil"))
    return render_template("profile.html", usuario=auth_service.usuario_publico(g.usuario),
                           membro_desde=formatar_br(g.usuario.get("data_cadastro", "")),
                           dono=auth_service.eh_dono(g.usuario["user_id"]))


@user_bp.post("/perfil/desativar")
@login_required
def perfil_desativar():
    """Soft delete: ativo = False + session.clear()."""
    auth_service.desativar_conta(g.usuario["user_id"])
    session.clear()
    flash("Conta desativada. Para reativá-la, procure um administrador.", "success")
    return redirect(url_for("public.index"))


@user_bp.get("/midia/<path:caminho>")
@login_required
def midia(caminho):
    """Entrega fotos guardadas no Firestore/Storage (inclusive as locais)."""
    m = _CAMINHO_FOTO.fullmatch(caminho)
    if not m:
        abort(404)
    if m.group("uid") != g.usuario["user_id"]:
        abort(403)
    foto = storage_service.ler_foto(caminho)
    if not foto:
        abort(404)
    dados, mime = foto
    return Response(dados, mimetype=mime, headers={"Cache-Control": "private, no-store"})


@user_bp.get("/historico.csv")
@login_required
def exportar():
    import csv
    import io

    saida = io.StringIO()
    campos = ("data_registro", "peso", "imc", "percentual_gordura")
    tabela = csv.DictWriter(saida, fieldnames=campos, extrasaction="ignore", delimiter=";")
    tabela.writeheader()
    tabela.writerows(tracking_service.listar_historico(g.usuario["user_id"]))
    return Response(saida.getvalue().encode("utf-8-sig"), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=historico.csv"})

