import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ["SECRET_KEY"] = "chave-de-teste-" + "x" * 32

from PIL import Image  # noqa: E402

from app import create_app  # noqa: E402
from config import settings  # noqa: E402
from config.firebase_config import set_db  # noqa: E402
from services import auth_service  # noqa: E402
from tests.fake_firestore import FakeDB  # noqa: E402


def png_bytes(cor=(200, 60, 60), tamanho=(120, 160)):
    buf = io.BytesIO()
    Image.new("RGB", tamanho, cor).save(buf, "PNG")
    return buf.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        # Os testes comuns não dependem do token real do arquivo .env.
        patcher = patch.object(settings, "ADMIN_SETUP_TOKEN", "")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.db = FakeDB()
        set_db(self.db)
        self.tmp = Path(tempfile.mkdtemp())
        self._antigos = (settings.STATIC_DIR, settings.UPLOAD_BASE_DIR, settings.STORAGE_BACKEND)
        settings.STATIC_DIR = self.tmp
        settings.UPLOAD_BASE_DIR = self.tmp / "uploads" / "evolucao"
        settings.STORAGE_BACKEND = "local"
        self.app = create_app()
        self.app.config["TESTING"] = True

    def tearDown(self):
        settings.STATIC_DIR, settings.UPLOAD_BASE_DIR, settings.STORAGE_BACKEND = self._antigos
        shutil.rmtree(self.tmp, ignore_errors=True)

    # --- helpers ---
    def novo_cliente(self):
        return self.app.test_client()

    def post(self, c, url, **dados):
        with c.session_transaction() as s:
            s.setdefault("csrf_token", "tok-teste")
            token = s["csrf_token"]
        return c.post(url, data={"csrf_token": token, **dados})

    def cadastrar(self, c, email, nome="Fulano", senha="senha-segura-1", idade="30", sexo="1", altura="1.75"):
        return self.post(c, "/register", nome=nome, email=email, senha=senha, idade=idade, sexo=sexo, altura=altura)

    def entrar(self, c, email, senha="senha-segura-1"):
        return self.post(c, "/login", email=email, senha=senha)

    def cliente_logado(self, email):
        c = self.novo_cliente()
        self.assertEqual(self.entrar(c, email).status_code, 302)
        return c

    def medicao(self, c, peso="70.5", periodicidade="mensal", foto=None, nome="foto.png", obs="em jejum"):
        with c.session_transaction() as s:
            s.setdefault("csrf_token", "tok-teste")
            token = s["csrf_token"]
        dados = {"csrf_token": token, "peso": peso, "periodicidade": periodicidade, "observacoes": obs}
        if foto is not None:
            dados["foto"] = (io.BytesIO(foto), nome)
        return c.post("/historico/novo", data=dados, content_type="multipart/form-data")


