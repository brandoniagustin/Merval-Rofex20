"""
Noticias de las empresas de los índices:
- Hechos relevantes publicados en BYMA de todas las empresas que cotizan acciones en BYMA
  (panel líder y panel general; incluye los informes de recompra de acciones propias).
  Las emisoras que solo tienen ONs, fideicomisos, provincias, etc. quedan afuera.
  BYMA no deja enlazar sus PDF desde otros sitios, así que el bot descarga cada PDF
  (respetando el límite de BYMA: uno por minuto, unos pocos por vuelta) y lo publica
  junto a la página en indices/data/hr/. Mientras un PDF está pendiente, el link va a
  la página de la CNV de esa empresa, filtrada por hechos relevantes.
  BYMA solo devuelve la última semana: se van acumulando los de los últimos 30 días.
- Titulares de prensa de Google News (titular, medio y link a la nota original).
Se guarda en indices/data/noticias.json. La lista se refresca como máximo cada 30 minutos;
los PDF pendientes se bajan en cada vuelta.
"""
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import requests

ART = timezone(timedelta(hours=-3))
BYMA = "https://open.bymadata.com.ar/vanoms-be-core/rest/api/bymadata/free/"
# Página de la CNV de cada empresa, filtrada por hechos relevantes (formType=HECHOR)
CNV_EMPRESA = "https://www.cnv.gov.ar/SitioWeb/Empresas/Empresa/{cuit}?formType=HECHOR&fdesde={desde}"
DIAS_HR = 30
PDF_POR_VUELTA = 1
PAUSA_PDF = 65        # segundos entre descargas (BYMA corta si se pide más de uno por minuto)
UA = {"User-Agent": "Mozilla/5.0"}
CADA_MIN = 30
DIAS = 7
POR_EMPRESA = 8
RECOMPRA = re.compile(r"adquisici[oó]n de acciones propias|recompra", re.I)
# avisos que publica VALO como fiduciario de fideicomisos: no son sobre la empresa
RUIDO = re.compile(r"fideicomiso", re.I)

EMPRESAS = {
    "ALUA": "Aluar", "BBAR": "BBVA Argentina", "BMA": "Banco Macro", "BYMA": "Bolsas y Mercados Argentinos",
    "CEPU": "Central Puerto", "COME": "Sociedad Comercial del Plata", "CRES": "Cresud", "ECOG": "Ecogas",
    "EDN": "Edenor", "GGAL": "Grupo Financiero Galicia", "LOMA": "Loma Negra", "METR": "Metrogas",
    "PAMP": "Pampa Energía", "SUPV": "Grupo Supervielle", "TECO2": "Telecom Argentina",
    "TGNO4": "Transportadora de Gas del Norte", "TGSU2": "Transportadora de Gas del Sur",
    "TRAN": "Transener", "TXAR": "Ternium Argentina", "VALO": "Banco de Valores", "YPFD": "YPF",
}

