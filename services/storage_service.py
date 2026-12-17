"""Armazenamento das fotos corporais.

Em todos os modos o documento do histórico guarda o MESMO caminho relativo:
    uploads/evolucao/<user_id>/<historico_id>.<ext>
O que muda é onde os bytes ficam:
  local     -> arquivo em static/uploads/evolucao/<user_id>/ (desenvolvimento e Render)
  firestore -> coleção 'fotos' (sobrevive a reinícios; para sistemas sem disco persistente)
  storage   -> Firebase Storage
"""
import io
import logging

from config import settings
from utils.erros import FormularioInvalido
from config.firebase_config import get_bucket, get_db
from utils.tempo import agora_str

_FORMATO = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}
_MIME = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


def extensao_do_arquivo(nome: str) -> str:
    ext = nome.rsplit(".", 1)[-1].lower() if nome and "." in nome else ""
    if ext not in settings.EXTENSOES_PERMITIDAS:
        raise FormularioInvalido("Formato de foto inválido. Use JPG, JPEG, PNG ou WEBP.")
    return ext


def mimetype_de(caminho: str) -> str:
    return _MIME.get(caminho.rsplit(".", 1)[-1].lower(), "application/octet-stream")


def _processar(arquivo, formato: str, lado_max: int, qualidade: int) -> bytes:
    """Valida que é mesmo uma imagem, corrige a rotação, remove metadados (EXIF) e reduz o tamanho."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        arquivo.stream.seek(0)
        with Image.open(arquivo.stream) as img:
            if img.format != _FORMATO[extensao_do_arquivo(arquivo.filename)] or img.width * img.height > 25_000_000:
                raise FormularioInvalido("Imagem inválida ou grande demais.")
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB") if formato == "JPEG" else img.convert("RGBA" if "A" in img.mode else "RGB")
            img.thumbnail((lado_max, lado_max))
            saida = io.BytesIO()
            img.save(saida, format=formato, quality=qualidade)
            return saida.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError, ValueError):
        raise FormularioInvalido("O arquivo enviado não é uma imagem válida.") from None


def preparar_foto(arquivo, user_id: str, historico_id: str):
    """Valida e recodifica em memória antes de qualquer gravação."""
    ext = extensao_do_arquivo(arquivo.filename)
    backend = settings.STORAGE_BACKEND
    if backend == "firestore":
        ext = "jpg"  # documentos do Firestore têm limite de 1 MiB: sempre JPEG reduzido
        dados = b""
        for qualidade in (80, 70, 60, 50, 40):
            dados = _processar(arquivo, "JPEG", 1280, qualidade)
            if len(dados) <= 800_000:
                break
        else:
            raise FormularioInvalido("A foto é pesada demais. Envie uma imagem menor.")
    else:
        dados = _processar(arquivo, _FORMATO[ext], 1600, 85)

    url_relativa = f"{settings.UPLOAD_URL_PREFIX}/{user_id}/{historico_id}.{ext}"
    return url_relativa, dados


def salvar_foto(url_relativa, dados):
    backend = settings.STORAGE_BACKEND
    _, _, user_id, nome = url_relativa.split("/")
    historico_id, ext = nome.rsplit(".", 1)
    if backend == "local":
        pasta = settings.UPLOAD_BASE_DIR / user_id
        pasta.mkdir(parents=True, exist_ok=True)
        with (pasta / nome).open("xb") as destino:
            try:
                destino.write(dados)
                destino.flush()
            except OSError:
                destino.close()
                remover_foto(url_relativa)
                raise
    elif backend == "firestore":
        get_db().collection("fotos").document(historico_id).create(
            {"historico_id": historico_id, "user_id": user_id, "content_type": _MIME[ext],
             "dados": dados, "data_registro": agora_str()}
        )
    else:
        get_bucket().blob(url_relativa).upload_from_string(dados, content_type=_MIME[ext], if_generation_match=0)


def ler_foto(url_relativa: str):
    """(bytes, mimetype) para os modos que não usam /static; None se não existir."""
    mime = mimetype_de(url_relativa)
    if settings.STORAGE_BACKEND == "firestore":
        historico_id = url_relativa.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        snap = get_db().collection("fotos").document(historico_id).get()
        if not snap.exists:
            return None
        foto = snap.to_dict()
        if foto.get("user_id") != url_relativa.split("/")[2]:
            return None
        return bytes(foto["dados"]), mime
    if settings.STORAGE_BACKEND == "storage":
        blob = get_bucket().blob(url_relativa)
        return (blob.download_as_bytes(), mime) if blob.exists() else None
    arquivo = settings.STATIC_DIR / url_relativa
    return (arquivo.read_bytes(), mime) if arquivo.is_file() else None


def remover_foto(url_relativa: str) -> None:
    """Limpeza best-effort quando o registro da medição falha depois do upload."""
    try:
        if settings.STORAGE_BACKEND == "local":
            (settings.STATIC_DIR / url_relativa).unlink(missing_ok=True)
        elif settings.STORAGE_BACKEND == "firestore":
            get_db().collection("fotos").document(url_relativa.rsplit("/", 1)[-1].rsplit(".", 1)[0]).delete()
        else:
            get_bucket().blob(url_relativa).delete()
    except Exception as erro:
        logging.error("Falha na limpeza de imagem (%s)", type(erro).__name__)
