"""
Calcula el MSCI Merval y el Rofex 20 con precios públicos de BYMA (≈20 min de demora)
y guarda el resultado en indices/data/. Lo corre GitHub Actions cada 5 minutos durante la rueda.

Uso local:  python indices/scripts/actualizar_indices.py
"""
import csv
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import requests

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, AQUI)
from motor import Precio, construir  # noqa: E402

DATA = os.path.join(RAIZ, "data")
ART = timezone(timedelta(hours=-3))
BYMA = "https://open.bymadata.com.ar/vanoms-be-core/rest/api/bymadata/free/"
PANELES = ["leading-equity", "general-equity"]
HEADERS = {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0", "Origin": "https://open.bymadata.com.ar"}
BODY = {"excludeZeroPxAndQty": True, "T2": False, "T1": True, "T0": False, "Content-Type": "application/json"}
PLAZO_24HS = "2"


def bajar_panel(nombre):
    url = BYMA + nombre
    try:
        r = requests.post(url, json=BODY, headers=HEADERS, timeout=30)
    except requests.exceptions.SSLError:
        # el certificado de bymadata a veces viene con la cadena incompleta
        requests.packages.urllib3.disable_warnings()
        r = requests.post(url, json=BODY, headers=HEADERS, timeout=30, verify=False)
    r.raise_for_status()
    j = r.json()
    return j if isinstance(j, list) else j.get("data", [])


def precios_byma(tickers):
    out, horas = {}, []
    for panel in PANELES:
        for x in bajar_panel(panel):
            t = x.get("symbol")
            if t in tickers and t not in out and str(x.get("settlementType")) == PLAZO_24HS:
                out[t] = Precio(ultimo=float(x.get("trade") or 0), cierre=float(x.get("previousClosingPrice") or 0))
                if x.get("tradeHour"):
                    horas.append(x["tradeHour"])
        if all(t in out for t in tickers):
            break
    return out, (max(horas) if horas else None)


def leer_json(ruta, defecto):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return defecto


def main():
    with open(os.path.join(RAIZ, "carteras.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    indices = construir(cfg)
    tickers = sorted({t for i in indices for t in i.tickers()})

    precios, hora_datos = precios_byma(tickers)
    ahora = datetime.now(ART)
    hoy = ahora.strftime("%Y-%m-%d")
    if not hora_datos:
        print("Sin operaciones del día todavía: no se actualiza.")
        return

    ruta_latest = os.path.join(DATA, "latest.json")
    previo = leer_json(ruta_latest, {})
    series_prev = {i["clave"]: i.get("serie", []) for i in previo.get("indices", [])} if previo.get("fecha") == hoy else {}

    h, m, s = (int(v) for v in hora_datos.split(":"))
    ts_ms = int(ahora.replace(hour=h, minute=m, second=s, microsecond=0).timestamp() * 1000)

    salida = []
    for idx in indices:
        r = idx.calcular(precios)
        serie = series_prev.get(idx.clave, [])
        if r["valor"] and (not serie or serie[-1][0] < ts_ms):
            serie.append([ts_ms, round(r["valor"], 2)])
        vals = [v for _, v in serie] or [r["valor"]]
        r.update(serie=serie, maximo=max(vals), minimo=min(vals))
        for c in r["componentes"]:
            for k in ("ultimo", "var_pct", "peso_pct", "aporte_pts"):
                c[k] = round(c[k], 4)
        for k in ("valor", "base", "var_pts", "var_pct"):
            r[k] = round(r[k], 4)
        salida.append(r)

    doc = {
        "fecha": hoy,
        "hora_datos": hora_datos,
        "actualizado": ahora.isoformat(timespec="seconds"),
        "fuente": "BYMA (datos públicos, ~20 min de demora). Carteras: MSCI y A3 Mercados. Cálculo propio.",
        "indices": salida,
    }
    os.makedirs(os.path.join(DATA, "historico"), exist_ok=True)
    for ruta in (ruta_latest, os.path.join(DATA, "historico", f"{hoy}.json")):
        with open(ruta, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))

    # cierres diarios (se pisa la fila del día en cada corrida; queda el último valor)
    ruta_csv = os.path.join(DATA, "cierres.csv")
    filas = {}
    if os.path.exists(ruta_csv):
        with open(ruta_csv, encoding="utf-8") as f:
            filas = {row["fecha"]: row for row in csv.DictReader(f)}
    filas[hoy] = {"fecha": hoy, **{r["clave"]: f'{r["valor"]:.2f}' for r in salida}}
    with open(ruta_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["fecha"] + [r["clave"] for r in salida])
        w.writeheader()
        w.writerows(filas[k] for k in sorted(filas))

    # históricos diarios: agrega (o actualiza) la vela del día con los datos de cada 5 minutos
    etiquetas = {"merval": "MSCI Merval (cálculo propio)", "rofex20": "Rofex 20 (cálculo propio)"}
    campos = ["fecha", "apertura", "maximo", "minimo", "cierre", "serie"]
    for r in salida:
        ruta_hist = os.path.join(DATA, f'{r["clave"]}_historico.csv')
        if not os.path.exists(ruta_hist) or not r["serie"]:
            continue
        with open(ruta_hist, encoding="utf-8", newline="") as f:
            filas_h = [fh for fh in csv.DictReader(f) if fh["fecha"] != hoy]
        if filas_h and filas_h[-1]["fecha"] > hoy:
            continue
        vals = [v for _, v in r["serie"]]
        filas_h.append({"fecha": hoy, "apertura": f"{vals[0]:.2f}", "maximo": f"{max(vals):.2f}",
                        "minimo": f"{min(vals):.2f}", "cierre": f'{r["valor"]:.2f}', "serie": etiquetas.get(r["clave"], "")})
        with open(ruta_hist, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=campos, lineterminator="\n")
            w.writeheader()
            w.writerows({k: fh.get(k, "") for k in campos} for fh in filas_h)

    for r in salida:
        print(f'{r["nombre"]:12} {r["valor"]:>14,.2f}  {r["var_pct"]:+.2f}%  (datos {hora_datos})')


if __name__ == "__main__":
    main()
