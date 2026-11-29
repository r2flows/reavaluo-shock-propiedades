# Oportunidades: definición, calificación y criterio de aceptación

Etapa 0, escrita el 29-11-2026 **antes de estimar el modelo**. Los cambios posteriores a esta sección se registran en §6 con su fecha. Es un producto: no cambia `docs/analysis_plan.md`.

## 1. Definición
Una **oportunidad** es un predio donde hay una probabilidad medible, y más alta que lo normal, de que ocurra un hecho que genera valor y sobre el que se puede actuar hoy. Solo cuentan señales que pasaron un backtest.

| Tipo | Hecho que se predice (en 4 años) | Público |
|---|---|---|
| **Redesarrollo** | El rol se da de baja del catastro (fusión, demolición, loteo o nueva copropiedad) | Inmobiliarias, inversionistas |
| **Ampliación** | La superficie construida registrada sube ≥ 10% y ≥ 10 m² | Dueños, corredores, constructoras |
| **Ahorro de contribuciones** | Indicio fuerte de error técnico de avalúo (auditor, ya validado: 4–5 veces más correcciones del SII) | Dueños |

**No son oportunidades:**
- "barrio en alza" según el índice de precios (no predice, Fase 6 y R1);
- vendedores vulnerables (adulto mayor, herencias): no validaron y tienen riesgo ético y legal.

**Universo de redesarrollo y ampliación:** viviendas sin copropiedad con terreno y construcción > 0, en manzanas con ≥ 5 casas así. Es el mismo universo del proxy validado en `src/producto/proxies.py`.

## 2. Datos y momento de la información
- **Entrenamiento:** variables del catastro 2022-1S; resultado observado en 2026-2S (4,5 años).
- **Predicción:** las mismas variables medidas en 2026-2S. Supuesto: la relación de 2022–2026 se mantiene en 2026–2030.
- **Sin filtración temporal:** todas las variables se miden en t. La tendencia de precios de la comuna usa solo años ≤ t.

**Variables (en t):**
1. log(coeficiente construido ÷ mediana de la manzana);
2. log(superficie de terreno);
3. log(terreno ÷ mediana de la manzana);
4. log(superficie construida);
5. antigüedad de la construcción (años desde la línea más nueva);
6. material principal (hormigón, albañilería, madera, otros);
7. calidad;
8. proporción de casas de la manzana con coeficiente bajo la mitad de la mediana (excluida la propia);
9. proporción de la manzana que es copropiedad (densificación en curso);
10. tendencia de precios de la comuna en los 3 años anteriores a t.

## 3. Modelo y validación
- **Modelos:** dos regresiones logísticas con variables estandarizadas, una para redesarrollo y otra para ampliación, más un modelo combinado ("cualquier cambio") para el nivel. Se eligió regresión logística por ser explicable: cada predicción se descompone en razones.
- **Validación cruzada por comunas** (GroupKFold, 6 grupos): ninguna comuna se usa a la vez para entrenar y evaluar.
- **Línea base:** la regla actual (coeficiente < 0,5 × mediana de la manzana).

**Métricas fuera de muestra:**
- AUC;
- precisión promedio (PR-AUC);
- **precisión en el top k**, donde k es el número de predios que marca la regla base (comparación con el mismo esfuerzo);
- calibración: Brier y error absoluto medio por decil.

**Criterio de aceptación (fijado antes de estimar):**
1. El modelo combinado supera a la línea base en PR-AUC **y** en precisión top-k, fuera de muestra, en al menos 5 de los 6 grupos de comunas.
2. Calibración: error absoluto medio por decil ≤ 1 punto porcentual (la tasa base es ~1,5%).
3. Si no se cumple 1, se usa la regla base con su tasa histórica como probabilidad. Si no se cumple 2, se recalibra con regresión isotónica sobre las predicciones fuera de muestra y se reporta.

## 4. Niveles
Se definen por **múltiplos de la tasa base** (r = tasa de cambio del universo en 2022–2026), para que sean comparables:
- **A:** probabilidad ≥ 4 r
- **B:** probabilidad ≥ 2,5 r
- **C:** probabilidad ≥ 1,5 r
- Bajo C no es oportunidad.

El **tipo** que se muestra es el de mayor razón probabilidad ÷ tasa base (redesarrollo o ampliación). **Ensamble:** manzana con ≥ 2 predios A o B de redesarrollo. Limitación: no sabemos si los predios son contiguos (falta la geometría de predios del SII); se informa como "en la misma manzana".

**Ahorro de contribuciones:** no se modela de nuevo. Se usan las señales fuertes del auditor con su ahorro estimado, y el nivel se asigna por ahorro anual (A ≥ $200 mil, B ≥ $80 mil, C el resto).

## 5. Salidas y visibilidad
- `data/marts/oportunidades_2026_2.parquet`: por rol con tipo, probabilidad, nivel y razones. **No se publica**: queda para el listado limitado.
- `data/marts/oportunidades_comuna.parquet` y `oportunidades_microbarrio.parquet`: agregados (base, A/B/C, densidad por cada 1.000 predios, m² de terreno, manzanas con ensamble). Estos sí pueden ir al atlas público.
- Reporte: `data/staging/_reportes/oportunidades.json` (validación completa, por grupo de comunas).

## 6. Registro de cambios y resultados
(se completa después de estimar)
