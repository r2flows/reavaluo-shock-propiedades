# Datos que faltan: fuentes reales e inferencias (proxies)

Fecha: 29-11-2026. Complementa `docs/diligencia_terrenos.md`. Código: `src/producto/proxies.py`. Validaciones: `data/staging/_reportes/proxies_validacion.json`.

**Regla:** una inferencia entra a la ficha o a la carpeta solo si su validación muestra poder predictivo. Se muestra como indicio, con su fuente, y su resultado se registra aquí aunque no sirva.

## 1. Inferencias con datos que ya tenemos (etapa 1: hecha)

| Inferencia | Cómo | Validación | Resultado | Estado |
|---|---|---|---|---|
| **Potencial de desarrollo** (lo construido es poco frente a la manzana) | Casa sin copropiedad con un coeficiente construido (m² construidos ÷ m² de terreno) menor que la mitad de la mediana de su manzana (manzanas con ≥ 5 casas) | Marcadas con el catastro 2022-1S; resultado en 2026-2S: rol dado de baja (fusión, demolición, loteo) o ampliación ≥ 10% | Marcadas (35.768): 0,94% de bajas y 2,3% de ampliaciones (3,25% cambian). Resto (1,05 MM): 0,15% y 1,27% (1,42%). **2,3 veces más** | ✅ En la ficha y la carpeta (nivel informativo). 36.162 casas marcadas en 2026-2S |
| **Herencia pendiente** (pérdida de la rebaja del adulto mayor) | Rol con rebaja de 100% o 50% en 2021-2S que pasa a pagar completo en 2022-1S | ¿Más transferencias en el F2890 entre 2022 y 2026? | Pierde: 7,6%. Mantiene: 8,2%. **Sin señal.** Además, desde 2022 casi no hay transferencias sin monto, así que las herencias apenas se ven en el F2890. El reavalúo 2022 (tope de avalúo del beneficio) confunde la pérdida | ❌ No se muestra. Además sería una inferencia sensible (Ley 21.719) |
| **Distancia al Metro** | Estación más cercana al centro del microbarrio (OpenStreetMap) | ¿Explica el UF/m² dentro de cada comuna? | Elasticidad −0,003 (e.e. 0,008) en 1.973 microbarrios: **sin efecto** a esta escala | ℹ️ Se muestra como dato del entorno, no entra al valor |
| **Hipoteca probable** | Venta con precio en los últimos 20–25 años × proporción de compras con crédito | Requiere certificados de gravámenes reales (casos de Christian) | Pendiente | ⏸ No se muestra hasta validarla; la ficha ya pide siempre el certificado de gravámenes |

## 2. Capas públicas (etapa 2): licencias revisadas antes de descargar

| Capa | Fuente | Licencia o términos | Estado |
|---|---|---|---|
| **Huellas de edificios** (construcciones no registradas) | [Google Open Buildings](https://sites.research.google/open-buildings/) v3 (incluye Chile; versión 2.5D temporal por confirmar) | **CC BY 4.0 u ODbL, a elección** | ✅ Descargado y procesado (29-11-2026), ver §2.1. **No validado:** no se muestra |
| **Zonificación del plan regulador metropolitano** | Servicio de mapas [MINVU GeoIDE, capa PRMS](https://geoide.minvu.cl/server/rest/services/IPT/PRMS/MapServer?f=pjson) | Términos de reutilización no publicados en lo revisado | 📨 Solicitud por Transparencia redactada: `docs/solicitud_transparencia_minvu.md` (también pide los planes reguladores comunales y los campamentos) |
| **Remoción en masa** | [SERNAGEOMIN, servicio de mapas](https://sdngsig.sernageomin.cl/gissdng/rest/services/Remociones_en_masa_Chile/Remociones_en_Masa_Chile/MapServer) y Portal GeoMin | No confirmados | ⏸ Revisar los términos del Portal GeoMin |
| **Campamentos** | [MINVU, catastro de campamentos](https://www.minvu.gob.cl/catastro-campamentos/) ([servicio de mapas](https://geoide.minvu.cl/server/rest/services/Catastros/Catastros_campamentos/MapServer/layers)) | Uso con cita del ministerio (según la edición 2019); el servicio de mapas podría ser la edición 2018–2019 | ⏸ Confirmar la edición 2024 y sus condiciones |
| **Derechos de agua** | DGA: [Catastro Público de Aguas (SIAC)](https://siac.mop.gob.cl/) y un dataset nacional 2025 en un catálogo abierto (sin verificar) | Consulta individual; descarga masiva no confirmada | 📨 Solicitud por Transparencia redactada, sin datos personales de los titulares: `docs/solicitud_transparencia_dga.md` |
| **Censo 2024 por manzana** | INE ([visor de manzanas y Redatam](https://www.ine.gob.cl/press-room/news/2026/02/09/ine-provides-new-tools-for-accessing-and-analyzing-information-from-the-2024-census)) | Licencia no confirmada | ⏸ Revisar en censo2024.cl |

### 2.1 Huellas de edificios: resultado
- **Datos:** `src/etl/open_buildings.py`. La celda S2 «967» (950 MB) trae 9,56 millones de edificios del centro de Chile. Quedan 1.752.218 edificios con confianza ≥ 0,70 dentro de los microbarrios del Gran Santiago, con 217,6 km² de huella. Se descartaron:
  - 7.168.047 fuera del Gran Santiago;
  - 452.846 con confianza menor que 0,70;
  - 191.633 fuera de los polígonos de microbarrio.
- **Validación:** en 828 microbarrios de casas (≤ 20% de copropiedad y ≥ 100 casas), ¿la razón huella ÷ m² construidos del catastro 2022-1S anticipa la tasa de ampliaciones que el SII registró entre 2022-1S y 2026-2S?
- **Resultado: no.** Pendiente 0,0001 (e.e. 0,0003, t = 0,4). Por cuartil de la razón (0,65 / 1,2 / 2,0 / 3,5), la tasa de ampliación es plana: 1,17% / 1,20% / 0,97% / 1,09%.
- **Lectura:** la razón es demasiado dispersa para medir subdeclaración. Lo más probable:
  - los polígonos de microbarrio son aproximados (Voronoi de direcciones geocodificadas) y asignan mal los edificios de los bordes;
  - la huella incluye construcciones no habitacionales y anexos.
- **Para retomarlo:** hace falta la geometría de manzanas del SII (solicitud por Transparencia en borrador) para comparar por manzana o por predio. Hasta entonces no se muestra.

**Prerrequisito de todo lo geográfico:** ubicar cada rol en el mapa. Hoy tenemos polígonos aproximados por microbarrio. Siguientes pasos: geocodificar con un servidor propio con datos de OpenStreetMap (el servicio público no permite uso masivo) y enviar la solicitud de cartografía al SII (borrador en `docs/solicitud_transparencia_sii.md`).

## 3. Lo que solo se obtiene con el documento o con un convenio
- Deuda de contribuciones: Tesorería.
- Hipotecas y embargos reales: Conservador.
- Juicios: Poder Judicial (búsqueda por nombre o RUT).
- Precios de oferta y arriendos: portales, con acuerdo.

Las inferencias solo indican cuándo vale la pena pedir el documento.
