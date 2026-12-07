# MSCI Merval y Rofex 20 — cálculo propio

Página pública que calcula los dos índices a partir del último precio de cada acción
(datos públicos de BYMA, ~20 minutos de demora). Se actualiza sola con GitHub Actions
cada 5 minutos, de lunes a viernes de 11:00 a 17:55.

## Archivos
- `index.html`: la página (lee `data/latest.json` y se refresca cada minuto).
- `carteras.json`: composición de los índices.
- `scripts/actualizar_indices.py`: baja precios de BYMA, calcula y guarda los datos.
- `scripts/motor.py`: fórmulas de cálculo.
- `data/latest.json`: último cálculo del día con la serie intradiaria.
- `data/historico/AAAA-MM-DD.json`: foto de cada día.
- `data/cierres.csv`: cierre diario de los dos índices.
- `../.github/workflows/indices.yml`: la tarea automática (va en la raíz del repo).

## Cálculo
- **Rofex 20:** `Σ cantidad_teórica × último`. Cantidades de la cartera vigente de A3 Mercados.
  Validado: con los cierres de BYMA del 04/12/2026 da 354.445,41, igual al oficial.
- **MSCI Merval:** las ponderaciones de MSCI (30/11/2026) se convierten en cantidades y se calibran
  con el cierre oficial del 04/12/2026 (83.318,27). Desde ahí, `Σ cantidad × último`.
  Los pesos de 9 especies menores (≈14,6%) son estimados hasta tener los oficiales.

## Mantenimiento
- **Rofex 20:** en cada rebalanceo cuatrimestral, copiar la cartera vigente desde
  a3mercados.com.ar/info-de-mercado/indices/rofex20 a `rofex20.cantidades`.
- **MSCI Merval:** en cada rebalanceo (feb, may, ago, nov) actualizar `pesos_pct`, `fecha_ref`,
  `nivel_ref`, `precios_ref` y `calibracion`.
