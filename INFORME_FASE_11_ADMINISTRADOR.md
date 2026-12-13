# Informe Fase 11 — Precios y tarifas

## Implementado

- Panel administrativo en `/administrador/precios-tarifas/`.
- Gestión de vigencias de precios por kilogramo.
- Programación futura, fechas inicial/final y rechazo de superposiciones.
- Catálogo independiente de tarifas por kilo, capacho y bin.
- Variedades, pendientes de precio e historial visible.
- Exportaciones privadas CSV, XLSX y PDF con límite y auditoría.
- Protección de producción histórica mediante los snapshots existentes en `Cosecha`.
- Corrección de seis pruebas antiguas de eliminación permanente, conservando autenticación, autorización, CSRF, GET/POST, reintentos y ausencia de efectos secundarios.

## Protección económica

Los cálculos monetarios usan `Decimal`. No se inventan equivalencias entre capachos, kilos y bins. No se calculan remuneraciones ni ganancias netas. Las tarifas nuevas no se aplican automáticamente a `guardar_produccion()` ni `guardar_offline()`.

## Pruebas

- Eliminación de trabajadores: 17/17 aprobadas.
- Nuevas pruebas Fase 11: 9/9 aprobadas.
- `manage.py check`: aprobado.
- `makemigrations --check --dry-run`: sin cambios pendientes después de la migración.
- Las cinco regresiones históricas de `tests_precios_frutas` relacionadas con QR/perfiles antiguos siguen documentadas y no se relajaron permisos.

## Archivos principales

- `pagina/administrador_precios_tarifas.py`
- `pagina/tests_administrador_fase11.py`
- `pagina/tests_eliminar_trabajador.py`
- `pagina/models.py`
- `pagina/migrations/0042_preciofrutavigencia_tarifaproduccion.py`
- `pagina/urls.py`
- `pagina/views.py`
- `pagina/templates/pagina/administrador_precios_tarifas.html`

## Resultado completo final

- Suite general: **633 pruebas, 582 aprobadas, 51 fallos, 0 errores**.
- Referencia Fase 10.1: 624/567/57/0.
- El aumento de nueve pruebas corresponde a `tests_administrador_fase11.py`.
- Las seis pruebas antiguas de eliminación ahora pasan con la política de conservación permanente.
- Los 51 fallos restantes son los identificadores históricos del inventario; no se atribuyó ninguno nuevo a Fase 11 sin evidencia.

Salida íntegra: [RESULTADOS_TEST_ADMINISTRADOR_FASE_11_SALIDA_COMPLETA.txt](./RESULTADOS_TEST_ADMINISTRADOR_FASE_11_SALIDA_COMPLETA.txt).

## Limitaciones

El catálogo de tarifas por capacho/bin no se conecta a la producción protegida. No se modifican operaciones offline ni se ejecutan migraciones de datos reales. Gerencia y la Fase 12 permanecen fuera de alcance.
