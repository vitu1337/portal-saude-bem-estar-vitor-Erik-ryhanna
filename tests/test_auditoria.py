"""Regressões com dados de adultos fictícios, sem comunicação externa."""
import os
import warnings
from unittest.mock import patch, MagicMock

from google.api_core import exceptions as api
from google.auth.credentials import AnonymousCredentials
from google.cloud import firestore
from config import firebase_config as firebase, settings
from services import auth_service, tracking_service as tracking, storage_service
from tests.test_app import Base, png_bytes
from utils import validacao
from utils.erros import FormularioInvalido, ConfiguracaoInvalida


class Auditoria(Base):
    def setUp(self):
        super().setUp()
        self.c = self.novo_cliente()
        self.uid = "usr-" + "f" * 16
        self.db.collection("usuarios").document(self.uid).set(dict(
            user_id=self.uid, nome="Teste", email="teste@example.org", ativo=True,
            idade=30, sexo=1, altura=1.75, role="admin"))
        with self.c.session_transaction() as s:
            s["user_id"] = self.uid

    def test_json_invalido(self):
        firebase.set_db(None)
        with patch.dict(os.environ, {"FIREBASE_CREDENTIALS_JSON": "{incompleto"}):
            c = self.novo_cliente()
            for resp in (self.entrar(c, "a@example.org"), self.cadastrar(c, "a@example.org")):
                self.assertEqual(resp.status_code, 503)
                self.assertIn("JSON", resp.text)
                self.assertNotIn("incompleto", resp.text)
                self.assertNotIn("Expecting", resp.text)

    def test_credencial_invalida(self):
        with patch.dict(os.environ, {"FIREBASE_CREDENTIALS_JSON": "{}"}):
            with self.assertRaisesRegex(ConfiguracaoInvalida, "Credencial inválida"):
                firebase._carregar_credenciais()

    def test_arquivo_ausente(self):
        with patch.object(settings, "BASE_DIR", self.tmp), patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ConfiguracaoInvalida, "não foi configurado"):
                firebase._carregar_credenciais()
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = "ausente.json"
            with self.assertRaisesRegex(ConfiguracaoInvalida, "não encontrado"):
                firebase._carregar_credenciais()

    def test_servico(self):
        for falha, texto in [(api.Forbidden, "permissão"), (api.DeadlineExceeded, "comunicação"),
                             (api.ServiceUnavailable, "temporariamente")]:
            with patch.object(auth_service, "get_db", side_effect=falha("interno")):
                r = self.entrar(self.novo_cliente(), "a@example.org")
                self.assertEqual(r.status_code, 503)
                self.assertIn(texto, r.text)
                self.assertNotIn("interno", r.text)

    def test_publicas_sem_banco(self):
        with patch.object(auth_service, "get_db") as banco:
            for rota in ("/", "/sobre", "/login"):
                self.assertEqual(self.novo_cliente().get(rota).status_code, 200)
            banco.assert_not_called()

    def test_formularios_invalidos(self):
        self.assertEqual(self.post(self.novo_cliente(), "/login", email="").status_code, 400)
        self.assertEqual(self.post(self.c, "/calcular", peso="NaN").status_code, 400)
        self.assertEqual(self.post(self.c, "/admin/usuario/xyz/status").status_code, 400)
        self.assertEqual(self.post(self.c, "/metas/ausente/excluir").status_code, 404)
        self.assertEqual(self.medicao(self.c, foto=b"x" * settings.MAX_UPLOAD_BYTES).status_code, 413)

    def test_filtros_sdk(self):
        cliente = firestore.Client(project="demo-teste", credentials=AnonymousCredentials())
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            with patch("services.auth_service.get_db", return_value=cliente), patch(
                    "services.tracking_service.get_db", return_value=cliente), patch.object(
                    firestore.Query, "stream", return_value=iter(())):
                self.assertIsNone(auth_service.buscar_por_email("teste@example.org"))
                self.assertEqual(tracking.listar_historico(self.uid), [])
                self.assertEqual(tracking.listar_metas(self.uid), [])
        cliente.close()

    def test_limites(self):
        for tipo, limites in (("peso", (20, 500)), ("gordura", (0, 100))):
            for n in limites:
                self.assertEqual(validacao.medida(tipo, str(n)), n)
            for n in ("", None, "abc", "-1", "nan", "inf", "2,3.4", "1_0",
                      str(limites[0]-1), str(limites[1]+1)):
                with self.assertRaises(FormularioInvalido):
                    validacao.medida(tipo, n)
        self.assertEqual(validacao.medida("peso", "70,5"), 70.5)

    def test_metas_invalidas(self):
        for tipo, alvo, data in [("peso","19",""), ("gordura","101",""), ("algo","40",""),
                                ("peso","70","2026-02-29"), ("peso","70","2026-2-1")]:
            r = self.post(self.c, "/metas", tipo=tipo, titulo="Exemplo", valor_alvo=alvo, prazo=data)
            self.assertEqual(r.status_code, 400)
        self.assertFalse(self.db.dump("metas"))

    def test_progresso(self):
        for inicial, valores, esperado in [(70,[70],100),(70,[71],0),(70,[],0),
                                            (None,[70],100),(None,[80,75],50),
                                            (80,[69],100),(60,[71],100),(60,[58],0),
                                            (None,[None],0)]:
            meta = dict(tipo="peso", valor_inicial=inicial, valor_alvo=70)
            self.assertEqual(tracking.progresso_meta(meta, [{"peso": v} for v in valores]), esperado)
            self.assertEqual(tracking.progresso_meta(dict(meta, concluida=True), []), 100)

    def test_reabrir(self):
        self.post(self.c, "/metas", titulo="Teste", tipo="peso", valor_alvo="70")
        mid = next(iter(self.db.dump("metas")))
        for estado in (True, False):
            self.post(self.c, f"/metas/{mid}/alternar")
            self.assertIs(self.db.dump("metas")[mid]["concluida"], estado)

    def test_validacao_antes_da_gravacao(self):
        with patch.object(storage_service, "salvar_foto") as salvar:
            for dados in (dict(obs="a"*301), dict(peso="19"), dict(periodicidade="anual")):
                self.assertEqual(self.medicao(self.c, foto=png_bytes(), **dados).status_code, 400)
            salvar.assert_not_called()

    def test_compensacao_tres_modos(self):
        for modo in ("local", "firestore", "storage"):
            settings.STORAGE_BACKEND = modo
            bucket = MagicMock()
            with patch.object(storage_service, "get_bucket", return_value=bucket), patch.object(
                    tracking, "registrar_medicao", side_effect=ValueError("interno")):
                resp = self.medicao(self.c, foto=png_bytes())
                self.assertEqual(resp.status_code, 503)
                self.assertNotIn("interno", resp.text)
                self.assertFalse(list(self.tmp.rglob("*.png")))
                self.assertFalse(self.db.dump("fotos"))
                if modo == "storage":
                    bucket.blob.return_value.delete.assert_called_once()

    def test_timeout_apos_confirmacao(self):
        registrar = tracking.registrar_medicao

        def confirmar(doc):
            registrar(doc)
            raise api.DeadlineExceeded("teste")

        with patch.object(tracking, "registrar_medicao", side_effect=confirmar):
            self.assertEqual(self.medicao(self.c, foto=png_bytes()).status_code, 503)
        doc, = self.db.dump("historico_medidas").values()
        self.assertTrue((self.tmp / doc["url_foto"]).is_file())

    def test_confirmacao_incerta(self):
        with patch.object(tracking, "registrar_medicao", side_effect=RuntimeError()), patch.object(
                tracking, "registro_existe", side_effect=RuntimeError()):
            self.assertEqual(self.medicao(self.c, foto=png_bytes()).status_code, 503)
        self.assertTrue(list(self.tmp.rglob("*.png")))

    def test_falha_limpeza(self):
        with patch.object(tracking, "registrar_medicao", side_effect=FormularioInvalido("Inválido")), patch.object(
                storage_service, "remover_foto", side_effect=OSError("interno")), self.assertLogs(level="WARNING") as logs:
            self.assertEqual(self.medicao(self.c, foto=png_bytes()).status_code, 400)
        self.assertNotIn("interno", str(logs.output))

    def test_falha_upload(self):
        with patch.object(storage_service, "salvar_foto", side_effect=OSError()):
            self.assertEqual(self.medicao(self.c, foto=png_bytes()).status_code, 503)
        self.assertFalse(self.db.dump("historico_medidas"))

    def test_porta(self):
        with patch.dict(os.environ, {"PORT": ""}):
            self.assertEqual(settings.porta(), 5002)
            os.environ["PORT"] = "9100"
            self.assertEqual(settings.porta(), 9100)

    def test_sem_dados_validos(self):
        meta = dict(tipo="peso", valor_alvo=70, valor_inicial=80)
        for registros in (None, [], [{}], [{"peso": float("nan")}]):
            self.assertEqual(tracking.progresso_meta(meta, registros), 0)

    def test_permissoes_invalidas(self):
        self.db.collection("config").document("bootstrap").set(dict(admin_inicial=self.uid))
        for sufixo, dados in [("perfil", dict(role="user")), ("status", dict(ativo="0"))]:
            r = self.post(self.c, f"/admin/usuario/{self.uid}/{sufixo}", **dados)
            self.assertEqual(r.status_code, 403)
        self.assertEqual(self.post(self.c, "/admin/usuario/xyz/status", ativo="1").status_code, 404)

    def test_pagina_sobre(self):
        pagina = self.novo_cliente().get("/sobre")
        self.assertIn("Aurora Saúde", pagina.text)
        self.assertNotIn("Contribuições individuais a registrar", pagina.text)

    def test_csv_isolado(self):
        import csv
        self.medicao(self.c, peso="71,5", foto=png_bytes())
        self.db.collection("historico_medidas").document("outro").set(
            dict(user_id="outro", peso=99, data_registro="2020-01-01"))
        dados = self.c.get("/historico.csv").data.decode("utf-8-sig")
        linhas = list(csv.reader(dados.splitlines(), delimiter=";"))
        self.assertEqual(linhas[0], ["data_registro", "peso", "imc", "percentual_gordura"])
        self.assertEqual(len(linhas), 2)
        self.assertEqual(linhas[1][1], "71.5")
