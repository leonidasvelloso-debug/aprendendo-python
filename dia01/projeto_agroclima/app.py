import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import io
import json
from shapely import wkt
from src.motor_agroclima import inicializar_gee, processar_lote_csv

# 1. Configuração da página
st.set_page_config(
    page_title="AgroClima Analytics v2.1 | Inteligência Geoespacial",
    page_icon="🛰️",
    layout="wide"
)

st.title("🛰️ AgroClima Analytics — Auditoria Agrícola e Climática (v2.1)")
st.markdown("Verificação automatizada de eventos climáticos, vigor vegetativo (Sentinel-2) e balanço hídrico (CHIRPS / ERA5-Land).")

# Verifica conexão com Google Earth Engine no ambiente local
gee_ativo = inicializar_gee()

# 2. Barra Lateral
st.sidebar.header("⚙️ Painel de Controle")
if gee_ativo:
    st.sidebar.success("🟢 Google Earth Engine Conectado (VS Code)")
else:
    st.sidebar.warning("🟡 Modo Offline / Demonstração (GEE não autenticado)")

modo_operacao = st.sidebar.radio(
    "Selecione o conjunto de dados:",
    ["Base Demonstrativa do Portfólio (Pública)", "Upload de Planilha CSV com Polígonos (WKT)"]
)

arquivo_csv = None
if modo_operacao == "Upload de Planilha CSV com Polígonos (WKT)":
    arquivo_csv = st.sidebar.file_uploader("Carregar CSV (separado por ;)", type=["csv"])

limite_linhas = st.sidebar.slider("Limite de talhões para processar por vez:", min_value=1, max_value=50, value=5)
cliente_nome = st.sidebar.text_input("Cliente / Instituição (para o Laudo):", value="Consultoria AgroAmbiental Modelo")

# Função segura para ler CSV em UTF-8 ou Latin-1 (padrão Excel Brasil)
def ler_csv_seguro(fonte):
    try:
        return pd.read_csv(fonte, sep=";", encoding="utf-8")
    except UnicodeDecodeError:
        if hasattr(fonte, "seek"):
            fonte.seek(0)
        return pd.read_csv(fonte, sep=";", encoding="latin1")

# Carregamento da base
caminho_demo = "dia01/projeto_agroclima/data/talhoes_portfolio_demo.csv"
if arquivo_csv is not None:
    df_entrada = ler_csv_seguro(arquivo_csv)
else:
    try:
        df_entrada = ler_csv_seguro(caminho_demo)
    except Exception:
        st.error("Arquivo de demonstração não encontrado em data/talhoes_portfolio_demo.csv.")
        st.stop()

# 3. Abas Principais
aba_auditoria, aba_mapa, aba_laudo = st.tabs([
    "🛰️ Triagem Satélite & Clima",
    "🗺️ Mapa dos Talhões (Polígonos)",
    "📄 Laudo Técnico Consolidado"
])

