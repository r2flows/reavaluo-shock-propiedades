# Borrador: solicitud de acceso a información pública al MINVU (Ley 20.285)

**Canal:** Portal de Transparencia del Estado → Ministerio de Vivienda y Urbanismo → "Solicitud de acceso a la información" (https://www.portaltransparencia.cl). La envía el solicitante; sus datos se completan en el formulario del portal, no en este archivo.

**Organismo:** Ministerio de Vivienda y Urbanismo (MINVU), con copia a la SEREMI MINVU Región Metropolitana si el portal lo permite.

---

**Información solicitada:**

Solicito copia, en formato digital geoespacial (shapefile, GeoPackage o GeoJSON, en el sistema de referencia que el Ministerio utilice), de las siguientes capas que el MINVU ya publica como servicios de mapas en su Infraestructura de Datos Geoespaciales (geoide.minvu.cl), con sus atributos y su fecha de actualización:

1. **Plan Regulador Metropolitano de Santiago (PRMS) vigente, con sus modificaciones**: zonificación, límite de extensión urbana, áreas de riesgo (inundación, remoción en masa, quebradas, fallas geológicas) y vialidad estructurante con sus afectaciones de utilidad pública. Corresponde al servicio `IPT/PRMS` del GeoIDE MINVU.
2. **Planes Reguladores Comunales vigentes** de las comunas de la Región Metropolitana que el Ministerio tenga digitalizados (zonificación y vialidad con afectaciones de utilidad pública), indicando la fecha de vigencia de cada uno.
3. **Catastro Nacional de Campamentos**, edición más reciente (2024 o posterior), con la geometría o la ubicación de cada campamento y su estado. Corresponde al servicio `Catastros/Catastros_campamentos` del GeoIDE MINVU o a su versión actualizada.

Solicito además que se informen las **condiciones de uso y reutilización** de estas capas, en particular si pueden usarse para fines comerciales citando al Ministerio como fuente.

No solicito datos personales. Las capas pedidas son instrumentos de planificación territorial e información que el Ministerio ya pone a disposición del público en sus visores, y la solicitud solo pide entregarlas en un formato reutilizable.

**Finalidad (opcional):** informar a compradores, corredores y propietarios de la Región Metropolitana sobre la normativa urbanística y los riesgos que afectan a cada predio, como orientación previa al Certificado de Informaciones Previas, que sigue siendo el documento oficial.

**Forma de entrega preferida:** archivo digital por correo electrónico o enlace de descarga.

---

## Notas internas (no incluir en la solicitud)
- Plazo legal: 20 días hábiles, prorrogables por 10 (art. 14, Ley 20.285). Si se deniega o no hay respuesta, procede el amparo ante el Consejo para la Transparencia (15 días hábiles).
- Por qué por Transparencia: el servicio de mapas existe (https://geoide.minvu.cl/server/rest/services/IPT/PRMS/MapServer), pero no encontramos términos que autoricen descargarlo en masa (CLAUDE.md exige revisarlos antes de automatizar). La respuesta formal sirve además como autorización de uso.
- Cuando lleguen las capas: cargarlas en `data/raw/geo/`, cruzarlas con la ubicación de cada manzana o microbarrio y agregar a la ficha las categorías "zonificación", "afectación de utilidad pública", "riesgos naturales" y "campamentos cercanos", siempre con la advertencia de que rige el CIP.