class AdminPrimeiroUsuario(Base):
    def test_primeiro_cadastro_vira_admin_e_demais_sao_user(self):
        c = self.novo_cliente()
        self.assertEqual(self.cadastrar(c, "dono@x.com", nome="Dono").status_code, 302)
        self.assertEqual(self.cadastrar(c, "b@x.com", nome="B").status_code, 302)
        self.assertEqual(auth_service.buscar_por_email("dono@x.com")["role"], "admin")
        self.assertEqual(auth_service.buscar_por_email("b@x.com")["role"], "user")
        self.assertTrue(auth_service.eh_dono(auth_service.buscar_por_email("dono@x.com")["user_id"]))

    def test_email_duplicado_no_primeiro_cadastro_nao_trava_o_bootstrap(self):
        c = self.novo_cliente()
        self.cadastrar(c, "dono@x.com")
        r = self.cadastrar(c, "dono@x.com")
        self.assertEqual(r.status_code, 400)
        self.assertIn("já cadastrado", r.get_data(as_text=True))
        self.assertEqual(sum(u["role"] == "admin" for u in auth_service.listar_usuarios()), 1)

    def test_falha_ao_criar_primeiro_usuario_libera_o_bootstrap(self):
        c = self.novo_cliente()
        r = self.cadastrar(c, "a@x.com", idade="17")  # inválido, falha antes de reservar o bootstrap
        self.assertEqual(r.status_code, 400)
        self.cadastrar(c, "b@x.com")
        self.assertEqual(auth_service.buscar_por_email("b@x.com")["role"], "admin")

    def test_erro_inesperado_ao_criar_o_primeiro_usuario_devolve_o_bootstrap(self):
        from services import auth_service as a
        from tests.fake_firestore import FakeTransaction
        original = FakeTransaction.create
        def quebrado(self, ref, dados):
            original(self, ref, dados)
            if "admin_inicial" in dados:
                raise RuntimeError("Firestore fora do ar")
        FakeTransaction.create = quebrado
        try:
            with self.assertRaises(RuntimeError):
                a.cadastrar_usuario(dict(nome="A", email="a@x.com", senha="senha-segura-1", idade="30", sexo="1", altura="1.7"))
        finally:
            FakeTransaction.create = original
        self.assertEqual(self.db.dump("config"), {})
        self.cadastrar(self.novo_cliente(), "b@x.com")
        self.assertEqual(a.buscar_por_email("b@x.com")["role"], "admin")

    def test_somente_o_dono_promove_e_rebaixa(self):
        c = self.novo_cliente()
        self.cadastrar(c, "dono@x.com")
        self.cadastrar(c, "a@x.com")
        self.cadastrar(c, "b@x.com")
        uid_a = auth_service.buscar_por_email("a@x.com")["user_id"]
        uid_b = auth_service.buscar_por_email("b@x.com")["user_id"]
        uid_dono = auth_service.buscar_por_email("dono@x.com")["user_id"]

        dono = self.cliente_logado("dono@x.com")
        self.post(dono, f"/admin/usuario/{uid_a}/perfil", role="admin")
        self.assertEqual(auth_service.buscar_usuario(uid_a)["role"], "admin")

        # admin promovido não promove ninguém nem mexe no dono
        a = self.cliente_logado("a@x.com")
        self.assertEqual(a.get("/admin/dashboard").status_code, 200)
        self.post(a, f"/admin/usuario/{uid_b}/perfil", role="admin")
        self.assertEqual(auth_service.buscar_usuario(uid_b)["role"], "user")
        self.post(a, f"/admin/usuario/{uid_dono}/perfil", role="user")
        self.post(a, f"/admin/usuario/{uid_dono}/status", ativo="0")
        self.assertEqual(auth_service.buscar_usuario(uid_dono)["role"], "admin")
        self.assertTrue(auth_service.buscar_usuario(uid_dono)["ativo"])

        # nem o próprio dono rebaixa ou desativa o dono
        self.post(dono, f"/admin/usuario/{uid_dono}/perfil", role="user")
        self.post(dono, f"/admin/usuario/{uid_dono}/status", ativo="0")
        self.assertEqual(auth_service.buscar_usuario(uid_dono)["role"], "admin")
        self.assertTrue(auth_service.buscar_usuario(uid_dono)["ativo"])

        # rebaixado perde o acesso ao painel imediatamente (sem novo login)
        self.post(dono, f"/admin/usuario/{uid_a}/perfil", role="user")
        self.assertEqual(a.get("/admin/dashboard").status_code, 403)

    def test_admin_comum_desativa_user_mas_nao_admin(self):
        c = self.novo_cliente()
        for e in ("dono@x.com", "a@x.com", "b@x.com"):
            self.cadastrar(c, e)
        uid_a = auth_service.buscar_por_email("a@x.com")["user_id"]
        uid_b = auth_service.buscar_por_email("b@x.com")["user_id"]
        uid_dono = auth_service.buscar_por_email("dono@x.com")["user_id"]
        dono = self.cliente_logado("dono@x.com")
        self.post(dono, f"/admin/usuario/{uid_a}/perfil", role="admin")
        a = self.cliente_logado("a@x.com")
        self.post(a, f"/admin/usuario/{uid_b}/status", ativo="0")
        self.assertFalse(auth_service.buscar_usuario(uid_b)["ativo"])
        self.post(dono, f"/admin/usuario/{uid_a}/status", ativo="1")
        self.post(a, f"/admin/usuario/{uid_dono}/status", ativo="0")
        self.assertTrue(auth_service.buscar_usuario(uid_dono)["ativo"])

    def test_usuario_comum_recebe_403_no_admin(self):
        c = self.novo_cliente()
        self.cadastrar(c, "dono@x.com")
        self.cadastrar(c, "u@x.com")
        u = self.cliente_logado("u@x.com")
        self.assertEqual(u.get("/admin/dashboard").status_code, 403)
        self.assertEqual(u.get("/admin").status_code, 403)

    def test_dono_cria_admin_pelo_painel_e_admin_comum_nao(self):
        c = self.novo_cliente()
        self.cadastrar(c, "dono@x.com")
        dono = self.cliente_logado("dono@x.com")
        base = dict(nome="Novo", senha="senha-segura-1", idade="25", sexo="0", altura="1.65")
        self.post(dono, "/admin/usuario/novo", email="novo-admin@x.com", role="admin", **base)
        self.assertEqual(auth_service.buscar_por_email("novo-admin@x.com")["role"], "admin")
        adm = self.cliente_logado("novo-admin@x.com")
        self.post(adm, "/admin/usuario/novo", email="outro@x.com", role="admin", **base)
        self.assertIsNone(auth_service.buscar_por_email("outro@x.com"))
        self.post(adm, "/admin/usuario/novo", email="comum@x.com", role="user", **base)
        self.assertEqual(auth_service.buscar_por_email("comum@x.com")["role"], "user")