# Prensa: qué se busca en Google News y qué tiene que decir el TÍTULO para quedarse
# (si el título no nombra a la empresa, la nota es de otro tema: riesgo país, recitales, etc.)
PRENSA = {
    "ALUA": ('Aluar', r"\baluar\b"),
    "BBAR": ('"BBVA Argentina" OR "Banco BBVA" OR BBAR', r"\bbbva\b|\bbbar\b"),
    "BMA": ('"Banco Macro" OR "acciones de Macro"', r"\bmacro\b|\bbma\b"),
    "BYMA": ('"Bolsas y Mercados Argentinos" OR "acciones de BYMA"', r"\bbyma\b|bolsas y mercados argentinos"),
    "CEPU": ('"Central Puerto"', r"central puerto|\bcepu\b"),
    "COME": ('"Sociedad Comercial del Plata"', r"comercial del plata|\bscp\b"),
    "CRES": ('Cresud', r"\bcresud\b"),
    "ECOG": ('Ecogas', r"\becogas\b"),
    "EDN": ('Edenor', r"\bedenor\b"),
    "GGAL": ('"Grupo Galicia" OR "Grupo Financiero Galicia" OR "Banco Galicia" OR GGAL', r"\bgalicia\b|\bggal\b"),
    "LOMA": ('"Loma Negra"', r"loma negra"),
    "METR": ('Metrogas', r"\bmetrogas\b"),
    "PAMP": ('"Pampa Energía"', r"pampa energ"),
    "SUPV": ('Supervielle', r"\bsupervielle\b|\bsupv\b"),
    "TECO2": ('"Telecom Argentina" OR "acciones de Telecom"', r"\btelecom\b"),
    "TGNO4": ('"Transportadora de Gas del Norte" OR TGN', r"gas del norte|\btgn\b"),
    "TGSU2": ('"Transportadora de Gas del Sur" OR TGS', r"gas del sur|\btgs\b"),
    "TRAN": ('Transener', r"\btransener\b"),
    "TXAR": ('"Ternium Argentina" OR Ternium', r"\bternium\b"),
    "VALO": ('"Banco de Valores" OR "Grupo Valores"', r"banco de valores|grupo valores|\bvalo\b"),
    "YPFD": ('YPF', r"\bypf\b"),
}
# notas promocionadas o ajenas al mercado: se descartan
PROMO = re.compile(
    r"descuentos?\b|% off|cuotas sin inter|reintegro|\bpromo|beneficios? (con|para|exclusivo)|cashback|black friday|hot ?sale|cyber ?monday|"
    r"sorteo|(comprar|venta de|precio de) (las )?entradas|entradas para|preventa|recital|concierto|\bshows?\b|festival|luis miguel|"
    r"ca[ií]do hoy|mapa de reportes|seasonal returns|rendimiento de precio|hor[oó]scopo|receta", re.I)
NO_LATINO = re.compile(r"[\u0400-\u04ff\u0600-\u06ff\u3040-\u30ff\u4e00-\u9fff]")

# CUIT de cada emisora según el buscador de la CNV
CUIT = {
    "ALUA": "30522780606", "BBAR": "30500003193", "BMA": "30500010084", "BYMA": "30715471953",
    "CEPU": "33650305499", "COME": "33526316989", "CRES": "30509300700", "ECOG": "30658275522",
    "EDN": "30655116202", "GGAL": "30704962807", "LOMA": "30500530851", "METR": "30657863676",
    "PAMP": "30526552659", "SUPV": "30617442937", "TECO2": "30639453738", "TGNO4": "30657863056",
    "TGSU2": "30657862068", "TRAN": "30663148776", "TXAR": "30516888241", "VALO": "30576124275",
    "YPFD": "30546689979",
}


LISTADO_BYMA = "https://open.bymadata.com.ar/#/issuers-negociable-securities-information"


def url_cnv(ticker, desde):
    if ticker not in CUIT:   # empresas sin CUIT cargado: listado oficial de BYMA
        return LISTADO_BYMA
    return CNV_EMPRESA.format(cuit=CUIT[ticker], desde=f"{desde.day}/{desde.month}/{desde.year}")


def cotizantes(data_dir):
    """Tickers de acciones locales (panel líder + general). Se guardan en data/cotizantes.json
    porque BYMA devuelve los paneles vacíos fuera de horario y en feriados."""
    ruta = os.path.join(data_dir, "cotizantes.json")
    tickers = set()
    for panel in ("leading-equity", "general-equity"):
        try:
            r = _req("POST", BYMA + panel, json={"excludeZeroPxAndQty": False, "T2": False, "T1": True, "T0": False},
                     headers={**UA, "Content-Type": "application/json"}, timeout=30)
            j = r.json()
            tickers |= {x["symbol"] for x in (j if isinstance(j, list) else j.get("data", [])) if x.get("symbol")}
        except Exception as e:
            print(f"BYMA panel {panel} falló: {e}")
    if len(tickers) >= 20:
        with open(ruta, "w", encoding="utf-8") as f:
            json.dump({"actualizado": datetime.now(ART).isoformat(timespec="seconds"), "tickers": sorted(tickers)},
                      f, ensure_ascii=False, separators=(",", ":"))
        return tickers
    try:
        return set(json.load(open(ruta, encoding="utf-8"))["tickers"])
    except Exception:
        return set(EMPRESAS)


