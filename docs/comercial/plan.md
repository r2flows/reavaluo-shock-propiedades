# Plan comercial de Avalia: primeros clientes, medir qué funciona y luego invertir

Fecha: 06-12-2026. Sitio: https://avalia.agentloop.lat. Es un plan de producto y no cambia `docs/analysis_plan.md`.

## Decisiones del usuario (06-12-2026)
- Corredores y dueños **en paralelo**.
- **Cero presupuesto** en publicidad al comienzo.
- La marca es **Avalia**, presentada como proyecto en beta, sin empresa aún. No se cobra.
- **Requisito central:** cada acción debe enseñar qué funciona, para invertir y escalar con números.

Hay una ventana de tiempo: el reavalúo rige desde el 1-1-2027 y el SII envía las cartas desde abril. Para los dueños, la ventana es de enero a mayo de 2027.

## 1. El embudo

| Paso | Corredores | Dueños | Dónde se mide |
|---|---|---|---|
| Alcance | Contactados y asistentes a charlas | Vistas de publicaciones, prensa, grupos | CRM, estadísticas de cada red |
| Visita | Abren el enlace | Llegan al sitio | `/estadisticas` y `src.comercial.reporte` (visitas por `utm_source`) |
| Activación | Generan su primera carpeta o lista de documentos | Ven su revisión de avalúo | Igual: eventos «informe» |
| Contacto | Responden o agendan una demo | Clic en WhatsApp o correo | CRM y eventos «contacto» |
| Uso repetido | 3 o más carpetas en 2 semanas | Vuelven o comparten | Código del corredor en su `utm`, y el CRM |
| Disposición a pagar | Dicen «pagaría X» o aceptan un piloto | Pagarían por un expediente | CRM: pregunta 4 de la demo |

### Convención de enlaces con utm

Todos los enlaces que salen llevan `utm_source` (canal) y `utm_campaign` (pieza o variante).

| Canal | `utm_source` | `utm_campaign` (ejemplos) |
|---|---|---|
| Instagram / Facebook / LinkedIn | `ig`, `fb`, `li` | `comuna-nunoa`, `variante-b` |
| WhatsApp o correo en frío | `wa`, `correo` | `variante-a`, `variante-b`, `variante-c` |
| Grupo vecinal | `grupo` | `comuna-macul` |
| Prensa | `prensa` | `enero`, `abril` |
| Charla o gremio | `charla` | El nombre corto de la charla |
| One-pager | `onepager` | `v1` |
| Corredor beta (canal hacia dueños) | `c-01`, `c-02`, … | `clientes` |

Ejemplo: `https://avalia.agentloop.lat/reclamo?utm_source=ig&utm_campaign=comuna-nunoa`

El código `c-NN` de cada corredor se anota en el CRM, nunca en el repo.

## 2. Experimentos

| # | Segmento | Canal | Acción | Meta mínima | Semanas |
|---|---|---|---|---|---|
| E1 | Corredores | Red de la prima | Demo con la prima y presentación a 10 colegas | 5 demos y 2 activos | 2–4 |
| E2 | Corredores | WhatsApp o correo en frío | 15 por semana, variantes A, B y C rotando, con 2 seguimientos | 10% responde y 5% llega a demo | 2–7 |
| E3 | Corredores | LinkedIn manual | 2 publicaciones y 10 mensajes por semana | 3 demos | 2–7 |
| E4 | Corredores | Gremios y comunidades | Charla o demo gratis para socios | 20 asistentes y 5 activos | 3–8 |
| E5 | Corredores → dueños | Corredor como canal | El corredor comparte la revisión de avalúo con su código | 50 revisiones atribuidas | 4–12 |
| E6 | Dueños | Instagram y Facebook orgánico | «Comuna de la semana», 2 publicaciones por semana | 300 visitas y 3% activación | 3–12 |
| E7 | Dueños | Grupos vecinales y juntas de vecinos | Una publicación por comuna con permiso; charlas a adultos mayores | 200 visitas o una charla con más de 20 personas | 3–10 |
| E8 | Dueños | Prensa | Nota con datos a 10 periodistas en enero; repetir en abril | 1 nota publicada | 5–8 |
| E9 | Abogados | Correo directo | 5 estudios de títulos | 2 demos | 6–10 |

**Regla al cumplirse el plazo de cada experimento:**
- **Cortar** si llega a menos del 50% de la meta, después de probar al menos 2 variantes.
- **Iterar** si llega entre el 50% y el 100%: se cambia una sola variable y se repite.
- **Escalar** si supera la meta: se duplica el esfuerzo y pasa a ser candidato a inversión.

