"""Cadastro, login e gestão da coleção 'usuarios'.

Regra do administrador: o PRIMEIRO usuário cadastrado vira administrador e é o "dono"
do sistema. Só ele promove ou rebaixa os demais, e ele nunca perde o acesso.

Atomicidade: transação Firestore para criar o usuário inicial e o bootstrap juntos.
IDs estáveis independentes do e-mail; consultas e gravações transacionais.
"""
import hashlib
import hmac
from uuid import uuid4
import re

from werkzeug.exceptions import Forbidden, NotFound
from werkzeug.security import check_password_hash, generate_password_hash

from google.cloud.firestore_v1.base_query import FieldFilter

from config import settings
from utils.erros import FormularioInvalido, LoginRecusado, ConfiguracaoInvalida
from config.firebase_config import get_db, executar_transacao
from utils import validacao
from utils.tempo import agora_str

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Hash falso para igualar o tempo de resposta quando o e-mail não existe.
_HASH_FALSO = generate_password_hash("senha-falsa-para-igualar-tempo", method="pbkdf2:sha256")


# --- Acesso ao Firestore ---------------------------------------------------------
def _usuarios():
    return get_db().collection("usuarios")


def _indice(email):
    """Uma chave por e-mail impede cadastros simultâneos com o mesmo endereço."""
    return get_db().collection("emails").document(hashlib.sha256(email.encode()).hexdigest())


def _bootstrap():
    return get_db().collection("config").document("bootstrap")


def normalizar_email(email) -> str:
    email = validacao.texto(email, "E-mail", 254).lower()
    if not EMAIL_RE.fullmatch(email):
        raise FormularioInvalido("E-mail inválido.")
    return email



def buscar_usuario(user_id: str):
    snap = _usuarios().document(user_id).get()
    return snap.to_dict() if snap.exists else None


def buscar_por_email(email: str):
    email = normalizar_email(email)
    resultados = list(_usuarios().where(filter=FieldFilter("email", "==", email)).limit(2).stream())
    if len(resultados) != 1:
        return None
    return resultados[0].to_dict()


def usuario_publico(usuario: dict) -> dict:
    """Nunca entregar senha_hash aos templates."""
    return {k: v for k, v in usuario.items() if k != "senha_hash"}


def admin_inicial_id():
    snap = _bootstrap().get()
    return snap.to_dict().get("admin_inicial") if snap.exists else None


def cadastro_exige_codigo() -> bool:
    """O código só aparece enquanto o bootstrap ainda não existe."""
    return bool(settings.ADMIN_SETUP_TOKEN) and not _bootstrap().get().exists


def eh_dono(user_id: str) -> bool:
    return user_id == admin_inicial_id()


# --- Validação --------------------------------------------------------------------
def _senha_valida(senha) -> str:
    if not isinstance(senha, str) or not settings.SENHA_MINIMA <= len(senha) <= 128:
        raise FormularioInvalido(f"A senha deve ter entre {settings.SENHA_MINIMA} e 128 caracteres.")
    return senha


def _dados_biometricos(form) -> dict:
    return {
        "idade": validacao.inteiro(form.get("idade"), settings.IDADE_MINIMA, settings.IDADE_MAXIMA, "Idade"),
        "sexo": validacao.sexo(form.get("sexo")),
        "altura": validacao.medida("altura", form.get("altura")),
    }


# --- Cadastro e login ---------------------------------------------------------------
def cadastrar_usuario(form, role=None, ator=None) -> dict:
    """Cria a conta. role=None -> cadastro público (o primeiro usuário vira admin)."""
    nome = validacao.texto(form.get("nome"), "Nome")
    email = normalizar_email(form.get("email"))
    senha = _senha_valida(form.get("senha"))
    biometria = _dados_biometricos(form)
    uid = "usr-" + uuid4().hex[:16]
    conta = {
        "user_id": uid, "nome": nome, "email": email,
        "senha_hash": generate_password_hash(senha, method="pbkdf2:sha256"),
        **biometria, "data_cadastro": agora_str(), "ativo": True,
    }
    def gravar(tx):
        bootstrap = _bootstrap()
        inicial = bootstrap.get(transaction=tx)
        existentes = list(_usuarios().where(filter=FieldFilter("email", "==", email)).limit(1).stream(transaction=tx))
        if existentes or _indice(email).get(transaction=tx).exists:
            raise FormularioInvalido("E-mail já cadastrado.")
        if not inicial.exists:
            if list(_usuarios().limit(1).stream(transaction=tx)):
                raise ConfiguracaoInvalida("Banco existente sem configuração do administrador inicial. Verifique o bootstrap com o responsável pelo Firebase.")
            if role is not None:
                raise FormularioInvalido("Crie primeiro a conta inicial pelo cadastro.")
            token = settings.ADMIN_SETUP_TOKEN
            if settings.EM_PRODUCAO and not token:
                raise ConfiguracaoInvalida("Cadastro inicial indisponível: configure ADMIN_SETUP_TOKEN.")
            if token and not hmac.compare_digest(token.encode(), str(form.get("setup_token", "")).encode()):
                raise FormularioInvalido("Código de configuração inicial inválido.")
            perfil = "admin"
        else:
            dono = inicial.to_dict().get("admin_inicial")
            if not dono or not _usuarios().document(dono).get(transaction=tx).exists:
                raise ConfiguracaoInvalida("Configuração do administrador inicial inconsistente.")
            if role is not None:
                atual = _usuarios().document(ator["user_id"]).get(transaction=tx).to_dict() if ator else None
                if not atual or not atual.get("ativo") or atual.get("role") != "admin" or (role == "admin" and ator["user_id"] != dono):
                    raise Forbidden("Sem permissão para criar esta conta.")
            perfil = role or "user"
            if perfil not in ("user", "admin"):
                raise FormularioInvalido("Perfil inválido.")
        registro = {**conta, "role": perfil}
        tx.create(_usuarios().document(uid), registro)
        tx.create(_indice(email), {"user_id": uid})
        if not inicial.exists:
            tx.create(bootstrap, {"admin_inicial": uid, "criado_em": agora_str()})
        return registro
    return executar_transacao(gravar)