class Autenticacao(Base):
    def setUp(self):
        super().setUp()
        self.cadastrar(self.novo_cliente(), "dono@x.com")
        self.cadastrar(self.novo_cliente(), "u@x.com", nome="Maykol")

    def test_senha_guardada_com_pbkdf2_e_nunca_nos_templates(self):
        h = auth_service.buscar_por_email("u@x.com")["senha_hash"]
        self.assertTrue(h.startswith("pbkdf2:sha256"))
        c = self.cliente_logado("u@x.com")
        for url in ("/dashboard", "/perfil"):
            self.assertNotIn("pbkdf2", c.get(url).get_data(as_text=True))

    def test_login_errado_mantem_email_e_retorna_401(self):
        c = self.novo_cliente()
        r = self.entrar(c, "u@x.com", senha="errada-errada")
        self.assertEqual(r.status_code, 401)
        self.assertIn('value="u@x.com"', r.get_data(as_text=True))

    def test_sessao_guarda_apenas_campos_permitidos(self):
        c = self.cliente_logado("u@x.com")
        with c.session_transaction() as s:
            self.assertEqual(set(s) - {"csrf_token", "_permanent"}, {"user_id", "nome", "email", "role"})

    def test_dashboard_sem_login_redireciona_e_api_json_da_401(self):
        c = self.novo_cliente()
        r = c.get("/dashboard")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/login"))
        self.assertEqual(c.get("/dashboard", headers={"Accept": "application/json"}).status_code, 401)

    def test_conta_desativada_nao_entra_e_sessao_ativa_cai(self):
        c = self.cliente_logado("u@x.com")
        uid = auth_service.buscar_por_email("u@x.com")["user_id"]
        self.db.collection("usuarios").document(uid).update({"ativo": False})
        self.assertEqual(c.get("/dashboard").status_code, 302)
        r = self.entrar(self.novo_cliente(), "u@x.com")
        self.assertEqual(r.status_code, 401)
        self.assertIn("desativada", r.get_data(as_text=True))

    def test_autodesativacao_soft_delete(self):
        c = self.cliente_logado("u@x.com")
        r = self.post(c, "/perfil/desativar")
        self.assertEqual(r.status_code, 302)
        self.assertFalse(auth_service.buscar_por_email("u@x.com")["ativo"])
        self.assertEqual(c.get("/dashboard").status_code, 302)

    def test_dono_nao_pode_se_desativar(self):
        c = self.cliente_logado("dono@x.com")
        self.post(c, "/perfil/desativar")
        self.assertTrue(auth_service.buscar_por_email("dono@x.com")["ativo"])

    def test_perfil_edita_dados_e_troca_senha(self):
        c = self.cliente_logado("u@x.com")
        self.post(c, "/perfil", nome="Maykol S", idade="26", sexo="1", altura="1,80", nova_senha="outra-senha-9", senha_atual="senha-segura-1")
        u = auth_service.buscar_por_email("u@x.com")
        self.assertEqual((u["nome"], u["idade"], u["altura"]), ("Maykol S", 26, 1.8))
        self.assertEqual(self.entrar(self.novo_cliente(), "u@x.com", "outra-senha-9").status_code, 302)

    def test_post_sem_csrf_e_recusado(self):
        c = self.novo_cliente()
        self.assertEqual(c.post("/login", data={"email": "u@x.com", "senha": "senha-segura-1"}).status_code, 400)

    def test_rota_math_removida(self):
        self.assertEqual(self.novo_cliente().get("/math").status_code, 404)


