import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go

# 1. Configuração da página
st.set_page_config(
    page_title="AgroClima Analytics | Monitoramento Territorial",
    page_icon="🌱",
    layout="wide"
)

st.title("🌱 AgroClima Analytics — Monitoramento Agrícola e Climático")
st.markdown("Painel demonstrativo de análise meteorológica, déficit hídrico e vigor vegetativo (NDVI) para apoio à decisão no agronegócio.")

# 2. Função para gerar dados públicos/simulados realistas
@st.cache_data
def carregar_dados_exemplo():
    np.random.seed(42)
    datas = pd.date_range(start="2025-10-01", end="2026-03-31", freq="D")
    municipios = ["Paragominas - PA", "Sorriso - MT", "Rio Verde - GO", "Luís Eduardo Magalhães - BA"]
    
    registros = []
    for mun in municipios:
        base_chuva = 8.5 if "PA" in mun or "MT" in mun else 6.5
        chuva = np.maximum(0, np.random.gamma(shape=0.8, scale=base_chuva, size=len(datas)))
        mascara_veranico = (datas.month == 1) & (datas.day <= 20)
        chuva[mascara_veranico] = chuva[mascara_veranico] * 0.1
        
        temp_media = np.random.normal(loc=27.5, scale=1.8, size=len(datas))
        et0 = np.random.normal(loc=4.8, scale=0.7, size=len(datas))
        
        dias_ciclo = np.arange(len(datas))
        ndvi = 0.25 + 0.60 * np.exp(-((dias_ciclo - 95) ** 2) / (2 * 40 ** 2)) + np.random.normal(0, 0.02, len(datas))
        ndvi = np.clip(ndvi, 0.15, 0.92)
        
        df_mun = pd.DataFrame({
            "Data": datas,
            "Municipio": mun,
            "Precipitacao_mm": np.round(chuva, 1),
            "Temp_Media_C": np.round(temp_media, 1),
            "ET0_mm": np.round(et0, 1),
            "NDVI": np.round(ndvi, 3)
        })
        registros.append(df_mun)
        
    return pd.concat(registros, ignore_index=True)

# 3. Barra Lateral (Controles e Upload de Planilha de Cliente)
st.sidebar.header("⚙️ Configurações e Dados")
arquivo_csv = st.sidebar.file_uploader(
    "Carregar planilha do cliente (CSV)", 
    type=["csv"],
    help="O CSV deve conter colunas: Data, Municipio, Precipitacao_mm, Temp_Media_C, ET0_mm, NDVI"
)

if arquivo_csv is not None:
    df = pd.read_csv(arquivo_csv, parse_dates=["Data"])
    st.sidebar.success("Base do cliente carregada!")
else:
    df = carregar_dados_exemplo()
    st.sidebar.info("Exibindo base pública demonstrativa (Safra 2025/2026).")

municipio_selecionado = st.sidebar.selectbox(
    "Selecione o Município:",
    options=df["Municipio"].unique()
)

df_filtrado = df[df["Municipio"] == municipio_selecionado].copy()
df_filtrado["Balanco_Hidrico_mm"] = df_filtrado["Precipitacao_mm"] - df_filtrado["ET0_mm"]
df_filtrado["Chuva_Acumulada_mm"] = df_filtrado["Precipitacao_mm"].cumsum()

# Filtro de período
data_min = df_filtrado["Data"].min().date()
data_max = df_filtrado["Data"].max().date()
periodo = st.sidebar.date_input("Período da Safra:", value=(data_min, data_max), min_value=data_min, max_value=data_max)

if len(periodo) == 2:
    df_filtrado = df_filtrado[(df_filtrado["Data"].dt.date >= periodo[0]) & (df_filtrado["Data"].dt.date <= periodo[1])]

# 4. Indicadores Principais (KPIs)
col1, col2, col3, col4 = st.columns(4)

chuva_total = df_filtrado["Precipitacao_mm"].sum()
temp_med = df_filtrado["Temp_Media_C"].mean()
saldo_hidrico = df_filtrado["Balanco_Hidrico_mm"].sum()
ndvi_max = df_filtrado["NDVI"].max()

col1.metric("🌧️ Precipitação Acumulada", f"{chuva_total:,.1f} mm")
col2.metric("🌡️ Temperatura Média", f"{temp_med:.1f} °C")
col3.metric("💧 Saldo Hídrico (P - ET0)", f"{saldo_hidrico:,.1f} mm", delta="Superávit" if saldo_hidrico >= 0 else "Déficit")
col4.metric("🛰️ Pico de Vigor (NDVI)", f"{ndvi_max:.2f}")

st.divider()

# 5. Gráficos Interativos
graf1, graf2 = st.columns(2)

with graf1:
    st.subheader("Distribuição Diária de Chuvas (mm)")
    fig_chuva = px.bar(
        df_filtrado, x="Data", y="Precipitacao_mm",
        labels={"Precipitacao_mm": "Chuva (mm)", "Data": "Data"},
        color_discrete_sequence=["#1f77b4"]
    )
    fig_chuva.update_layout(height=380, margin=dict(l=20, r=20, t=30, b=20))
    st.plotly_chart(fig_chuva, width="stretch")

with graf2:
    st.subheader("Curva Fenológica (NDVI)")
    fig_ndvi = go.Figure()
    fig_ndvi.add_trace(go.Scatter(
        x=df_filtrado["Data"], y=df_filtrado["NDVI"],
        mode="lines", name="NDVI (Vigor Vegetativo)",
        line=dict(color="#2ca02c", width=3)
    ))
    fig_ndvi.update_layout(
        height=380, margin=dict(l=20, r=20, t=30, b=20),
        yaxis_title="Índice NDVI", xaxis_title="Data"
    )
    st.plotly_chart(fig_ndvi, width="stretch")

# 6. Tabela Resumo e Exportação
st.subheader("📋 Resumo Mensal para Relatório Técnico")
df_filtrado["Mes_Ano"] = df_filtrado["Data"].dt.to_period("M").astype(str)
resumo_mensal = df_filtrado.groupby("Mes_Ano").agg(
    Chuva_Total_mm=("Precipitacao_mm", "sum"),
    Temp_Media_C=("Temp_Media_C", "mean"),
    Saldo_Hidrico_mm=("Balanco_Hidrico_mm", "sum"),
    NDVI_Medio=("NDVI", "mean")
).reset_index().round(2)

st.dataframe(resumo_mensal, width="stretch")

csv_export = resumo_mensal.to_csv(index=False).encode("utf-8")
st.download_button(
    label="⬇️ Baixar Tabela Resumo (CSV para Excel/Relatório)",
    data=csv_export,
    file_name=f"diagnostico_agroclima_{municipio_selecionado.split(' ')[0].lower()}.csv",
    mime="text/csv"
)