def ticker_de(especie, tickers):
    """En los hechos relevantes BYMA usa el código de la emisora (TGSU, TECO), no el de la acción
    (TGSU2, TECO2): se busca la acción que coincide o que agrega una sola letra o número."""
    if not especie:
        return None
    if especie in tickers:
        return especie
    cand = sorted(t for t in tickers if t.startswith(especie) and len(t) == len(especie) + 1)
    return cand[0] if cand else None


def _req(metodo, url, **kw):
    try:
        return requests.request(metodo, url, **kw)
    except requests.exceptions.SSLError:
        requests.packages.urllib3.disable_warnings()
        return requests.request(metodo, url, verify=False, **kw)


def hechos_byma(tickers, desde):
    headers = {**UA, "Content-Type": "application/json", "Options": "noticias", "Origin": "https://open.bymadata.com.ar"}
    r = _req("POST", BYMA + "bnown/relevant-facts", json={"filter": True, "page": 1, "pageSize": 500},
             headers=headers, timeout=30)
    r.raise_for_status()
    out, vistos = [], set()
    for x in r.json().get("data", []):
        tit = (x.get("referencia") or "").strip()
        tk = ticker_de(x.get("especie"), tickers)
        if not tk or not x.get("descarga") or RUIDO.search(tit) or x["descarga"] in vistos:
            continue
        vistos.add(x["descarga"])
        f = datetime.strptime(x["fecha"][:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ART)
        out.append({"id": x["descarga"], "ext": (x.get("tipoArchivo") or "pdf").lower(), "ticker": tk,
                    "fecha": f.isoformat(), "titulo": re.sub(r"\s+", " ", tit),
                    "recompra": bool(RECOMPRA.search(tit)), "fuente": "BYMA · Hecho relevante"})
    return out


def _archivo(h):
    return f"hr/{h['id']}.{h['ext']}"


def bajar_pdfs(hechos, data_dir, maximo=PDF_POR_VUELTA):
    """Baja los PDF que faltan (primero las recompras, después los más nuevos). Devuelve cuántos bajó."""
    os.makedirs(os.path.join(data_dir, "hr"), exist_ok=True)
    pend = [h for h in hechos if not os.path.exists(os.path.join(data_dir, _archivo(h)))]
    pend = sorted([h for h in pend if h.get("recompra")], key=lambda h: h["fecha"], reverse=True) + \
           sorted([h for h in pend if not h.get("recompra")], key=lambda h: h["fecha"], reverse=True)
    bajados = 0
    for i, h in enumerate(pend[:maximo]):
        if i:
            time.sleep(PAUSA_PDF)
        try:
            r = _req("GET", BYMA + f"sba/download/{h['id']}", timeout=(10, 30),
                     headers={**UA, "Options": "notices-and-events", "Origin": "https://open.bymadata.com.ar"})
        except Exception as e:
            print(f"PDF {h['id']} falló: {e}")
            break
        ok = r.status_code == 200 and (h["ext"] != "pdf" or r.content[:5] == b"%PDF-")
        if not ok:
            print(f"PDF {h['id']}: BYMA respondió {r.status_code}; sigo en la próxima vuelta")
            break  # casi siempre es el límite por minuto
        with open(os.path.join(data_dir, _archivo(h)), "wb") as f:
            f.write(r.content)
        bajados += 1
    return bajados


def poner_links(hechos, data_dir, desde):
    for h in hechos:
        h["url"] = ("data/" + _archivo(h)) if os.path.exists(os.path.join(data_dir, _archivo(h))) \
            else url_cnv(h["ticker"], desde)


def limpiar_pdfs(hechos, data_dir):
    vivos = {os.path.basename(_archivo(h)) for h in hechos}
    carpeta = os.path.join(data_dir, "hr")
    for f in os.listdir(carpeta) if os.path.isdir(carpeta) else []:
        if f not in vivos:
            os.remove(os.path.join(carpeta, f))


def prensa(ticker, nombre, desde):
    consulta, en_titulo = PRENSA.get(ticker, (f'"{nombre}"', re.escape(nombre)))
    q = quote(f'({consulta}) when:{DIAS}d')
    url = f"https://news.google.com/rss/search?q={q}&hl=es-419&gl=AR&ceid=AR:es-419"
    r = requests.get(url, headers=UA, timeout=20)
    r.raise_for_status()
    out = []
    for it in ET.fromstring(r.content).iter("item"):
        titulo = (it.findtext("title") or "").strip()
        fuente = (it.findtext("source") or "").strip()
        if fuente and titulo.endswith(" - " + fuente):
            titulo = titulo[: -len(fuente) - 3]
        if not re.search(en_titulo, titulo, re.I) or PROMO.search(titulo) or NO_LATINO.search(titulo):
            continue
        try:
            f = parsedate_to_datetime(it.findtext("pubDate")).astimezone(ART)
        except Exception:
            continue
        if f < desde:
            continue
        out.append({"ticker": ticker, "fecha": f.isoformat(), "titulo": titulo, "fuente": fuente or "Prensa",
                    "url": (it.findtext("link") or "").strip()})
    out.sort(key=lambda n: n["fecha"], reverse=True)
    return out[:POR_EMPRESA]


def actualizar(data_dir, forzar=False):
    ruta = os.path.join(data_dir, "noticias.json")
    ahora = datetime.now(ART)
    desde_hr = ahora - timedelta(days=DIAS_HR)
    previo = None
    if os.path.exists(ruta):
        try:
            previo = json.load(open(ruta, encoding="utf-8"))
        except Exception:
            previo = None
    toca = forzar or not previo or "actualizado" not in previo or \
        ahora - datetime.fromisoformat(previo["actualizado"]) >= timedelta(minutes=CADA_MIN)

    # hechos anteriores (BYMA solo devuelve la última semana): se conservan 30 días
    hechos = {h["id"]: h for h in (previo or {}).get("hechos", [])
              if h.get("id") and h["fecha"] >= desde_hr.isoformat()}
    doc = {"actualizado": (previo or {}).get("actualizado", ahora.isoformat(timespec="seconds")),
           "hechos": [], "prensa": (previo or {}).get("prensa", [])}

    if toca:
        doc["actualizado"] = ahora.isoformat(timespec="seconds")
        try:
            for h in hechos_byma(cotizantes(data_dir), desde_hr):
                hechos[h["id"]] = h
        except Exception as e:
            print(f"BYMA hechos relevantes falló: {e}")
        desde = ahora - timedelta(days=DIAS)
        prensa_nueva, vistos = [], set()
        for t, nombre in EMPRESAS.items():
            try:
                for n in prensa(t, nombre, desde):
                    clave = re.sub(r"\W+", "", n["titulo"].lower())[:90]
                    if clave in vistos:
                        continue
                    vistos.add(clave)
                    prensa_nueva.append(n)
            except Exception as e:
                print(f"Google News ({t}) falló: {e}")
            time.sleep(0.5)
        if prensa_nueva:
            doc["prensa"] = sorted(prensa_nueva, key=lambda n: n["fecha"], reverse=True)

    doc["hechos"] = sorted(hechos.values(), key=lambda n: n["fecha"], reverse=True)
    bajados = bajar_pdfs(doc["hechos"], data_dir)
    limpiar_pdfs(doc["hechos"], data_dir)
    poner_links(doc["hechos"], data_dir, desde_hr)
    if not toca and not bajados:
        return False
    if not doc["hechos"] and not doc["prensa"]:
        return False
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    pend = sum(1 for h in doc["hechos"] if not h["url"].startswith("data/"))
    print(f'Noticias: {len(doc["hechos"])} hechos ({bajados} PDF nuevos, {pend} pendientes), {len(doc["prensa"])} titulares')
    return True
