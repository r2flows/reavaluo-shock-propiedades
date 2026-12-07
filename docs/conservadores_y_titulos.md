# Conservadores de Bienes Raíces y estudio de títulos: situación de datos y opciones

Fecha: 24-11-2026. Es una herramienta separada del estudio académico; no cambia `docs/analysis_plan.md`.

## 1. Situación (lo verificado)

**Marco legal: Ley 21.772**, que reforma el sistema registral y notarial.
- Fue publicada el 1-10-2025 y entró en vigencia general el 2-4-2026 (según Cuatrecasas).
- El texto consolidado de la Ley del Registro Conservatorio se leyó en el reporte de la Academia Judicial (nov. 2025).
- Art. 5 bis: los conservadores deben tener medios electrónicos para:
  - emitir copias y certificados electrónicos;
  - intercambiar información con otros organismos;
  - dar acceso remoto a un **repositorio digital** con copias electrónicas de las inscripciones. Sus características técnicas las fijará un reglamento de los ministerios de Justicia y de Hacienda.
- Art. 5 bis N°5: en su sitio web, los usuarios deben poder **consultar gratis los índices de sus registros y las inscripciones practicadas**, y solicitar nuevas inscripciones.
- Plazos: según Cuatrecasas, las obligaciones electrónicas rigen **6 meses después de publicado el reglamento**. No encontramos la fecha de ese reglamento.
- Art. 78: la inscripción de dominio debe indicar el **rol de avalúo fiscal**, la dirección y la superficie, y además la cédula de identidad del adquirente. El rol pasa a ser la llave común con el catastro del SII, pero cada inscripción contiene datos personales.
- Art. 5 ter: los conservadores responden en 30 días los requerimientos de información de **órganos del Estado**, no de particulares.
- Art. 3: cada conservador debe exhibir un cuadro con las comunas de su jurisdicción.

**Oferta actual del CBR de Santiago** (fichas de ChileAtiende):
- Certificados en línea, con cuenta y pago: dominio vigente e hipotecas y gravámenes (GP). El de dominio vigente llega en unas 2 horas hábiles.
- Una **"carpeta de estudio de títulos de hasta 10 años"**, en unos 5 días hábiles. Los bancos suelen pedir certificados con menos de 30 días.
- Para algunos registros antiguos, el Archivo Nacional entrega copias con ClaveÚnica.

**Lo que no existe** (o no encontramos):
- API pública ni datos masivos de ningún Conservador.
- Términos de uso publicados que autoricen la extracción automatizada.
- Un proveedor chileno que haga estudios de títulos automatizados vía API.

**Jurisdicción por comuna** (`src/etl/ref/cbr_por_comuna.csv`):
- **Verificado** con el mapa de jurisdicción de cbrsanmiguel.cl: el CBR de San Miguel atiende San Miguel, La Cisterna, La Granja, El Bosque, San Ramón, San Joaquín, Lo Espejo y La Pintana.
- Pedro Aguirre Cerda queda fuera de ese mapa; el sitio de San Miguel anuncia un nuevo Conservador de Pedro Aguirre Cerda.
- La Florida no pertenece a San Miguel; falta confirmar si es Santiago o Puente Alto.
- El resto sigue `por_verificar`: los sitios de Puente Alto y San Bernardo no resolvieron por DNS y conservadores.cl tenía el certificado vencido.

## 2. Opciones

| # | Opción | Qué permite | Estado / requisito | Recomendación |
|---|---|---|---|---|
| A | **Pre-informe por rol + certificados que compra el abogado** | Saber qué pedir, a qué CBR y de qué años; alertas antes de leer los títulos | **Hecho**: `src/titulos/preinforme.py`, privado y sin datos personales | Usar ya |
| B | Consulta gratuita de índices e inscripciones (art. 5 bis N°5) | Ubicar fojas, número y año de una inscripción sin pagar | Depende de que cada CBR la implemente. Solo consulta individual, hecha por el profesional. **No** extraer en masa: datos personales (Ley 21.719) y sin términos que lo autoricen | Monitorear los sitios de los CBR de la RM |
| C | Repositorio digital del reglamento (art. 5 bis N°3 c) | Posible acceso remoto estandarizado e interoperabilidad | Reglamento pendiente; vigencia 6 meses después | Seguir su publicación en el Diario Oficial |
| D | Convenio con un CBR o un proveedor tecnológico | Integración B2B (por ejemplo, pedir certificados desde el pre-informe) | Requiere una persona jurídica, un contrato y una evaluación de protección de datos | Evaluar si el producto B2B tiene demanda |
| E | Lector de certificados que sube el abogado (PDF procesado en memoria) | Cruzar la cadena de inscripciones con el F2890: años sin inscripción, montos o rol distintos | **Contradice la regla de CLAUDE.md** de no vincular rol y dueño, aunque no se guarde nada | Solo con una decisión explícita y un cambio registrado de la regla |
| F | Ley de Transparencia ante el CBR | — | Los CBR son auxiliares de la administración de justicia; la aplicabilidad de la Ley 20.285 está por confirmar | No prioritario |