## 3. Ritmo semanal (cada lunes, 30 minutos)
1. **Exportar los logs y armar la tabla:**
   ```
   railway logs --service preinforme-titulos --project 87f3f391-0269-44ff-90a0-971439331c03 --environment production > privado/comercial/logs_AAAAMMDD.txt
   uv run python -m src.comercial.reporte privado/comercial/logs_*.txt --desde 2026-12-08
   ```
2. **Actualizar el CRM:** contactos, respuestas, demos, activos y «pagaría».
3. **Decidir por experimento:** sigue, se itera o se corta, con su motivo, en `bitacora.md`. Solo números agregados, sin nombres.
4. **Fijar las acciones de la semana:** cuántos contactos, qué piezas y qué charlas.
5. **Producto:** anotar las 3 objeciones o pedidos más repetidos.

**Límite del método:**
- Los logs de Railway tienen una retención limitada, así que hay que exportarlos cada semana.
- `/estadisticas` solo muestra lo ocurrido desde el último despliegue.

## 4. Cuándo invertir dinero
**Métricas a calcular entre la semana 6 y la 12:**
- **Costo por activo:** horas por canal × valor de la hora ÷ activos.
- **Conversión de activo a «pagaría»** y **precio mediano declarado**.
- **Valor estimado de un cliente:** precio × meses de uso esperados. Supuesto inicial para corredores: 12 meses. Se ajusta con la retención real.

**Reglas para gastar:**
1. **Meta Ads para dueños.** Se prueba en marzo o abril con un tope de $100.000 a $150.000 en 2 semanas. Requisitos:
   - E6 o E7 con al menos 3% de activación;
   - al menos 1% de las activaciones termina en contacto;
   - una oferta pagada que ya revisó el abogado tributario.
   
   Se sigue invirtiendo solo si el costo por activación es menor a un tercio del valor estimado de un dueño.
2. **Corredores.** Antes de pagar publicidad, escalar con personas y alianzas:
   - **piloto pagado** con 3 corredoras, si hay 8 o más activos y 3 o más que «pagarían»;
   - después, **alianza con un gremio**;
   - recién después, **LinkedIn Ads**, con el mismo tope de prueba.
3. **Formalizar.** Con el primer piloto pagado acordado, se forma la sociedad, se emiten facturas y se fija un precio público.

**Escalar** es duplicar solo los canales en «escalar» y documentar el proceso, para que lo repita otra persona (Christian para terrenos, o un vendedor a comisión).

## 5. Calendario
- **Semana 1 (8–14 dic):**
  - dominio avalia.agentloop.lat y marca Avalia;
  - medición, contacto y privacidad;
  - el usuario crea las cuentas de Avalia en Instagram, Facebook y LinkedIn;
  - CRM.
- **Semana 2:**
  - materiales listos;
  - E1: demo con la prima;
  - E2 y E3: primeros contactos;
  - lista de 100 corredoras con datos comerciales públicos, en el CRM.
- **Semanas 3–5:**
  - E2 y E3 a ritmo constante;
  - E4: gremios;
  - E6: comuna de la semana;
  - E7: grupos vecinales;
  - pausa razonable en las fiestas.
- **Semana 5 o 6 (enero):**
  - E8: nota de prensa;
  - revisión de mitad de período.
- **Semanas 7–10:**
  - duplicar lo que escaló;
  - E5: códigos de corredor;
  - E9: abogados;
  - oferta pagada y revisión legal.
- **Semanas 11–12:**
  - revisión final;
  - decidir el piloto B2B y la prueba de Meta Ads de abril.

## 6. Reglas
- **Datos personales:** prospectos, contactos y respuestas van en el CRM del usuario, fuera del repo y de `data/` (CLAUDE.md). Los logs exportados van en `privado/`.
- **Sin automatizar:** LinkedIn y WhatsApp se usan a mano y no se compran bases. Cada mensaje promocional identifica al remitente y ofrece dejar de recibir mensajes (Ley 19.496, art. 28 B; verificar su alcance en el trato entre empresas).
- **Contenido honesto:** sin promesas de ahorro. Las cifras son estimaciones no oficiales y no son asesoría tributaria ni legal.
- **Capacidad:** antes de enviar la nota de prensa, revisar el límite de 60 consultas cada 10 minutos por IP y la memoria del servicio.
