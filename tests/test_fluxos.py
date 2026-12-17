import io
import json
from pathlib import Path
from PIL import Image
from tests.test_app import Base, png_bytes


class Fluxos(Base):
    def test_formatos_e_saida(self):
        c = self.novo_cliente()
        self.cadastrar(c, "teste@example.org")
        self.entrar(c, "teste@example.org")
        self.medicao(c, foto=png_bytes(), nome="nome.jpg")
        self.assertFalse(self.db.dump("historico_medidas"))
        for ext, formato in zip(("jpg", "jpeg", "png", "webp"), ("JPEG", "JPEG", "PNG", "WEBP")):
            foto = io.BytesIO()
            Image.new("RGB", (50, 50)).save(foto, formato)
            self.medicao(c, foto=foto.getvalue(), nome="teste." + ext)
        self.assertEqual(len(self.db.dump("historico_medidas")), 4)
        for doc in self.db.dump("historico_medidas").values():
            self.assertEqual(c.get("/static/" + doc["url_foto"]).status_code, 404)
            self.assertEqual(c.get("/static/css/../" + doc["url_foto"]).status_code, 404)
            self.assertEqual(c.get("/midia/" + doc["url_foto"]).status_code, 200)
        self.assertEqual(self.post(c, "/logout").status_code, 302)
        self.assertEqual(c.get("/dashboard").status_code, 302)

    def test_deploy(self):
        self.assertEqual(Path("Procfile").read_text().strip(), "web: gunicorn app:app")
        self.assertEqual(json.loads(Path("vercel.json").read_text())["rewrites"][0]["destination"], "/app.py")
        self.assertIn("gunicorn", Path("requirements.txt").read_text())

    def test_falha_banco(self):
        from unittest.mock import patch
        with patch("services.auth_service.get_db", side_effect=RuntimeError("offline")):
            self.assertEqual(self.entrar(self.novo_cliente(), "teste@example.org").status_code, 503)
