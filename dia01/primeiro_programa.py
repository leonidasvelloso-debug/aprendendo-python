# ==========================================
# PROJETO GEOIA
# Semana 1 - Dia 01
# Primeiro programa em Python
# ==========================================

# 1. Criando variáveis

municipio = "Marabá"
estado = "Pará"
ano = 2025

# 2. Criando uma lista de indicadores

indicadores = [
    "vegetacao",
    "agricultura",
    "area_urbana",
    "risco_climatico"
]

# 3. Criando um dicionário

dados = {
    "municipio": municipio,
    "estado": estado,
    "ano": ano,
    "area_km2": 614.0,
    "bioma": "Amazonia",
    "risco_climatico": "Em analise"
}

# 4. Criando uma segunda variável municipal

outro_municipio = "Parauapebas"

# 5. Apresentando os resultados

print("================================")
print("PAINEL GEOIA - ANALISE TERRITORIAL")
print("================================")

print("Municipio:", dados["municipio"])
print("Estado:", dados["estado"])
print("Ano:", dados["ano"])

print("Area:", dados["area_km2"], "km2")
print("Bioma:", dados["bioma"])

print("\nIndicadores disponiveis:")

for indicador in indicadores:
    print("-", indicador)

print("\nOutro municipio:", outro_municipio)

print("Risco climatico:", dados["risco_climatico"])

print("\nAnalise concluida!")


# =====================================
# AULA 02 - ESTRUTURAS CONDICIONAIS
# =====================================

precipitacao = 45

print("\nANALISE CLIMATICA")

if precipitacao < 30:
    print("Precipitacao baixa")
else:
    print("Precipitacao nao baixa")

temperatura = 12

print("\nANALISE CLIMATICA")

if temperatura < 15:
    print("temperatura baixa")
else:
    print("temperatura não baixa")