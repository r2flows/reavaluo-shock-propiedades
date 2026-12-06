# Plantilla del CRM (planilla del usuario, fuera del repo)

El CRM tiene datos personales (nombres, teléfonos y correos de contacto), así que **no va en el repo ni en `data/`** (CLAUDE.md). Se lleva en una planilla privada del usuario. En el repo y en `bitacora.md` solo quedan totales.

## Columnas
| Columna | Valores |
|---|---|
| id | Correlativo (p. ej. P-001) |
| fecha_primer_contacto | AAAA-MM-DD |
| segmento | corredor, dueño, abogado, terreno |
| canal | prima, wa, correo, li, gremio, grupo, prensa, charla |
| experimento | E1 … E9 |
| variante | a, b, c |
| codigo_utm | Para corredores beta: c-01, c-02, … |
| organizacion | Nombre de la corredora o estudio (dato comercial) |
| contacto | Nombre y canal de contacto comercial |
| estado | contactado → respondió → demo → activo → pagaría · o descartado / no contactar |
| fecha_demo | AAAA-MM-DD |
| p1_tiempo_ahorrado | Texto |
| p2_que_falta | Texto |
| p3_uso_proxima_semana | sí, no, quizás |
| p4_precio | <10k, 10–30k, >30k, por carpeta, no pagaría |
| carpetas_2_semanas | Número (se pregunta en el seguimiento) |
| proximo_paso | Texto y fecha |
| no_contactar | sí o no. Si es sí, no se le vuelve a escribir |

## Definiciones
- **Activo:** generó 3 o más carpetas o listas de documentos en 2 semanas, según su respuesta en el seguimiento o según las visitas de su código en el reporte.
- **Pagaría:** en la pregunta 4 respondió un rango distinto de «no pagaría».