class CalculadoraPublica(Base):
    def test_calcula_sem_gravar_no_firestore(self):
        c = self.novo_cliente()
        r = self.post(c, "/calcular", peso="70", altura="1,75", idade="30", sexo="1")
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn("22.86", html)
        self.assertIn("18.13", html)
        self.assertIn("56.7", html)
        self.assertEqual(self.db._cols.get("historico_medidas", {}), {})
        self.assertEqual(self.db._cols.get("usuarios", {}), {})

    def test_valor_invalido_mostra_erro(self):
        r = self.post(self.novo_cliente(), "/calcular", peso="abc", altura="1.75", idade="30", sexo="1")
        self.assertIn("informe um número", r.get_data(as_text=True))


class MedicoesEFotos(Base):
    def setUp(self):
        super().setUp()
        self.cadastrar(self.novo_cliente(), "dono@x.com")
        self.cadastrar(self.novo_cliente(), "u@x.com", altura="1.75", idade="25", sexo="1")
        self.uid = auth_service.buscar_por_email("u@x.com")["user_id"]
        self.c = self.cliente_logado("u@x.com")

    def test_medicao_salva_foto_na_pasta_do_usuario_com_o_id_do_historico(self):
        r = self.medicao(self.c, foto=png_bytes())
        self.assertEqual(r.status_code, 302)
        (doc,) = self.db.dump("historico_medidas").values()
        self.assertEqual(doc["user_id"], self.uid)
        self.assertEqual(doc["peso"], 70.5)
        self.assertEqual(doc["imc"], 23.02)
        self.assertEqual(doc["classificacao_imc"], "Normal")
        self.assertEqual(doc["periodicidade"], "mensal")
        self.assertEqual(doc["url_foto"], f"uploads/evolucao/{self.uid}/{doc['historico_id']}.png")
        self.assertTrue(doc["historico_id"].startswith(f"hist_{self.uid}_"))
        self.assertTrue((settings.UPLOAD_BASE_DIR / self.uid / f"{doc['historico_id']}.png").is_file())
        self.assertIn(doc["url_foto"], self.c.get("/dashboard").get_data(as_text=True))
        self.app.static_folder = str(self.tmp)
        r = self.c.get("/static/" + doc["url_foto"])
        self.assertEqual(r.status_code, 404)
        r = self.c.get("/midia/" + doc["url_foto"])
        self.assertEqual((r.status_code, r.mimetype), (200, "image/png"))

    def test_foto_obrigatoria(self):
        self.medicao(self.c, foto=None)
        self.assertEqual(self.db.dump("historico_medidas"), {})

    def test_extensao_invalida_e_arquivo_que_nao_e_imagem(self):
        self.medicao(self.c, foto=png_bytes(), nome="foto.gif")
        self.medicao(self.c, foto=b"<script>alert(1)</script>", nome="foto.png")
        self.assertEqual(self.db.dump("historico_medidas"), {})
        self.assertFalse(settings.UPLOAD_BASE_DIR.exists() and any(settings.UPLOAD_BASE_DIR.rglob("*.png")))

    def test_periodicidade_invalida(self):
        self.medicao(self.c, foto=png_bytes(), periodicidade="anual")
        self.assertEqual(self.db.dump("historico_medidas"), {})

    def test_historico_so_aparece_para_o_dono(self):
        self.medicao(self.c, foto=png_bytes(), obs="segredo-do-maykol")
        outro = self.novo_cliente()
        self.cadastrar(outro, "v@x.com")
        v = self.cliente_logado("v@x.com")
        self.assertNotIn("segredo-do-maykol", v.get("/dashboard").get_data(as_text=True))
        self.assertIn("segredo-do-maykol", self.c.get("/dashboard").get_data(as_text=True))

    def test_backend_firestore_guarda_foto_e_so_o_titular_acessa(self):
        settings.STORAGE_BACKEND = "firestore"
        self.medicao(self.c, foto=png_bytes((10, 200, 10), (900, 1200)), nome="eu.PNG")
        (doc,) = self.db.dump("historico_medidas").values()
        self.assertTrue(doc["url_foto"].endswith(".jpg"))
        self.assertIn(doc["historico_id"], self.db.dump("fotos"))
        self.assertEqual(self.db.dump("fotos")[doc["historico_id"]]["user_id"], self.uid)
        url = "/midia/" + doc["url_foto"]
        r = self.c.get(url)
        self.assertEqual((r.status_code, r.mimetype), (200, "image/jpeg"))
        self.assertIn("/midia/", self.c.get("/dashboard").get_data(as_text=True))
        self.cadastrar(self.novo_cliente(), "v@x.com")
        self.assertEqual(self.cliente_logado("v@x.com").get(url).status_code, 403)
        self.assertEqual(self.cliente_logado("dono@x.com").get(url).status_code, 403)
        self.assertEqual(self.novo_cliente().get(url).status_code, 302)
        self.assertEqual(self.c.get("/midia/uploads/evolucao/../../app.py").status_code, 404)

    def test_metas_progresso_alternar_e_excluir(self):
        self.medicao(self.c, peso="80", foto=png_bytes())
        self.post(self.c, "/metas", titulo="Chegar a 70 kg", tipo="peso", valor_alvo="70", prazo="2027-02-01")
        (meta,) = self.db.dump("metas").values()
        self.assertEqual((meta["user_id"], meta["valor_alvo"], meta["valor_inicial"]), (self.uid, 70.0, 80.0))
        self.medicao(self.c, peso="75", foto=png_bytes())
        html = self.c.get("/dashboard").get_data(as_text=True)
        self.assertIn("50% concluído", html)
        self.post(self.c, f"/metas/{meta['meta_id']}/alternar")
        self.assertTrue(self.db.dump("metas")[meta["meta_id"]]["concluida"])
        # outro usuário não mexe na meta alheia
        self.cadastrar(self.novo_cliente(), "v@x.com")
        v = self.cliente_logado("v@x.com")
        self.post(v, f"/metas/{meta['meta_id']}/excluir")
        self.assertIn(meta["meta_id"], self.db.dump("metas"))
        self.post(self.c, f"/metas/{meta['meta_id']}/excluir")
        self.assertEqual(self.db.dump("metas"), {})

    def test_dados_do_grafico_levam_so_metas_ativas(self):
        self.medicao(self.c, peso="80", foto=png_bytes())
        self.post(self.c, "/metas", titulo="Meta A", tipo="gordura", valor_alvo="15")
        self.post(self.c, "/metas", titulo="Meta B", tipo="peso", valor_alvo="70")
        b = next(m for m in self.db.dump("metas").values() if m["titulo"] == "Meta B")
        self.post(self.c, f"/metas/{b['meta_id']}/alternar")
        html = self.c.get("/dashboard").get_data(as_text=True)
        self.assertIn("Meta A", html.split('id="dados-grafico"')[1])
        self.assertNotIn("Meta B", html.split('id="dados-grafico"')[1].split("</script>")[0])


