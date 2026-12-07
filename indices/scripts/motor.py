"""
Cálculo de los índices a partir de los precios de cada acción.

- Rofex 20 (por cantidades):  valor = Σ cantidad_i × último_i
- MSCI Merval (por pesos):     valor = cierre_anterior × Σ peso_i × último_i / cierre_i
"""
from dataclasses import dataclass


@dataclass
class Precio:
    ultimo: float = 0.0
    cierre: float = 0.0   # cierre del día anterior
    ts: float = 0.0

    @property
    def vigente(self):
        # si todavía no operó en el día, se usa el cierre anterior
        return self.ultimo or self.cierre

    @property
    def var_pct(self):
        return (self.vigente / self.cierre - 1) * 100 if self.cierre and self.vigente else 0.0


class Indice:
    metodo_txt = ""
    avisos: list = []

    def __init__(self, clave, nombre, completa):
        self.clave, self.nombre, self.completa = clave, nombre, completa
        self.avisos = []

    def tickers(self):
        raise NotImplementedError

    def calcular(self, precios: dict) -> dict:
        raise NotImplementedError


class IndicePorCantidades(Indice):
    def __init__(self, clave, nombre, cantidades, completa):
        super().__init__(clave, nombre, completa)
        self.q = {k: float(v) for k, v in cantidades.items()}

    def tickers(self):
        return list(self.q)

    def calcular(self, precios):
        faltan = [t for t in self.q if not precios.get(t) or not precios[t].vigente]
        valor = sum(q * precios[t].vigente for t, q in self.q.items() if t not in faltan)
        base = sum(q * precios[t].cierre for t, q in self.q.items() if t not in faltan and precios[t].cierre)
        comp = []
        for t, q in self.q.items():
            p = precios.get(t)
            if not p or t in faltan:
                continue
            comp.append({
                "ticker": t, "ultimo": p.vigente, "var_pct": p.var_pct,
                "peso_pct": q * p.vigente / valor * 100 if valor else 0,
                "aporte_pts": q * (p.vigente - p.cierre) if p.cierre else 0,
            })
        return _resultado(self, valor, base, comp, faltan)


class IndicePorPesos(Indice):
    def __init__(self, clave, nombre, pesos_pct, cierre_anterior, completa):
        super().__init__(clave, nombre, completa)
        total = sum(pesos_pct.values())
        self.w = {k: v / total for k, v in pesos_pct.items()}  # normaliza a 1
        self.base = float(cierre_anterior) if cierre_anterior else 100.0
        self.base_propia = not cierre_anterior

    def tickers(self):
        return list(self.w)

    def calcular(self, precios):
        faltan = [t for t in self.w if not precios.get(t) or not precios[t].cierre]
        usados = {t: w for t, w in self.w.items() if t not in faltan}
        sw = sum(usados.values()) or 1
        rel = {t: precios[t].vigente / precios[t].cierre for t in usados}
        valor = self.base * sum(w / sw * rel[t] for t, w in usados.items())
        comp = []
        for t, w in usados.items():
            p = precios[t]
            comp.append({
                "ticker": t, "ultimo": p.vigente, "var_pct": p.var_pct,
                "peso_pct": w / sw * rel[t] / (valor / self.base) * 100 if valor else 0,
                "aporte_pts": self.base * w / sw * (rel[t] - 1),
            })
        r = _resultado(self, valor, self.base, comp, faltan)
        r["base_propia"] = self.base_propia
        return r


def _resultado(idx, valor, base, comp, faltan):
    comp.sort(key=lambda c: -abs(c["aporte_pts"]))
    return {
        "clave": idx.clave, "nombre": idx.nombre, "completa": idx.completa,
        "metodo_txt": idx.metodo_txt, "avisos": idx.avisos,
        "valor": valor, "base": base,
        "var_pts": valor - base if base else 0,
        "var_pct": (valor / base - 1) * 100 if base else 0,
        "componentes": comp, "sin_precio": faltan,
    }


def construir(cfg: dict):
    return [construir_merval(cfg["merval"]), construir_rofex20(cfg["rofex20"])]


def construir_merval(m: dict) -> Indice:
    pesos = m["pesos_pct"]
    estimados = m.get("pesos_estimados") or []
    ref, nivel = m.get("precios_ref") or {}, m.get("nivel_ref")
    faltan_ref = [t for t in pesos if not ref.get(t)]
    if nivel and not faltan_ref:
        total = sum(pesos.values())
        q = {t: w / total * nivel / ref[t] for t, w in pesos.items()}
        cal = m.get("calibracion") or {}
        if cal.get("valor_oficial") and all(cal.get("precios", {}).get(t) for t in q):
            factor = cal["valor_oficial"] / sum(q[t] * cal["precios"][t] for t in q)
            q = {t: v * factor for t, v in q.items()}
        idx = IndicePorCantidades("merval", m["nombre"], q, completa=not estimados)
        idx.metodo_txt = f"cantidades desde pesos al {m.get('fecha_ref', '')}"
    else:
        idx = IndicePorPesos("merval", m["nombre"], pesos, m.get("cierre_anterior"), completa=False)
        idx.metodo_txt = "aproximado: pesos fijos sobre cierre anterior"
        falta = []
        if not nivel:
            falta.append("nivel_ref")
        if faltan_ref:
            falta.append(f"precios_ref de {len(faltan_ref)} especies")
        idx.avisos.append("Modo aproximado. Para el cálculo exacto completá en carteras.json: " + ", ".join(falta) + ".")
    if estimados:
        idx.avisos.append(f"Pesos estimados para {', '.join(estimados)} (≈{sum(pesos[t] for t in estimados):.1f}% del índice).")
    return idx


def construir_rofex20(r: dict) -> Indice:
    idx = IndicePorCantidades("rofex20", r["nombre"], r["cantidades"], r.get("completa", False))
    idx.metodo_txt = "cantidades teóricas"
    if not r.get("completa", False):
        idx.avisos.append("Cartera incompleta: cargá las 20 cantidades teóricas vigentes en carteras.json.")
    return idx
