"""Rotas públicas: GET /, GET /sobre, POST /calcular (nada é gravado no Firestore)."""
from flask import Blueprint, flash, render_template, request

from config import settings
from services import saude_service
from utils import validacao
from utils.erros import FormularioInvalido

public_bp = Blueprint("public", __name__)


@public_bp.get("/")
def index():
    return render_template("index.html", resultado=None, valores={})


@public_bp.get("/sobre")
def sobre():
    return render_template("sobre.html")


@public_bp.post("/calcular")
def calcular():
    valores = {k: request.form.get(k, "") for k in ("peso", "altura", "idade", "sexo")}
    resultado = None
    try:
        peso = validacao.medida("peso", valores["peso"])
        altura = validacao.medida("altura", valores["altura"])
        idade = validacao.inteiro(valores["idade"], settings.IDADE_MINIMA, settings.IDADE_MAXIMA, "Idade")
        sexo = validacao.sexo(valores["sexo"])
        resultado = saude_service.calcular_metricas(peso, altura, idade, sexo)
    except FormularioInvalido as erro:
        flash(str(erro), "error")
        return render_template("index.html", resultado=None, valores=valores), 400
    return render_template("index.html", resultado=resultado, valores=valores)