class PaginasPublicas(Base):
    def test_paginas_renderizam(self):
        c = self.novo_cliente()
        for url in ("/", "/sobre", "/login", "/register"):
            self.assertEqual(c.get(url).status_code, 200, url)

    def test_header_muda_com_a_sessao(self):
        c = self.novo_cliente()
        self.assertIn("Entrar", c.get("/").get_data(as_text=True))
        self.cadastrar(c, "dono@x.com")
        logado = self.cliente_logado("dono@x.com")
        html = logado.get("/").get_data(as_text=True)
        self.assertIn("Meu Painel", html)
        self.assertIn(">Admin<", html)
        self.assertIn("Sair", html)


class RevisaoSeguranca(Base):
    def test_bootstrap_concorrente(self):
        from concurrent.futures import ThreadPoolExecutor
        def criar(n):
            return auth_service.cadastrar_usuario(dict(nome="Teste", email=f"teste{n}@x.com", senha="senha-segura-1", idade="30", sexo="1", altura="1.7"))
        with ThreadPoolExecutor(max_workers=4) as pool:
            contas = list(pool.map(criar, range(4)))
        self.assertEqual(sum(c["role"] == "admin" for c in contas), 1)
        self.assertEqual(auth_service.admin_inicial_id(), next(c["user_id"] for c in contas if c["role"] == "admin"))

    def test_editar_email_preserva_id_e_login(self):
        self.cadastrar(self.novo_cliente(), "dono@x.com")
        self.cadastrar(self.novo_cliente(), "u@x.com")
        uid = auth_service.buscar_por_email("u@x.com")["user_id"]
        c = self.cliente_logado("u@x.com")
        self.post(c, "/perfil", nome="Teste", email="novo@x.com", idade="30", sexo="1", altura="1.7", senha_atual="senha-segura-1")
        self.assertIsNone(auth_service.buscar_por_email("u@x.com"))
        self.assertEqual(auth_service.buscar_por_email("novo@x.com")["user_id"], uid)
        self.assertEqual(self.entrar(self.novo_cliente(), "novo@x.com").status_code, 302)
        self.post(c, "/perfil", nome="Teste", email="dono@x.com", idade="30", sexo="1", altura="1.7", senha_atual="senha-segura-1")
        self.assertEqual(auth_service.buscar_usuario(uid)["email"], "novo@x.com")

    def test_token_bootstrap(self):
        from unittest.mock import patch
        with patch.object(settings, "ADMIN_SETUP_TOKEN", "teste-privado"):
            self.assertEqual(self.cadastrar(self.novo_cliente(), "intruso@x.com").status_code, 400)
            c = self.novo_cliente()
            self.assertEqual(self.post(c, "/register", nome="Dono", email="dono@x.com", senha="senha-segura-1", idade="30", sexo="1", altura="1.7", setup_token="teste-privado").status_code, 302)
            self.assertEqual(auth_service.buscar_por_email("dono@x.com")["role"], "admin")
            self.assertEqual(self.cadastrar(self.novo_cliente(), "u@x.com").status_code, 302)