def autenticar(email, senha) -> dict:
    """Retorna o usuário ou levanta LoginRecusado com mensagem genérica."""
    if not senha:
        raise FormularioInvalido("Informe a senha.")
    usuario = buscar_por_email(email)
    senha = senha if isinstance(senha, str) and len(senha) <= 128 else ""
    hash_ = usuario["senha_hash"] if usuario else _HASH_FALSO
    senha_ok = check_password_hash(hash_, senha)
    if not usuario or not senha_ok:
        raise LoginRecusado("E-mail ou senha inválidos.")
    if usuario.get("ativo") is not True:
        raise LoginRecusado("Esta conta está desativada. Procure um administrador.")
    return usuario


def dados_da_sessao(usuario: dict) -> dict:
    """Somente estes campos vão para o cookie assinado."""
    return {k: usuario[k] for k in ("user_id", "nome", "email", "role")}


# --- Perfil ---------------------------------------------------------------------------
def atualizar_perfil(user_id: str, form, ator=None) -> None:
    mudancas = {"nome": validacao.texto(form.get("nome"), "Nome"), **_dados_biometricos(form)}
    nova = form.get("nova_senha", "")
    if nova:
        mudancas["senha_hash"] = generate_password_hash(_senha_valida(nova), method="pbkdf2:sha256")
    def gravar(tx):
        ref = _usuarios().document(user_id)
        snap = ref.get(transaction=tx)
        if not snap.exists:
            raise NotFound()
        alvo = snap.to_dict()
        if ator is not None:
            dono = _bootstrap().get(transaction=tx).to_dict().get("admin_inicial")
            atual = _usuarios().document(ator["user_id"]).get(transaction=tx).to_dict() or {}
            if not atual.get("ativo") or atual.get("role") != "admin" or (alvo.get("role") == "admin" and ator["user_id"] != dono):
                raise Forbidden("Sem permissão para editar esta conta.")
        else:
            if not alvo.get("ativo"):
                raise Forbidden("Conta desativada.")
            if (nova or (form.get("email") and normalizar_email(form.get("email")) != alvo["email"])) and not check_password_hash(alvo["senha_hash"], str(form.get("senha_atual", ""))):
                raise FormularioInvalido("Confirme sua senha atual para alterar e-mail ou senha.")
        if "email" in form:
            email = normalizar_email(form.get("email"))
            existentes = list(_usuarios().where(filter=FieldFilter("email", "==", email)).limit(2).stream(transaction=tx))
            if any(x.id != user_id for x in existentes):
                raise FormularioInvalido("E-mail já cadastrado.")
            if email != alvo["email"]:
                if _indice(email).get(transaction=tx).exists:
                    raise FormularioInvalido("E-mail já cadastrado.")
                tx.create(_indice(email), {"user_id": user_id})
                tx.delete(_indice(alvo["email"]))
            mudancas["email"] = email
        tx.update(ref, mudancas)
    executar_transacao(gravar)


def desativar_conta(user_id: str) -> None:
    if eh_dono(user_id):
        raise Forbidden("O administrador inicial não pode ser desativado.")
    _usuarios().document(user_id).update({"ativo": False})


# --- Administração ------------------------------------------------------------------------
def listar_usuarios() -> list[dict]:
    itens = [usuario_publico(s.to_dict()) for s in _usuarios().stream()]
    return sorted(itens, key=lambda u: u.get("data_cadastro", ""))


def definir_status(alvo_id: str, ativo: bool, ator: dict) -> None:
    def gravar(tx):
        dono = _bootstrap().get(transaction=tx).to_dict().get("admin_inicial")
        alvo_ref = _usuarios().document(alvo_id)
        alvo = alvo_ref.get(transaction=tx).to_dict()
        atual = _usuarios().document(ator["user_id"]).get(transaction=tx).to_dict() or {}
        if not atual.get("ativo") or atual.get("role") != "admin":
            raise Forbidden("Sem permissão administrativa.")
        if not alvo:
            raise NotFound()
        if alvo_id == dono:
            raise Forbidden("O administrador inicial não pode ser desativado.")
        if alvo.get("role") == "admin" and ator["user_id"] != dono:
            raise Forbidden("Somente o administrador inicial gerencia outros administradores.")
        tx.update(alvo_ref, {"ativo": bool(ativo)})
    executar_transacao(gravar)


def definir_role(alvo_id: str, role: str, ator: dict) -> None:
    if role not in ("user", "admin"):
        raise FormularioInvalido("Perfil inválido.")
    def gravar(tx):
        dono = _bootstrap().get(transaction=tx).to_dict().get("admin_inicial")
        atual = _usuarios().document(ator["user_id"]).get(transaction=tx).to_dict() or {}
        if ator["user_id"] != dono or not atual.get("ativo") or atual.get("role") != "admin":
            raise Forbidden("Somente o administrador inicial pode alterar perfis.")
        if alvo_id == dono:
            raise Forbidden("O administrador inicial é sempre administrador.")
        ref = _usuarios().document(alvo_id)
        if not ref.get(transaction=tx).exists:
            raise NotFound()
        tx.update(ref, {"role": role})
    executar_transacao(gravar)
