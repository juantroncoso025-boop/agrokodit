# Corrección de la recepción de Bodega — 10 de diciembre de 2026

**Resultado:** el registro admite pesos decimales sin perder precisión y sin omitir la auditoría. Las cinco pruebas específicas de Bodega y las 213 de Recursos Humanos e integraciones aprobaron. La suite general sigue sin aprobar: 52 fallos, ningún error.

## Causa y solución

La Fase 9 documentó un `TypeError` al enviar el peso de tipo `Decimal` en el diccionario JSON de auditoría. No fallaba la columna decimal de la recepción. En el código actual, el punto de llamada es [guardar_recepcion, línea 45](./pagina/bodega.py#L45); la escritura que provoca la serialización es [registrar_accion, línea 29](./pagina/auditoria.py#L29), con el contenido de `valores_nuevos` en la línea 40. Los dos informes de Fase 9 no incluyen la traza original que permita certificar la numeración histórica.

La [línea 44](./pagina/bodega.py#L44) ya contenía la corrección al iniciar esta revisión: copia los valores para la auditoría y usa `format(valores['kilos'], 'f')` solo en esa copia. Así, por ejemplo, el JSON conserva la cadena exacta `"12345678.90"`, sin pasar por coma flotante. El modelo sigue recibiendo el decimal original y las cajas siguen siendo enteras. No se reescribieron registros. La recepción y la auditoría obligatoria permanecen en la misma transacción.

## Archivos modificados en esta intervención

- [pagina/tests_funcionales_roles.py](./pagina/tests_funcionales_roles.py#L108): se añadió una prueba que reenvía la misma solicitud cambiando solo una centésima. Comprueba el rechazo y compara todas las columnas de recepción y auditoría antes y después.
- Este informe. No se modificó código funcional, modelos, migraciones, permisos ni otros módulos.

## Verificación

Se usó el ejecutor de pruebas de Django con `config.settings_sqlite`, SQLite en memoria, Atlas deshabilitado y sincronización de asistencias a Atlas desactivada. No se usaron datos reales.

| Ejecución | Pruebas | Aprobadas | Fallos | Errores |
|---|---:|---:|---:|---:|
| Bodega: FuncionesRolesTests, filtro bodega | 5 | 5 | 0 | 0 |
| Los mismos 14 módulos del [lote de Fase 9](./RESULTADOS_TEST_FASE_9.txt) | 213 | 213 | 0 | 0 |
| Suite general, descubrimiento sin filtros | 429 | 377 | 52 | 0 |

Desde el formulario se verificó que dos envíos idénticos dejan una sola recepción y una sola auditoría, con el peso exacto y las cajas originales. La prueba de reversión fuerza un fallo de escritura de auditoría después de comprobar que la recepción ya existe dentro de la transacción. Tras el fallo, los registros y el número de auditorías coinciden con su estado anterior y el inventario sigue en 10,20 kg y 2 cajas. Al reintentar dos veces, el total queda en 11,43 kg y 3 cajas, con una sola auditoría nueva.

La [referencia histórica](./INFORME_FINAL_RECURSOS_HUMANOS.md) era de 423 pruebas, 52 fallos y un error. En la suite actual se descubrieron 429 pruebas: desapareció el error y el recuento de fallos permanece en 52. El informe histórico no enumera cada prueba fallida, por lo que no se afirma una correspondencia individual. No se intentó corregir esos fallos.