## 3. Pre-informe: qué hace hoy

`.venv/bin/python -m src.titulos.preinforme 13101-152-779`, o con `--comuna "San Joaquín" 4819-25`, o con `--lote archivo.txt`.
La salida va a `privado/preinformes/<rol>.html`, que está en `.gitignore`.

Contenido:
- identificación y avalúo;
- rol matriz y roles de bien común;
- historia del rol en 2021-2S, 2022-1S y 2026-2S;
- cadena de transferencias del F2890, con las fechas de escritura e inscripción;
- guía de qué inscripciones pedir: las de los últimos 10 años más la anterior que completa el plazo;
- contribuciones 2027 estimadas;
- lista de lo que no cubre.

Alertas:
- precio menor al 50% de lo típico del microbarrio (cuota de derechos, venta entre relacionados o lesión enorme);
- inscripción anterior a la escritura;
- venta en bloque;
- rol nuevo o dado de baja;
- cambio de destino;
- salto de avalúo;
- exención especial.

Límites:
- El F2890 no trae fojas ni número, así que la búsqueda en el CBR se hace por fecha de inscripción.
- Las fechas imposibles (año menor a 1950 o futuro) se descartan y se informa cuántas fueron.

## 4. Decisiones del usuario (24-11-2026)
El usuario aprobó el servicio privado con clave, la opción E (lector de certificados), verificar los CBR por comuna y flexibilizar la regla de CLAUDE.md.

## 5. Cambio de regla y servicio privado
**Regla anterior:** «Nunca guardar RUT, nombres ni otros datos personales. No construir nada que vincule un rol con su dueño».

**Regla nueva** (CLAUDE.md):
- Sigue prohibido **guardar** datos personales en cualquier archivo o base.
- Vincular un rol con su dueño solo se permite en el servicio privado de títulos, con certificados que el usuario sube para un encargo concreto. Se procesan en memoria, se muestran y se descartan.
- Siguen prohibidos los logs, la publicación y los índices masivos rol→dueño.

**Servicio** `preinforme-titulos` (Railway, mismo proyecto que el atlas). Desde el 06-12-2026 la marca es **Avalia** y el dominio
**https://avalia.agentloop.lat** (CNAME en Namecheap hacia Railway). Con la variable `DOMINIO_CANONICO=avalia.agentloop.lat`
la URL vieja `*.up.railway.app` redirige con 301 a la misma ruta, salvo `/salud` y `/version`. Medición agregada sin datos
personales, contacto y aviso de privacidad: ver `docs/comercial/plan.md`.
- **Código:** `src/titulos/app.py` (FastAPI) y `certificados.py`, que lee el texto del PDF y extrae fojas, número, año, roles, personas con cédula, montos y cargas, y luego cruza con el F2890.
- **Datos:** `src.titulos.empaquetar` deja unos 210 MB en `privado/servicio/datos`. `src.titulos.construir_servicio` arma `privado/servicio/build`. Ambas carpetas están fuera de git.
- **Seguridad:**
  - Rutas abiertas desde el 28-11-2026 (§6), con límite de consultas por IP. HTTP Basic (`autenticar`) queda disponible para volver a cerrar una ruta, con bloqueo de 15 minutos tras 10 intentos fallidos por IP.
  - Respuestas `no-store` y `noindex`, con CSP estricta.
  - Sin registro de accesos, sin base de datos y sin escritura de archivos.
  - Desde el 06-12-2026 las credenciales son opcionales para arrancar; una ruta cerrada sin credenciales válidas (clave de al menos 16 caracteres) responde 503 y no se abre.
