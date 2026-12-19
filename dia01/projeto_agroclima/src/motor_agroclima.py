import ee
import pandas as pd
from shapely import wkt
from datetime import datetime, timedelta

CONFIG = {
    "cloud_pixel_pct": 40,
    "climate_baseline_years": 5,
    "drought_rain_pct": 60.0,
    "excess_rain_pct": 150.0,
    "frost_temp_c": 3.0,
    "wind_ms": 15.0,
    "temp_range_c": 18.0,
    "disease_rh_pct": 80.0,
    "disease_temp_min_c": 18.0,
    "disease_temp_max_c": 30.0,
}

def inicializar_gee(project_id="axial-glow-494117-u3"):
    try:
        ee.Initialize(project=project_id)
        return True
    except Exception:
        return False

def _arredondar(valor, casas=1, invalido=-999):
    if valor is None or valor == invalido or valor == 999:
        return None
    try:
        return round(float(valor), casas)
    except Exception:
        return None

def _parse_data_br(texto_data, fallback):
    try:
        if pd.isna(texto_data) or len(str(texto_data).strip()) < 8:
            return fallback
        return datetime.strptime(str(texto_data).strip()[:10], "%d/%m/%Y")
    except Exception:
        return fallback

def analisar_janela_gee(geom_ee, start_dt, end_dt):
    """Executa a extração Sentinel-2, ERA5-Land, CHIRPS e OpenLandMap com proteção contra nulos."""
    start_str = start_dt.strftime("%Y-%m-%d")
    end_str = end_dt.strftime("%Y-%m-%d")

    # 1. Sentinel-2 (NDVI e BSI)
    def mask_s2(img):
        qa = img.select("QA60")
        mask = qa.bitwiseAnd(1 << 10).eq(0).And(qa.bitwiseAnd(1 << 11).eq(0))
        scaled = img.updateMask(mask).divide(10000)
        ndvi = scaled.normalizedDifference(["B8", "B4"]).rename("NDVI")
        bsi = scaled.expression(
            "((RED + SWIR1) - (NIR + BLUE)) / ((RED + SWIR1) + (NIR + BLUE))",
            {"RED": scaled.select("B4"), "SWIR1": scaled.select("B11"), "NIR": scaled.select("B8"), "BLUE": scaled.select("B2")}
        ).rename("BSI")
        return scaled.addBands([ndvi, bsi])

    s2 = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
          .filterDate(start_str, end_str)
          .filterBounds(geom_ee)
          .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", CONFIG["cloud_pixel_pct"]))
          .map(mask_s2))

    s2_count = s2.size().getInfo() or 0
    if s2_count > 0:
        stats_s2 = s2.select(["NDVI", "BSI"]).mean().reduceRegion(
            reducer=ee.Reducer.mean(), geometry=geom_ee, scale=10, maxPixels=1e9, bestEffort=True
        ).getInfo() or {}
        ndvi_medio = stats_s2.get("NDVI")
        bsi_medio = stats_s2.get("BSI")
    else:
        ndvi_medio, bsi_medio = None, None

    # 2. CHIRPS (Chuva acumulada e Climatologia de 5 anos)
    chirps = ee.ImageCollection("UCSB-CHG/CHIRPS/DAILY").filterBounds(geom_ee).select("precipitation")
    chuva_res = chirps.filterDate(start_str, end_str).sum().reduceRegion(
        reducer=ee.Reducer.mean(), geometry=geom_ee, scale=5566, maxPixels=1e9, bestEffort=True
    ).getInfo() or {}
    chuva_total = chuva_res.get("precipitation")

    chuvas_hist = []
    for ano in range(1, CONFIG["climate_baseline_years"] + 1):
        ref_s = (start_dt - timedelta(days=365 * ano)).strftime("%Y-%m-%d")
        ref_e = (end_dt - timedelta(days=365 * ano)).strftime("%Y-%m-%d")
        c_res = chirps.filterDate(ref_s, ref_e).sum().reduceRegion(
            reducer=ee.Reducer.mean(), geometry=geom_ee, scale=5566, maxPixels=1e9, bestEffort=True
        ).getInfo() or {}
        c_val = c_res.get("precipitation")
        if c_val is not None:
            chuvas_hist.append(float(c_val))

    chuva_clima = (sum(chuvas_hist) / len(chuvas_hist)) if chuvas_hist else 1.0
    chuva_pct_normal = ((float(chuva_total) / max(chuva_clima, 1.0)) * 100.0) if chuva_total is not None else None

    # 3. ERA5-Land (Temperatura, Umidade, Vento e Amplitude)
    era5 = ee.ImageCollection("ECMWF/ERA5_LAND/DAILY_AGGR").filterDate(start_str, end_str).filterBounds(geom_ee)
    era5_count = era5.size().getInfo() or 0

    if era5_count > 0:
        t_min = (era5.select("temperature_2m_min").min().subtract(273.15).reduceRegion(
            reducer=ee.Reducer.min(), geometry=geom_ee, scale=11132, maxPixels=1e9, bestEffort=True
        ).getInfo() or {}).get("temperature_2m_min")

        t_med = (era5.select("temperature_2m").mean().subtract(273.15).reduceRegion(
            reducer=ee.Reducer.mean(), geometry=geom_ee, scale=11132, maxPixels=1e9, bestEffort=True
        ).getInfo() or {}).get("temperature_2m")

        def calc_extras(img):
            t = img.select("temperature_2m").subtract(273.15)
            td = img.select("dewpoint_temperature_2m").subtract(273.15)
            svp = t.expression("0.6108 * exp((17.27 * T) / (T + 237.3))", {"T": t})
            avp = td.expression("0.6108 * exp((17.27 * Td) / (Td + 237.3))", {"Td": td})
            rh = avp.divide(svp).multiply(100).clamp(0, 100).rename("RH")
            wind = img.select("u_component_of_wind_10m").pow(2).add(img.select("v_component_of_wind_10m").pow(2)).sqrt().rename("wind")
            trange = img.select("temperature_2m_max").subtract(img.select("temperature_2m_min")).rename("trange")
            return rh.addBands([wind, trange])

        era5_extras = era5.map(calc_extras)
        rh_med = (era5_extras.select("RH").mean().reduceRegion(ee.Reducer.mean(), geom_ee, 11132, maxPixels=1e9, bestEffort=True).getInfo() or {}).get("RH")
        vento_max = (era5_extras.select("wind").max().reduceRegion(ee.Reducer.mean(), geom_ee, 11132, maxPixels=1e9, bestEffort=True).getInfo() or {}).get("wind")
        amp_max = (era5_extras.select("trange").max().reduceRegion(ee.Reducer.mean(), geom_ee, 11132, maxPixels=1e9, bestEffort=True).getInfo() or {}).get("trange")
    else:
        t_min, t_med, rh_med, vento_max, amp_max = None, None, None, None, None

    # 4. OpenLandMap (Solo)
    solo = (ee.Image("OpenLandMap/SOL/SOL_SAND-WFRACTION_USDA-3A1A1A_M/v02").select("b0").rename("sand")
            .addBands(ee.Image("OpenLandMap/SOL/SOL_CLAY-WFRACTION_USDA-3A1A1A_M/v02").select("b0").rename("clay")))
    tex = solo.reduceRegion(ee.Reducer.mean(), geom_ee, 250, maxPixels=1e9, bestEffort=True).getInfo() or {}
    areia = tex.get("sand") if tex.get("sand") is not None else -1
    argila = tex.get("clay") if tex.get("clay") is not None else -1
    textura = "Arenoso" if (areia >= 70 and argila < 15) else ("Argiloso" if argila >= 35 else "Textura média")

    return {
        "imagens_s2": s2_count,
        "ndvi_medio": _arredondar(ndvi_medio, 3),
        "bsi_medio": _arredondar(bsi_medio, 3),
        "chuva_mm": _arredondar(chuva_total, 1),
        "chuva_pct_normal": _arredondar(chuva_pct_normal, 1),
        "temp_media_c": _arredondar(t_med, 1),
        "temp_min_c": _arredondar(t_min, 1),
        "ur_media_pct": _arredondar(rh_med, 1),
        "vento_max_ms": _arredondar(vento_max, 1),
        "amplitude_temp_c": _arredondar(amp_max, 1),
        "textura_solo": textura
    }

