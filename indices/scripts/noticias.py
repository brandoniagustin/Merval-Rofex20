"""
Noticias de las empresas de los índices:
- Hechos relevantes oficiales publicados por BYMA (con link al PDF).
- Titulares de prensa de Google News (titular, medio y link a la nota original).
Se guarda en indices/data/noticias.json. Se refresca como máximo cada 30 minutos.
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
# BYMA no permite enlazar los PDF desde otros sitios: se enlaza a su listado oficial de hechos relevantes
LISTADO_HR = "https://open.bymadata.com.ar/#/issuers-negociable-securities-information"
UA = {"User-Agent": "Mozilla/5.0"}
CADA_MIN = 30
DIAS = 7
POR_EMPRESA = 8

EMPRESAS = {
    "ALUA": "Aluar", "BBAR": "BBVA Argentina", "BMA": "Banco Macro", "BYMA": "Bolsas y Mercados Argentinos",
    "CEPU": "Central Puerto", "COME": "Sociedad Comercial del Plata", "CRES": "Cresud", "ECOG": "Ecogas",
    "EDN": "Edenor", "GGAL": "Grupo Financiero Galicia", "LOMA": "Loma Negra", "METR": "Metrogas",
    "PAMP": "Pampa Energía", "SUPV": "Grupo Supervielle", "TECO2": "Telecom Argentina",
    "TGNO4": "Transportadora de Gas del Norte", "TGSU2": "Transportadora de Gas del Sur",
    "TRAN": "Transener", "TXAR": "Ternium Argentina", "VALO": "Banco de Valores", "YPFD": "YPF",
}


def hechos_relevantes(tickers):
    headers = {**UA, "Content-Type": "application/json", "Options": "noticias", "Origin": "https://open.bymadata.com.ar"}
    body = {"filter": True, "page": 1, "pageSize": 500}
    try:
        r = requests.post(BYMA + "bnown/relevant-facts", json=body, headers=headers, timeout=30)
    except requests.exceptions.SSLError:
        requests.packages.urllib3.disable_warnings()
        r = requests.post(BYMA + "bnown/relevant-facts", json=body, headers=headers, timeout=30, verify=False)
    r.raise_for_status()
    out = []
    for x in r.json().get("data", []):
        if x.get("especie") not in tickers:
            continue
        f = datetime.strptime(x["fecha"][:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ART)
        out.append({
            "ticker": x["especie"], "fecha": f.isoformat(), "titulo": (x.get("referencia") or "").strip(),
            "fuente": "BYMA · Hecho relevante", "url": LISTADO_HR,
        })
    return out


def prensa(ticker, nombre, desde):
    q = quote(f'"{nombre}" when:{DIAS}d')
    url = f"https://news.google.com/rss/search?q={q}&hl=es-419&gl=AR&ceid=AR:es-419"
    r = requests.get(url, headers=UA, timeout=20)
    r.raise_for_status()
    out = []
    for it in ET.fromstring(r.content).iter("item"):
        titulo = (it.findtext("title") or "").strip()
        fuente = (it.findtext("source") or "").strip()
        if fuente and titulo.endswith(" - " + fuente):
            titulo = titulo[: -len(fuente) - 3]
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
    if not forzar and os.path.exists(ruta):
        try:
            previo = json.load(open(ruta, encoding="utf-8"))
            ult = datetime.fromisoformat(previo["actualizado"])
            if datetime.now(ART) - ult < timedelta(minutes=CADA_MIN):
                return False
        except Exception:
            pass
    ahora = datetime.now(ART)
    desde = ahora - timedelta(days=DIAS)
    doc = {"actualizado": ahora.isoformat(timespec="seconds"), "hechos": [], "prensa": []}
    try:
        doc["hechos"] = sorted(hechos_relevantes(set(EMPRESAS)), key=lambda n: n["fecha"], reverse=True)
    except Exception as e:
        print(f"BYMA hechos relevantes falló: {e}")
    vistos = set()
    for t, nombre in EMPRESAS.items():
        try:
            for n in prensa(t, nombre, desde):
                clave = re.sub(r"\W+", "", n["titulo"].lower())[:90]
                if clave in vistos:
                    continue
                vistos.add(clave)
                doc["prensa"].append(n)
        except Exception as e:
            print(f"Google News ({t}) falló: {e}")
        time.sleep(0.5)
    doc["prensa"].sort(key=lambda n: n["fecha"], reverse=True)
    if not doc["hechos"] and not doc["prensa"]:
        return False
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    print(f'Noticias: {len(doc["hechos"])} hechos relevantes, {len(doc["prensa"])} titulares')
    return True