- **Rutas (desde el 06-12-2026, etapa 2 de integración):** `/` portada con las herramientas por público; `/titulos` pre-informe (antes en `/`); `/reclamo`, `/carpeta`, `/terreno`, `/oportunidades`; `/mapa/` el atlas del avalúo, que antes era un sitio aparte. El servicio `atlas-avaluo-santiago` queda como redirección a `/mapa/` (`web/deploy/`). El atlas tiene su propia CSP (d3 de cdnjs y fuentes de Google) y se puede guardar en caché; el resto mantiene la CSP estricta.
- **Actualizar (desde el 06-12-2026):** `.venv/bin/python -m src.publicar` corre los tests, revisa que los datos sean posteriores a su código, construye (atlas, paquete de datos si cambió y carpeta de despliegue) y prueba el paquete construido en local. Con `--desplegar` (y `RAILWAY_PROYECTO` en el entorno) además hace `railway up` y repite la prueba en producción cuando `/version` cambia. **Datos en un volumen (desde el 07-12-2026):** con las regiones, el paquete de datos (~280 MB) supera el límite de subida de `railway up` (rechazó 259 y 323 MB; aceptó 184). Los datos viven en el volumen `preinforme-titulos-volume`, montado en `/datos`, en una carpeta por versión (`/datos/{huella}/`, huella del contenido). `--desplegar` sube la carpeta si falta (`railway volume files upload`, que necesita una clave SSH registrada con `railway ssh keys add` y la carpeta `privado/servicio` enlazada con `railway link`), y el Dockerfile apunta `PREINFORME_DATOS` a ella, así código y datos cambian juntos. `/version` muestra la huella. Las carpetas viejas las borra una persona (la CLI no deja borrar a un agente); `publicar` imprime el comando. La redirección del atlas antiguo se despliega una sola vez desde `web/deploy/` con `railway up --ci --service atlas-avaluo-santiago`.
- **Límites:**
  - Los PDF escaneados (sin texto) no se leen, porque no hay OCR.
  - La extracción es heurística y el abogado debe verificarla.
  - El servicio tiene un único usuario compartido.

Fuentes:
- Ley 21.772 en BCN: https://www.bcn.cl/leychile/navegar?idNorma=255400
- Reporte de la Academia Judicial: https://academiajudicial.cl/wp-content/uploads/2025/11/Reporte_Actualizacion_Normativa_Ley_Sistema_Registral_vf.pdf
- Cuatrecasas: https://www.cuatrecasas.com/es/latam/publico/art/ley-21-772-reforma-sistema-registral-notarial
- ChileAtiende, carpeta de estudio de títulos: https://www.chileatiende.gob.cl/fichas/30436-carpeta-de-estudio-de-titulos-de-hasta-10-anos
- ChileAtiende, certificado GP: https://www.chileatiende.gob.cl/fichas/457-certificado-de-los-registros-de-hipotecas-gravamenes-y-prohibiciones-de-una-propiedad-gp

## 6. Acceso abierto (28-11-2026)
A pedido del usuario, el servicio quedó **sin clave** en todas sus rutas: pre-informe de títulos, lector de certificados, ficha de terreno y revisión de avalúo.
- Se mantiene la regla de fondo: los certificados que sube el usuario se procesan en memoria, se muestran y se descartan. No se guardan ni se registran.
- Límites por IP: 60 consultas cada 10 minutos y 20 lecturas de certificados cada 10 minutos.
- Riesgo asumido: cualquiera puede consultar el pre-informe de cualquier rol. El pre-informe no trae datos personales, porque el catastro y el F2890 no tienen nombres. Los nombres solo aparecen si el propio usuario sube un certificado, y solo se le muestran a él.
- Para volver a cerrar una ruta, se cambia `Depends(limitar)` por `Depends(autenticar)` en `src/titulos/app.py`.

## 7. Documentos de la propiedad: encargos a pedido sin guardar nada (06-12-2026)

**Decisiones del usuario:**
- El cliente pide y paga cada documento con su propia cuenta. El servicio le dice qué pedir, a quién, con qué datos, cuánto cuesta y cuánto tarda.
- No hay bots contra el Conservador, la Tesorería ni los municipios, y no se compra a nombre del cliente.
- No se guarda nada, así que no hace falta cambiar la regla de CLAUDE.md:
  - la lista se calcula a partir del rol, y el enlace `/documentos?cod=…&rol=…` la vuelve a generar;
  - los documentos que se suben se leen en memoria dentro de la petición, se muestran y se descartan.
- Fuentes: Conservador, deuda de contribuciones (Tesorería) y Dirección de Obras.

**Ruta `/documentos`** (`src/titulos/documentos.py`):
- **Apertura:** pide comuna y rol o dirección, ambos obligatorios. Va por GET, para que la lista quede en un enlace.
- **Lista:**
  - se arma con los trámites de la carpeta (`src/producto/carpeta.py`, `TRAMITES`) y las reglas de diligencia;
  - cada trámite trae cómo pedirlo, el costo, el plazo y los datos que exigen, según `src/etl/ref/tramites_documentos.csv`, con su estado de verificación y fecha de consulta;
  - suma la recepción final si el SII registra superficie construida.
