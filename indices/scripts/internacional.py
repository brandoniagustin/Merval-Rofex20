"""
Cinta de índices: último precio y variación diaria de algunas referencias globales,
tomados de Yahoo Finance (pueden tener ~15 minutos de demora según el mercado).
Se guarda en indices/data/internacional.json en cada vuelta del bot.
"""
import json
import os
import time
from datetime import datetime, timedelta, timezone

import requests

ART = timezone(timedelta(hours=-3))
UA = {"User-Agent": "Mozilla/5.0"}
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{}?interval=1d&range=5d"

# (símbolo en Yahoo, nombre en la cinta, moneda que se muestra)
ACTIVOS = [
    ("^GSPC", "S&P 500", ""),
    ("^DJI", "Dow Jones", ""),
    ("^IXIC", "Nasdaq", ""),
    ("^VIX", "VIX", ""),
    ("EWZ", "EWZ", "US$"),
    ("^BVSP", "Bovespa", ""),
    ("^STOXX50E", "Euro Stoxx 50", ""),
    ("000001.SS", "Shanghai", ""),
    ("^N225", "Nikkei 225", ""),
]


def cotizacion(simbolo):
    r = requests.get(URL.format(requests.utils.quote(simbolo)), headers=UA, timeout=20)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    meta = res["meta"]
    precio = meta.get("regularMarketPrice")
    var = meta.get("regularMarketChangePercent")
    if var is None:  # si Yahoo no la trae, se calcula contra el cierre anterior
        cierres = [c for c in res["indicators"]["quote"][0].get("close", []) if c is not None]
        ts = res.get("timestamp") or []
        hoy_barra = ts and datetime.fromtimestamp(ts[-1], ART).date() == \
            datetime.fromtimestamp(meta.get("regularMarketTime", 0), ART).date()
        prev = cierres[-2] if hoy_barra and len(cierres) > 1 else (cierres[-1] if cierres else None)
        var = (precio / prev - 1) * 100 if precio and prev else None
    hora = datetime.fromtimestamp(meta["regularMarketTime"], ART).isoformat() if meta.get("regularMarketTime") else None
    return precio, var, hora


def actualizar(data_dir):
    items = []
    for simbolo, nombre, moneda in ACTIVOS:
        try:
            precio, var, hora = cotizacion(simbolo)
            if precio:
                items.append({"simbolo": simbolo, "nombre": nombre, "moneda": moneda,
                              "precio": round(precio, 2), "var_pct": round(var, 2) if var is not None else None,
                              "hora": hora})
        except Exception as e:
            print(f"Internacional ({simbolo}) falló: {e}")
        time.sleep(0.3)
    if not items:
        return False
    with open(os.path.join(data_dir, "internacional.json"), "w", encoding="utf-8") as f:
        json.dump({"actualizado": datetime.now(ART).isoformat(timespec="seconds"), "items": items},
                  f, ensure_ascii=False, separators=(",", ":"))
    print(f"Internacional: {len(items)} cotizaciones")
    return True


# ADRs argentinos en Nueva York (US$) y algunas empresas argentinas que cotizan allá
ADRS = ["GGAL", "YPF", "PAM", "BMA", "BBAR", "SUPV", "CEPU", "TEO", "TGS", "EDN", "LOMA", "CRESY", "IRS",
        "VIST", "MELI", "GLOB", "CAAP"]


def actualizar_adrs(data_dir):
    items = []
    for simbolo in ADRS:
        try:
            precio, var, hora = cotizacion(simbolo)
            if precio:
                items.append({"simbolo": simbolo, "precio": round(precio, 2),
                              "var_pct": round(var, 2) if var is not None else None, "hora": hora})
        except Exception as e:
            print(f"ADR ({simbolo}) falló: {e}")
        time.sleep(0.3)
    if not items:
        return False
    with open(os.path.join(data_dir, "adrs.json"), "w", encoding="utf-8") as f:
        json.dump({"actualizado": datetime.now(ART).isoformat(timespec="seconds"), "items": items},
                  f, ensure_ascii=False, separators=(",", ":"))
    print(f"ADRs: {len(items)} cotizaciones")
    return True
