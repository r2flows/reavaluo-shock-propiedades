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

### Desviaciones (29-11-2026, después de la primera estimación)
1. **Se excluye `tendencia_comuna`.** Sus valores para predecir (2022–2025: −29% a +20%) quedan fuera del rango de entrenamiento (2018–2021: −3% a +41%). Con coeficiente negativo, la extrapolación inflaba todas las probabilidades 2026: 31% de las casas quedaban en algún nivel, contra 11% fuera de muestra en el entrenamiento. Sin ella, la distribución 2026 (A 9.597 / B 24.277 / C 90.391) se parece a la del entrenamiento (A 10.967 / B 21.676 / C 84.940).
2. **El ensamble queda solo como dato descriptivo.** Fuera de muestra, los lotes A/B de redesarrollo en manzanas con otros lotes A/B no cambian más que los que están solos (bajas: 2,6% contra 3,1%; cualquier cambio: 6,7% contra 6,5%), y el coeficiente de "casas de la manzana con poco construido" es negativo. Se muestra "N lotes en la misma situación en la manzana", sin sumar al puntaje.
3. **Las razones siguen el signo de cada variable.** En la primera versión, una variable con valor bajo y coeficiente negativo producía una frase con el sentido invertido.
4. **Presentación (no cambia los niveles):** la densidad por comuna se calcula con A + B; C se informa aparte como "en observación". Con A + B + C, en algunas comunas más del 60% de las casas aparecería como "oportunidad", y la palabra perdería sentido.

### Resultado de la validación (modelo final, fuera de muestra por comunas)
| Resultado | Tasa base | Gana a la regla (grupos) | Precisión promedio: modelo vs regla | AUC | Error de calibración por decil |
|---|---|---|---|---|---|
| Cualquier cambio | 1,48% | **6 de 6** | 3,4% vs 1,6% | 0,63 | 0,16 pp |
| Redesarrollo (baja del rol) | 0,18% | **6 de 6** | 3,0% vs 0,3% | **0,86** | 0,02 pp |
| Ampliación | 1,30% | **6 de 6** | 2,3% vs 1,4% | 0,61 | 0,10 pp |

**Criterio de aceptación (§3): cumplido** (6 de 6 grupos; calibración ≤ 1 pp).

Tasa observada fuera de muestra por nivel ("cualquier cambio" en 4 años):

| Nivel | Predios | Tasa observada | Veces la base |
|---|---|---|---|
| A | 10.967 | 7,1% | 4,8 |
| B | 21.676 | 5,4% | 3,7 |
| C | 84.940 | 3,1% | 2,1 |
| Sin nivel | 969.498 | 1,2% | 0,8 |

**Qué mueve la probabilidad** (coeficientes estandarizados del modelo combinado):
- terreno grande (+0,38);
- construye poco frente a su manzana (−0,19 en log del coeficiente relativo);
- pocas casas de la manzana con poco construido (−0,14);
- manzana que ya se densifica con copropiedad (+0,10);
- antigüedad (+0,04).

### Salida 2026-2S (horizonte 2026–2030)
- Universo: 1.092.410 casas sin copropiedad en manzanas con ≥ 5 casas.
- Oportunidades de desarrollo: **9.597 A, 24.277 B y 90.391 C** (72.554 de redesarrollo y 51.711 de ampliación). 2.994 manzanas tienen 2 o más lotes A/B de redesarrollo (dato descriptivo).
- Ahorro de contribuciones (auditor): 938 A, 398 B y 231 C.
- Densidad A + B: mediana de 15 por cada 1.000 casas por comuna. Máximos: Lo Barnechea (442), Vitacura (220), Las Condes (178) y Providencia (178), por los terrenos grandes.
- **Limitación:** supone que la relación 2022–2026 se mantiene en 2026–2030. Un cambio de normativa (planes reguladores) o de ciclo inmobiliario la altera. Se revalida cuando haya un catastro posterior.

