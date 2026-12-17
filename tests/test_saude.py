import unittest

from services import saude_service as s


class SaudeTests(unittest.TestCase):
    def test_imc_e_classificacao(self):
        self.assertAlmostEqual(s.calcular_imc(70, 1.75), 22.857, places=3)
        self.assertEqual(s.classificar_imc(17), "Magreza")
        self.assertEqual(s.classificar_imc(22), "Normal")
        self.assertEqual(s.classificar_imc(27), "Sobrepeso")
        self.assertEqual(s.classificar_imc(31), "Obesidade")

    def test_deurenberg_homem_e_mulher(self):
        imc = s.calcular_imc(70, 1.75)
        self.assertAlmostEqual(s.calcular_gordura(imc, 30, 1), 18.13, places=2)
        self.assertAlmostEqual(s.calcular_gordura(imc, 30, 0), 28.93, places=2)

    def test_classificacao_gordura_por_sexo(self):
        self.assertEqual(s.classificar_gordura(4, 1), "Essencial")
        self.assertEqual(s.classificar_gordura(10, 1), "Atlético")
        self.assertEqual(s.classificar_gordura(16, 1), "Fitness")
        self.assertEqual(s.classificar_gordura(20, 1), "Aceitável")
        self.assertEqual(s.classificar_gordura(30, 1), "Obesidade")
        self.assertEqual(s.classificar_gordura(12, 0), "Essencial")
        self.assertEqual(s.classificar_gordura(22, 0), "Fitness")
        self.assertEqual(s.classificar_gordura(33, 0), "Obesidade")

    def test_peso_ideal(self):
        self.assertEqual(s.peso_ideal(1.75), (56.7, 76.3))

    def test_metricas_completas(self):
        m = s.calcular_metricas(70, 1.75, 30, 1)
        self.assertEqual(m["imc"], 22.86)
        self.assertEqual(m["classificacao_imc"], "Normal")
        self.assertEqual(m["percentual_gordura"], 18.13)
        self.assertEqual(m["classificacao_gordura"], "Aceitável")

    def test_gordura_fora_da_faixa_vira_indisponivel(self):
        m = s.calcular_metricas(25, 1.9, 18, 1)  # IMC muito baixo -> Deurenberg negativo
        self.assertIsNone(m["percentual_gordura"])
        self.assertEqual(m["classificacao_gordura"], "Indisponível")


if __name__ == "__main__":
    unittest.main()
