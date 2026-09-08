# Registro de cambios

Todos los cambios relevantes de este proyecto se documentarán en este archivo.

El formato se basa en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).

## [Sin publicar]

### Añadido

- Configuración de zona horaria del sistema administrable por el Admin vía `/api/settings/`, con valor por defecto `America/Argentina/Buenos_Aires`, aplicándose uniformemente a todas las fechas y horas visibles para los usuarios y exportaciones.

### Corregido

- Se aplicó el alcance por rol al listado, seguimiento y marcado como leído de los trámites para impedir que usuarios autenticados consulten o modifiquen registros ajenos.
- Las consultas de seguimiento y marcado como leído ahora devuelven `404` para trámites inexistentes o fuera del alcance autorizado, sin revelar su existencia.
- Se eliminaron los renderizados mediante `innerHTML` para impedir XSS persistente a través de títulos, comentarios, usuarios y grupos almacenados.
- Se eliminó el campo de estado (`status`) del esquema de creación de trámites (`ProcedureCreate`) y se fijó explícitamente en `Pendiente` (`ProcedureStatus.PENDING`) en el servidor para evitar que el cliente defina estados iniciales arbitrarios sin la correspondiente auditoría y marcas temporales.
- Se implementó validación en esquemas, endpoints y frontend para exigir un sector asignado existente en roles operativos (`Gestor` y `Encargado de Sector`), evitando errores 500 al persistir trámites o crear usuarios sin grupo.
- Se configuraron los timestamps en UTC con zona horaria explícita (`DateTime(timezone=True)` y sufijo ISO `Z`) en modelos, esquemas Pydantic y frontend para evitar que los navegadores interpreten erróneamente fechas UTC como locales.
