from tests.test_app import Base, png_bytes
from services import auth_service, tracking_service
from config import settings


class Revisao(Base):
    def test_edicao_e_reativacao(self):
        c = self.novo_cliente()
        for email in ("admin@example.org", "pessoa@example.org"):
            self.cadastrar(c, email)
        self.entrar(c, "admin@example.org")
        uid = auth_service.buscar_por_email("pessoa@example.org")["user_id"]
        rota = f"/admin/usuario/{uid}"
        self.assertEqual(c.get(rota + "/editar").status_code, 200)
        self.post(c, rota + "/editar", nome="Ana", idade="40", sexo="0",
                  altura="1.60", email="pessoa@example.org")
        self.assertEqual(auth_service.buscar_usuario(uid)["nome"], "Ana")
        for ativo in (False, True):
            self.post(c, rota + "/status", ativo=str(int(ativo)))
            self.assertEqual(auth_service.buscar_usuario(uid)["ativo"], ativo)

    def test_periodos_e_ordem(self):
        c = self.novo_cliente()
        self.cadastrar(c, "exemplo@example.org")
        self.entrar(c, "exemplo@example.org")
        uid = auth_service.buscar_por_email("exemplo@example.org")["user_id"]
        for periodo in settings.PERIODICIDADES:
            self.medicao(c, periodicidade=periodo, foto=png_bytes())
        itens = tracking_service.listar_historico(uid)
        self.assertEqual([r["periodicidade"] for r in itens], list(settings.PERIODICIDADES))
        self.db.collection("historico_medidas").document(itens[-1]["historico_id"]).update(
            {"data_registro": "2000-01-01 00:00:00"})
        self.assertEqual(tracking_service.listar_historico(uid)[0]["periodicidade"], "mensal")
