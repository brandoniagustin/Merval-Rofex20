"""
Materias primas: último precio, variación del día y minigráfico de los últimos 5 días,
tomados de Yahoo Finance (futuros, primer vencimiento; pueden tener ~10-15 min de demora).
Los granos de Chicago cotizan en centavos de dólar por bushel: se pasan a US$ por tonelada.
Se guarda en indices/data/materias.json en cada vuelta del bot.
"""
import json
import os
import time
from datetime import datetime, timedelta, timezone

import requests

ART = timezone(timedelta(hours=-3))
UA = {"User-Agent": "Mozilla/5.0"}
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{}?interval=30m&range=5d"
PUNTOS = 60

# (símbolo en Yahoo, nombre, unidad que se muestra, factor sobre el precio de Yahoo)
SOJA_TRIGO = 36.7437 / 100   # bushels por tonelada / centavos -> US$/tn
MAIZ = 39.3679 / 100
MATERIAS = [
    ("GC=F", "Oro", "US$/oz", 1),
    ("SI=F", "Plata", "US$/oz", 1),
    ("HG=F", "Cobre", "US$/lb", 1),
    ("CL=F", "Petróleo WTI", "US$/bbl", 1),
    ("BZ=F", "Petróleo Brent", "US$/bbl", 1),
    ("NG=F", "Gas natural", "US$/MMBtu", 1),
    ("ZS=F", "Soja", "US$/tn", SOJA_TRIGO),
    ("ZC=F", "Maíz", "US$/tn", MAIZ),
    ("ZW=F", "Trigo", "US$/tn", SOJA_TRIGO),
]


def serie(simbolo, factor):
    r = requests.get(URL.format(requests.utils.quote(simbolo)), headers=UA, timeout=20)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    meta = res["meta"]
    precio = meta.get("regularMarketPrice")
    var = meta.get("regularMarketChangePercent")
    if var is None and precio and meta.get("previousClose"):
        var = (precio / meta["previousClose"] - 1) * 100
    pts = [c for c in (res.get("indicators", {}).get("quote", [{}])[0].get("close") or []) if c is not None]
    paso = max(1, -(-len(pts) // PUNTOS))
    spark = pts[::paso]
    if pts and spark[-1] != pts[-1]:
        spark.append(pts[-1])
    if precio and spark:
        spark[-1] = precio
    hora = datetime.fromtimestamp(meta["regularMarketTime"], ART).isoformat() if meta.get("regularMarketTime") else None
    return (precio * factor if precio else None), var, [round(x * factor, 4) for x in spark], hora


def actualizar(data_dir):
    items = []
    for simbolo, nombre, unidad, factor in MATERIAS:
        try:
            precio, var, spark, hora = serie(simbolo, factor)
            if precio:
                items.append({"simbolo": simbolo, "nombre": nombre, "unidad": unidad, "precio": round(precio, 4),
                              "var_pct": round(var, 2) if var is not None else None, "hora": hora, "spark": spark})
        except Exception as e:
            print(f"Materias primas ({simbolo}) falló: {e}")
        time.sleep(0.3)
    if not items:
        return False
    with open(os.path.join(data_dir, "materias.json"), "w", encoding="utf-8") as f:
        json.dump({"actualizado": datetime.now(ART).isoformat(timespec="seconds"), "items": items},
                  f, ensure_ascii=False, separators=(",", ":"))
    print(f"Materias primas: {len(items)} cotizaciones")
    return True