- **Datos para el Conservador:**
  - El Conservador exige foja, número y año de la inscripción, y esos datos no están en el SII.
  - El F2890 sí da la fecha de la última inscripción.
  - La página indica sacarlos del título del vendedor, o del índice de propiedad del Conservador por apellido, comuna y año.
- **Expediente cruzado** (POST con los PDF):
  - `src/titulos/certificados.py` reconoce además el certificado de deuda de la Tesorería, el Certificado de Informaciones Previas y la recepción final. De los documentos de la Tesorería y la Dirección de Obras no extrae nombres ni RUT.
  - Cruces nuevos:
    - deuda vigente, y un certificado de deuda de más de un mes;
    - m² recibidos frente a m² del catastro (ampliaciones sin recepción);
    - afectación a utilidad pública, y vivienda no permitida en un rol habitacional;
    - zona del plan regulador.
  - El semáforo por tema marca «falta el documento» en dominio, gravámenes y deuda.
- **Sin escritura en disco:**
  - Starlette pasaba a un archivo temporal las subidas de más de 1 MB.
  - Ahora `MultiPartParser.max_file_size` es mayor que el tope de 40 MB por petición, y el middleware `tope_subidas` rechaza las subidas más grandes (413) o sin tamaño declarado (411) antes de leerlas.
  - Esto corrige también la carpeta y el pre-informe.

**Fuentes verificadas el 06-12-2026:**
- **CBR de Santiago** (fichas 436, 457 y 30436 de ChileAtiende):
  - copia con vigencia: $4.600;
  - gravámenes (GP): $6.600, y $2.000 más con litigios;
  - carpeta de 10 años: $13.500.
  - Todos piden foja, número y año.
- **Jurisdicción del CBR de Santiago** (conservador.cl/informacion/acerca/jurisdiccion), que publica 26 comunas:
  - quedan verificadas las 22 de nuestra lista;
  - La Florida solo hasta el límite de Diego Portales, así que queda `por_verificar`;
  - también lista Colina, Lampa y Til-Til.
- Los términos de uso de conservador.cl no mencionan el acceso automatizado. No aplica, porque no automatizamos.
- **Tesorería** (ficha 4393): el certificado de deuda es gratis e inmediato, pide región, comuna y rol, tiene un captcha y vale un mes.
- **Dirección de Obras:**
  - DOM en Línea (Minvu) ofrece más de 80 trámites con ClaveÚnica en los municipios que lo usan.
  - La planilla de comunas adheridas que enlaza minvu.gob.cl está eliminada, así que los trámites municipales siguen `por_verificar` por comuna.

**Pendiente:**
- verificar los CBR de Puente Alto, San Bernardo y Pedro Aguirre Cerda, y el resto de La Florida;
- verificar, para cada una de las 34 Direcciones de Obras, el canal, el costo y el plazo del Certificado de Informaciones Previas y de la recepción final.

## 8. Regiones centro-sur (Fase 10, 07-12-2026)
Desde la Fase 10, el servicio también cubre O'Higgins, Maule, Ñuble y Biobío: 117 comunas, con códigos SII 6101–6306, 7101–7403, 8101–8121 y 8201–8414.
- **Conservador por comuna:** `src/etl/ref/cbr_por_comuna.csv`, con estado `segun_ley`.
  - Cada comuna se asigna al Conservador del territorio de su juzgado de letras, según el Código Orgánico de Tribunales: arts. 33 (O'Higgins), 34 (Maule), 35 (Biobío) y 39 quáter (Ñuble), más el art. 447. Texto vigente consultado en leychile.cl el 07-12-2026.
  - Ejemplos: Tucapel (Biobío) depende del juzgado de Yungay (Ñuble); Marchigüe, del de Peralillo; Hualpén, del de Talcahuano.
  - En pantalla se muestra como «CBR de X (probable)» hasta confirmarlo en el cuadro de comunas que publica cada Conservador.
- **Trámites:** los costos y plazos verificados son solo los del CBR de Santiago. En las regiones se muestran las filas generales («según el Conservador»), y el SERVIU que se indica es el regional.
- **Códigos:** el SII mantiene Ñuble dentro de la región 8. El CUT de Ñuble (16xxx) coincide en número con los códigos SII de la RM sur, así que el CUT se usa solo a través de `comunas_cut.csv`. Hay tests que lo verifican (`tests/test_zonas.py`).
