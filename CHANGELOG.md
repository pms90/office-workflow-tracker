# Registro de cambios

Todos los cambios relevantes de este proyecto se documentarán en este archivo.

El formato se basa en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).

## [Sin publicar]

### Añadido

- Paginación por cursor en TRÁMITES, con navegación anterior/siguiente, tamaño de página configurable y selección múltiple limitada a la página visible.
- Exportación CSV de todos los resultados filtrados mediante trabajos persistidos y un worker independiente, con seguimiento opcional, generación por lotes sobre una instantánea consistente, progreso, reintentos y vencimiento automático.
- Descargas de exportaciones autenticadas y restringidas al propietario, con nueva comprobación del alcance autorizado antes de entregar el archivo y protección contra fórmulas en celdas CSV.
- Migración idempotente con índices para listado, búsqueda e historial; servicios de migración y exportación con almacenamiento compartido en Docker Compose.
- Pruebas de paginación, filtros, permisos, exportación y recuperación de trabajos, además de verificaciones de navegador y una prueba opcional con un millón de trámites.
- Configuración de zona horaria del sistema administrable por el Admin vía `/api/settings/`, con valor por defecto `America/Argentina/Buenos_Aires`, aplicándose uniformemente a todas las fechas y horas visibles para los usuarios y exportaciones.
- Botón de búsqueda explícita en la barra de filtros de trámites.

### Cambiado

- El listado de trámites devuelve `{items, next_cursor}` en lugar de un array con paginación por desplazamiento, con 50 registros por defecto y un máximo de 100. API e interfaz deben actualizarse conjuntamente y ejecutar la migración antes del despliegue.
- Los filtros y búsquedas en trámites ahora requieren pulsar el botón «Buscar» (o presionar Enter en los campos de texto) para ejecutarse, desacoplando los filtros aplicados del borrador editado y evitando consultas automáticas al modificar campos o estados.
- El cálculo de no leídos se agrega en SQL y la descripción se obtiene mediante un endpoint de detalle para reducir el volumen del listado.

### Corregido

- Las búsquedas y exportaciones ya no quedan restringidas silenciosamente a los primeros 100 trámites cargados en el navegador.
- Se aplicó el alcance por rol al listado, seguimiento y marcado como leído de los trámites para impedir que usuarios autenticados consulten o modifiquen registros ajenos.
- Las consultas de seguimiento y marcado como leído ahora devuelven `404` para trámites inexistentes o fuera del alcance autorizado, sin revelar su existencia.
- Se eliminaron los renderizados mediante `innerHTML` para impedir XSS persistente a través de títulos, comentarios, usuarios y grupos almacenados.
- Se eliminó el campo de estado (`status`) del esquema de creación de trámites (`ProcedureCreate`) y se fijó explícitamente en `Pendiente` (`ProcedureStatus.PENDING`) en el servidor para evitar que el cliente defina estados iniciales arbitrarios sin la correspondiente auditoría y marcas temporales.
- Se implementó validación en esquemas, endpoints y frontend para exigir un sector asignado existente en roles operativos (`Gestor` y `Encargado de Sector`), evitando errores 500 al persistir trámites o crear usuarios sin grupo.
- Se configuraron los timestamps en UTC con zona horaria explícita (`DateTime(timezone=True)` y sufijo ISO `Z`) en modelos, esquemas Pydantic y frontend para evitar que los navegadores interpreten erróneamente fechas UTC como locales.
- Se corrigió la edición de usuarios por parte del admin en la sección Gestión.