with aba_auditoria:
    st.subheader(f"Operações Carregadas: {len(df_entrada)} registros (mostrando até {limite_linhas})")
    st.dataframe(df_entrada.drop(columns=["GT_GEOMETRIA"], errors="ignore").head(limite_linhas), width="stretch")

    if st.button("🚀 Executar Verificação Ambiental (Sentinel-2 + CHIRPS + ERA5)", type="primary"):
        if not gee_ativo:
            st.error("Autentique o Earth Engine no terminal (`earthengine authenticate`) antes de rodar a consulta em nuvem.")
        else:
            barra = st.progress(0.0, text="Consultando satélites e reanálises climáticas...")
            df_resultado = processar_lote_csv(
                df_entrada,
                limite=limite_linhas,
                progress_callback=lambda p: barra.progress(p, text=f"Processando talhões... {int(p*100)}%")
            )
            barra.empty()
            st.session_state["df_resultado"] = df_resultado
            st.success("Triagem concluída com sucesso!")

    if "df_resultado" in st.session_state:
        res = st.session_state["df_resultado"]
        st.divider()
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Talhões Analisados", len(res))
        c2.metric("Chuva Média no Evento", f"{res['Chuva_Evento_mm'].dropna().mean():.1f} mm" if res['Chuva_Evento_mm'].notna().any() else "N/D")
        c3.metric("NDVI Médio no Evento", f"{res['NDVI_Evento'].dropna().mean():.2f}" if res['NDVI_Evento'].notna().any() else "N/D")
        c4.metric("Temp. Mínima Extrema", f"{res['Temp_Min_Evento_C'].dropna().min():.1f} °C" if res['Temp_Min_Evento_C'].notna().any() else "N/D")

        st.subheader("📋 Resultado da Verificação por Talhão")
        st.dataframe(res.drop(columns=["GEOMETRIA_WKT"], errors="ignore"), width="stretch")

        # Exportação em Excel e CSV
        col_ex1, col_ex2 = st.columns(2)
        with col_ex1:
            st.download_button(
                "⬇️ Baixar Resultado Completo (CSV)",
                data=res.drop(columns=["GEOMETRIA_WKT"], errors="ignore").to_csv(index=False, sep=";").encode("utf-8-sig"),
                file_name="resultado_triagem_agroclima.csv",
                mime="text/csv"
            )
        with col_ex2:
            buffer_xlsx = io.BytesIO()
            with pd.ExcelWriter(buffer_xlsx, engine="openpyxl") as writer:
                res.drop(columns=["GEOMETRIA_WKT"], errors="ignore").to_excel(writer, index=False, sheet_name="Triagem_AgroClima")
            st.download_button(
                "📊 Baixar Planilha Formatada (Excel .xlsx)",
                data=buffer_xlsx.getvalue(),
                file_name="resultado_triagem_agroclima.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

with aba_mapa:
    st.subheader("Visualização Espacial dos Talhões Analisados")
    df_mapa_src = st.session_state.get("df_resultado", df_entrada.head(limite_linhas)).copy()
    
    features = []
    lats, lons = [], []
    for idx, row in df_mapa_src.iterrows():
        wkt_str = row.get("GEOMETRIA_WKT") or row.get("GT_GEOMETRIA")
        if pd.notna(wkt_str):
            poly = wkt.loads(wkt_str)
            if poly.has_z:
                poly = wkt.loads(wkt.dumps(poly, output_dimension=2))
            centroide = poly.centroid
            lats.append(centroide.y)
            lons.append(centroide.x)
            id_op = f"{row.get('ID_Operacao') or row.get('#REF_BACEN')}_G{idx+1}"
            features.append({
                "type": "Feature",
                "id": id_op,
                "geometry": json.loads(json.dumps(poly.__geo_interface__)),
                "properties": {"ID": id_op}
            })
            df_mapa_src.loc[idx, "ID_Plot"] = id_op

    if features:
        geojson_data = {"type": "FeatureCollection", "features": features}
        cor_col = "Diagnostico_Climatico" if "Diagnostico_Climatico" in df_mapa_src.columns else "NOME_EVENTO"
        fig_mapa = px.choropleth_map(
            df_mapa_src,
            geojson=geojson_data,
            locations="ID_Plot",
            color=cor_col,
            map_style="open-street-map",
            center={"lat": float(np.mean(lats)), "lon": float(np.mean(lons))},
            zoom=4,
            opacity=0.65,
            height=500
        )
        fig_mapa.update_layout(margin=dict(l=0, r=0, t=10, b=0))
        st.plotly_chart(fig_mapa, width="stretch")

with aba_laudo:
    st.subheader("Relatório Executivo para Entrega ao Cliente")
    if "df_resultado" not in st.session_state:
        st.info("Execute a verificação na primeira aba para gerar o laudo técnico consolidado.")
    else:
        res = st.session_state["df_resultado"]
        html_relatorio = f"""
        <html><body style="font-family: Arial, sans-serif; margin: 30px; color: #222;">
        <h2 style="color: #1b5e20; border-bottom: 2px solid #2ca02c; padding-bottom: 8px;">
            RELATÓRIO DE TRIAGEM AGROCLIMÁTICA E SENSORIAMENTO REMOTO
        </h2>
        <p><strong>Solicitante:</strong> {cliente_nome} | <strong>Total de Talhões Avaliados:</strong> {len(res)}</p>
        <p><strong>Bases Utilizadas:</strong> Sentinel-2 SR (10m), CHIRPS Daily (Climatologia 5 anos), ERA5-Land e OpenLandMap.</p>
        {res.drop(columns=["GEOMETRIA_WKT"], errors="ignore").to_html(index=False, border=1)}
        <p style="font-size: 11px; color: #666; margin-top: 25px;">
            Nota Técnica: Este diagnóstico automatizado apoia a triagem remota e não substitui vistoria agronômica de campo.
        </p>
        </body></html>
        """
        st.iframe(html_relatorio, height=450)
        st.download_button(
            "📄 Baixar Laudo Técnico (HTML / Imprimir PDF)",
            data=html_relatorio.encode("utf-8"),
            file_name="laudo_triagem_geoespacial.html",
            mime="text/html"
        )