### Etapa 2: capa pública en el atlas (29-11-2026)
- **Capa "Oportunidades"** en `web/mapa.html`, alimentada por `src/presentacion/agregados.py`. La capa de lentes que ya existía pasó a llamarse "Lentes".
- **Indicadores por comuna:**
  - A + B por cada 1.000 casas;
  - casas con nivel A;
  - hectáreas de terreno A + B;
  - manzanas con 2 o más lotes A/B;
  - viviendas con indicio fuerte de error de avalúo por cada 1.000.
- **Por microbarrio:** A + B por cada 1.000 casas e indicio de error por cada 1.000.
- **Privacidad:** solo conteos agregados, nunca roles. Los microbarrios con menos de 30 casas en el universo quedan sin dato.
- **Glosario:** "Oportunidades de desarrollo" e "Indicio de error de avalúo", con las tasas observadas por nivel y la advertencia de que es una probabilidad y no una certeza.

### Calibración de la cola (29-11-2026, etapa 3)
5. **Recalibración de Platt** sobre las predicciones fuera de muestra (desviación). Al revisar la vista de comuna aparecieron probabilidades de hasta 72% en terrenos de varias hectáreas. La cola alta tiene señal (los terrenos de 1 ha o más cambiaron 16,5%), pero el modelo la exageraba: predecía 25% o más donde se observó 24%, y 15–25% donde se observó 12%. Se descartó la isotónica porque deja saltos en tramos de pocos casos.
   - **Calibración evaluada también fuera de muestra:** 2–4% predicho → 2,8% observado; 4–6% → 5,2%; 6–10% → 5,8%; 10–20% → 9,9%; 20% o más → 20,2%.
   - **En la interfaz,** las probabilidades de 10% o más se muestran como "10% o más (menos preciso)".
   - **Niveles 2026 con la probabilidad calibrada:** A 7.837 / B 22.786 / C 89.543.

### Etapa 3: vista por comuna en el servicio (`/oportunidades`)
- **Código:** `src/producto/oportunidades_ui.py` y la ruta en `src/titulos/app.py`. Sin JavaScript: mapa SVG armado en el servidor y filtros por formulario (GET, enlaces que se pueden compartir).
- **Nivel 1:** tabla de comunas ordenada por A + B por cada 1.000 casas, con enlace a cada una.
- **Nivel 2 (comuna):**
  - 4 cifras: A, B, hectáreas A + B y casas con indicio de error de avalúo;
  - mapa de microbarrios por quintil, con su nombre y valor al pasar el cursor, y sin dato si tiene menos de 30 casas;
  - filtros: tipo, nivel, terreno mínimo, microbarrio y "solo manzanas con 2+ lotes A/B";
  - listado ordenado por probabilidad (o por ahorro), **limitado a 30 filas por consulta**, además del límite de 60 consultas cada 10 minutos por IP.
- **Nivel 3:** cada fila lleva a la ficha de terreno y a la carpeta, que ya existían.
- **En pantallas chicas,** la tabla pasa a tarjetas.

### Fase 10: regiones centro-sur y corrección de un empate (07-12-2026)
- **Regiones:** el modelo se estima, valida y calibra **por zona**, con la misma especificación (§1–§5) y GroupKFold por comuna dentro de cada zona: Gran Santiago, O'Higgins, Maule, Ñuble y Biobío. Las regiones no cambian el modelo del Gran Santiago. Sus validaciones quedan en `oportunidades.json`, bajo `regiones`.
- **Corrección (no es un cambio de especificación):**
  - **El error:** la variable `clase_calidad_principal`, de donde salen el material y la calidad, se calculaba con `mode().first()`. Cuando dos clases empataban en número de líneas, el resultado dependía del orden interno de Polars y cambiaba entre corridas, en ~5% de los roles.
  - **La corrección:** desde ahora el empate se resuelve por la mayor superficie construida y, si persiste, por orden alfabético (`src/features/avaluo_construccion.py`).
  - **Efecto en el Gran Santiago:**
    - oportunidades: de 121.733 a 122.741 predios; 109.681 mantienen tipo y nivel;
    - auditor de avalúo: de 20.674 a 20.176 señales, con 19.888 en común;
    - las contribuciones 2027 estimadas no cambian.
  - **Verificación:** la cadena completa se corrió dos veces seguidas con resultados idénticos (`src.etl.huella_gs`).