class CadastroCodigoTests(Base):
    def test_codigo_apenas_no_primeiro_cadastro_e_login_do_segundo(self):
        from unittest.mock import patch
        with patch.object(settings, "ADMIN_SETUP_TOKEN", "teste-privado"):
            c = self.novo_cliente()
            self.assertIn('name="setup_token"', c.get("/register").get_data(as_text=True))
            self.assertEqual(self.cadastrar(c, "dono@x.com").status_code, 400)
            self.assertEqual(self.post(c, "/register", nome="Dono", email="dono@x.com", senha="senha-segura-1", idade="30", sexo="1", altura="1.7", setup_token="teste-privado").status_code, 302)
            self.assertNotIn('name="setup_token"', c.get("/register").get_data(as_text=True))
            self.assertEqual(self.cadastrar(c, "segundo@x.com").status_code, 302)
            erro = self.cadastrar(c, "segundo@x.com")
            self.assertEqual(erro.status_code, 400)
            self.assertNotIn('name="setup_token"', erro.get_data(as_text=True))
            self.assertEqual(len(self.db.dump("usuarios")), 2)
            self.assertEqual(self.entrar(c, "segundo@x.com").status_code, 302)
            with c.session_transaction() as sessao:
                self.assertEqual(sessao["role"], "user")
