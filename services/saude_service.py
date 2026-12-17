"""Cálculos de saúde: IMC, faixa de peso ideal e % de gordura (Deurenberg).

Estimativas educacionais para adultos; não substituem avaliação profissional.
"""


def calcular_imc(peso: float, altura: float) -> float:
    return peso / (altura ** 2)


def classificar_imc(imc: float) -> str:
    """Classificação da OMS."""
    if imc < 18.5:
        return "Magreza"
    if imc < 25:
        return "Normal"
    if imc < 30:
        return "Sobrepeso"
    return "Obesidade"


def peso_ideal(altura: float) -> tuple[float, float]:
    """Faixa de peso (kg) correspondente ao IMC normal (18,5 a 24,9) para a altura."""
    return round(18.5 * altura ** 2, 1), round(24.9 * altura ** 2, 1)


def calcular_gordura(imc: float, idade: int, sexo: int) -> float:
    """Deurenberg: %G = 1,20*IMC + 0,23*idade - 10,8*sexo - 5,4  (sexo: 1 homem, 0 mulher)."""
    return 1.20 * imc + 0.23 * idade - 10.8 * sexo - 5.4


# Limites superiores (exclusivos) de cada faixa, por sexo (referência ACE).
_FAIXAS_GORDURA = {
    1: ((6, "Essencial"), (14, "Atlético"), (18, "Fitness"), (25, "Aceitável")),
    0: ((14, "Essencial"), (21, "Atlético"), (25, "Fitness"), (32, "Aceitável")),
}


def classificar_gordura(gordura: float, sexo: int) -> str:
    for limite, nome in _FAIXAS_GORDURA[sexo]:
        if gordura < limite:
            return nome
    return "Obesidade"


def calcular_metricas(peso: float, altura: float, idade: int, sexo: int) -> dict:
    imc = calcular_imc(peso, altura)
    gordura = calcular_gordura(imc, idade, sexo)
    minimo, maximo = peso_ideal(altura)
    fora_da_faixa = not 0 <= gordura <= 100  # a fórmula não é confiável nos extremos
    return {
        "peso": round(peso, 2),
        "altura": round(altura, 2),
        "imc": round(imc, 2),
        "classificacao_imc": classificar_imc(imc),
        "percentual_gordura": None if fora_da_faixa else round(gordura, 2),
        "classificacao_gordura": "Indisponível" if fora_da_faixa else classificar_gordura(gordura, sexo),
        "peso_ideal_min": minimo,
        "peso_ideal_max": maximo,
    }