def diagnosticar_operacao(evento_nome, evt, ciclo, pre_ndvi, pos_ndvi):
    """Aplica as regras de negócio para classificar a compatibilidade ambiental."""
    ev = str(evento_nome).lower()
    compatibilidade = "Requer análise complementar"

    if "seca" in ev:
        if evt["chuva_pct_normal"] is None:
            compatibilidade = "Sem cobertura CHIRPS para a data"
        else:
            compatibilidade = "Compatível com déficit hídrico" if evt["chuva_pct_normal"] < CONFIG["drought_rain_pct"] else "Sem anomalia severa de seca no CHIRPS"
    elif "chuva excessiva" in ev:
        if evt["chuva_pct_normal"] is None:
            compatibilidade = "Sem cobertura CHIRPS para a data"
        else:
            compatibilidade = "Compatível com excesso hídrico" if evt["chuva_pct_normal"] > CONFIG["excess_rain_pct"] else "Sem excesso extremo no CHIRPS"
    elif "geada" in ev:
        if evt["temp_min_c"] is None:
            compatibilidade = "Sem cobertura ERA5 para a data"
        else:
            compatibilidade = "Compatível com risco de geada" if evt["temp_min_c"] <= CONFIG["frost_temp_c"] else "Temperatura mínima acima do limiar de geada"
    elif "vento" in ev:
        if evt["vento_max_ms"] is None:
            compatibilidade = "Sem cobertura ERA5 para a data"
        else:
            compatibilidade = "Compatível com rajadas fortes" if evt["vento_max_ms"] >= CONFIG["wind_ms"] else "Vento abaixo do limiar configurado"
    elif "variação" in ev or "temperatura" in ev:
        if evt["amplitude_temp_c"] is None:
            compatibilidade = "Sem cobertura ERA5 para a data"
        else:
            compatibilidade = "Compatível com amplitude térmica" if evt["amplitude_temp_c"] >= CONFIG["temp_range_c"] else "Amplitude térmica dentro do padrão"
    elif "doença" in ev or "praga" in ev:
        if evt["ur_media_pct"] is None or evt["temp_media_c"] is None:
            compatibilidade = "Sem cobertura ERA5 para a data"
        else:
            cond_fav = (evt["ur_media_pct"] >= CONFIG["disease_rh_pct"]) and (CONFIG["disease_temp_min_c"] <= evt["temp_media_c"] <= CONFIG["disease_temp_max_c"])
            compatibilidade = "Ambiente favorável a doenças fúngicas" if cond_fav else "Condição climática pouco favorável"

    dinamica_ndvi = "Imagens insuficientes"
    if pre_ndvi is not None and evt["ndvi_medio"] is not None and pos_ndvi is not None:
        if evt["ndvi_medio"] < (pre_ndvi - 0.05) and pos_ndvi < (pre_ndvi - 0.05):
            dinamica_ndvi = "Queda no evento com persistencia posterior"
        elif evt["ndvi_medio"] < (pre_ndvi - 0.05) and pos_ndvi >= evt["ndvi_medio"]:
            dinamica_ndvi = "Queda no evento com recuperacao posterior"
        else:
            dinamica_ndvi = "Sem queda abrupta de NDVI"

    return compatibilidade, dinamica_ndvi

