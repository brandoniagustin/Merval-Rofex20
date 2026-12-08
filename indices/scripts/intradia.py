"""
Gráfico intradiario de cada especie de las cintas (se ve al pasar el mouse por la cinta).
Velas de 5 minutos de la última rueda, tomadas de Yahoo Finance y reducidas a ~48 puntos.
Las acciones del Merval se toman como TICKER.BA (BYMA, ~20 min de demora).
Se guarda en indices/data/intradia.json en cada vuelta del bot.
"""
import json
import os
import time
from datetime import datetime, timedelta, timezone

import requests

import internacional
import materias

ART = timezone(timedelta(hours=-3))
UA = {"User-Agent": "Mozilla/5.0"}
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{}?interval=5m&range=1d"
PUNTOS = 48


def _redondear(x):
    return float(f"{x:.5g}")


def serie(simbolo, factor=1):
    r = requests.get(URL.format(requests.utils.quote(simbolo)), headers=UA, timeout=20)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    ts = res.get("timestamp") or []
    cierres = (res.get("indicators", {}).get("quote", [{}])[0].get("close")) or []
    pts = [(t, c) for t, c in zip(ts, cierres) if c is not None]
    if len(pts) < 2:
        return None
    paso = max(1, -(-len(pts) // PUNTOS))
    elegidos = pts[::paso]
    if elegidos[-1] != pts[-1]:
        elegidos.append(pts[-1])
    prev = res["meta"].get("chartPreviousClose") or res["meta"].get("previousClose")
    return {"v": [_redondear(c * factor) for _, c in elegidos], "t0": elegidos[0][0], "t1": elegidos[-1][0],
            "prev": _redondear(prev * factor) if prev else None}


def grupos(raiz):
    with open(os.path.join(raiz, "carteras.json"), encoding="utf-8") as f:
        merval = list(json.load(f)["merval"]["pesos_pct"])
    return {
        "merval": [(t, f"{t}.BA", 1) for t in merval],
        "adr": [(s, s, 1) for s in internacional.ADRS],
        "int": [(nombre, s, 1) for s, nombre, _ in internacional.ACTIVOS],
        "mat": [(nombre, s, factor) for s, nombre, _, factor in materias.MATERIAS],
    }


def actualizar(data_dir, raiz):
    doc = {"actualizado": datetime.now(ART).isoformat(timespec="seconds")}
    total = 0
    for cinta, items in grupos(raiz).items():
        doc[cinta] = {}
        for clave, simbolo, factor in items:
            try:
                s = serie(simbolo, factor)
                if s:
                    doc[cinta][clave] = s
                    total += 1
            except Exception as e:
                print(f"Intradiario ({simbolo}) falló: {e}")
            time.sleep(0.2)
    if not total:
        return False
    with open(os.path.join(data_dir, "intradia.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Intradiario: {total} gráficos")
    return True