def processar_lote_csv(df, limite=5, progress_callback=None):
    """Processa um DataFrame com colunas padrão RCP/Talhões e retorna o resultado."""
    df_proc = df.dropna(subset=["GT_GEOMETRIA"]).head(limite).copy()
    resultados = []

    for idx, (_, row) in enumerate(df_proc.iterrows()):
        poly = wkt.loads(row["GT_GEOMETRIA"])
        if poly.has_z:
            poly = wkt.loads(wkt.dumps(poly, output_dimension=2))
        geom_ee = ee.Geometry(poly.__geo_interface__)

        dt_plantio = _parse_data_br(row.get("DT_INICIO_PLANTIO"), datetime(2024, 10, 1))
        dt_colheita = _parse_data_br(row.get("DT_FIM_COLHEITA"), dt_plantio + timedelta(days=120))
        if dt_colheita <= dt_plantio:
            dt_colheita = dt_plantio + timedelta(days=120)

        dt_evt_ini = _parse_data_br(row.get("DT_INICIO_EVENTO"), dt_plantio + timedelta(days=30))
        dt_evt_fim = _parse_data_br(row.get("DT_FIM_EVENTO"), dt_evt_ini + timedelta(days=15))
        if dt_evt_fim <= dt_evt_ini:
            dt_evt_fim = dt_evt_ini + timedelta(days=5)

        duracao_evt = max((dt_evt_fim - dt_evt_ini).days, 5)
        pre_ini, pre_fim = dt_evt_ini - timedelta(days=duracao_evt), dt_evt_ini
        pos_ini, pos_fim = dt_evt_fim, dt_evt_fim + timedelta(days=duracao_evt)

        m_evt = analisar_janela_gee(geom_ee, dt_evt_ini, dt_evt_fim)
        m_ciclo = analisar_janela_gee(geom_ee, dt_plantio, dt_colheita)
        m_pre = analisar_janela_gee(geom_ee, pre_ini, pre_fim)
        m_pos = analisar_janela_gee(geom_ee, pos_ini, pos_fim)

        comp, din_ndvi = diagnosticar_operacao(
            row.get("NOME_EVENTO", ""), m_evt, m_ciclo, m_pre["ndvi_medio"], m_pos["ndvi_medio"]
        )

        resultados.append({
            "ID_Operacao": row.get("#REF_BACEN", row.get("ID_TALHAO", idx + 1)),
            "Municipio": row.get("NOME_MUNICIPIO", "N/D"),
            "UF": row.get("NOME_UF", "N/D"),
            "Cultura": row.get("PRODUTO", "N/D"),
            "Evento_Declarado": row.get("NOME_EVENTO", "N/D"),
            "Solo_Declarado": row.get("DESCRICAO_TIPO_SOLO", "N/D"),
            "Solo_Satelite": m_evt["textura_solo"],
            "Chuva_Evento_mm": m_evt["chuva_mm"],
            "Chuva_Pct_Normal": m_evt["chuva_pct_normal"],
            "Temp_Min_Evento_C": m_evt["temp_min_c"],
            "Vento_Max_ms": m_evt["vento_max_ms"],
            "Amplitude_Termica_C": m_evt["amplitude_temp_c"],
            "NDVI_Pre": m_pre["ndvi_medio"],
            "NDVI_Evento": m_evt["ndvi_medio"],
            "NDVI_Pos": m_pos["ndvi_medio"],
            "NDVI_Ciclo": m_ciclo["ndvi_medio"],
            "Diagnostico_Climatico": comp,
            "Dinamica_NDVI": din_ndvi,
            "GEOMETRIA_WKT": row["GT_GEOMETRIA"]
        })

        if progress_callback:
            progress_callback((idx + 1) / len(df_proc))

    return pd.DataFrame(resultados)
