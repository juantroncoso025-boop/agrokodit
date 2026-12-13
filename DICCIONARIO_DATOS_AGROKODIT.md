# Diccionario de datos AgroKODIT

| Entidad | Datos principales | Regla de conservación |
|---|---|---|
| Trabajador | RUT, nombres, cargo, estado, huerto, cuadrilla | No eliminar; RUT único |
| Huerto | Código, nombre, estado | PROTECT en relaciones operativas |
| Cuadrilla | Código, responsable, huerto, estado | Alcance formal del Jefe |
| Collera | Código, integrantes, cuadrilla, estado, motivo | Dos integrantes activos; historial |
| HistorialCollera | Acción, actor, motivo, valores anteriores/nuevos | Solo lectura, PROTECT |
| LaborAgricola | Tipo, fecha, unidad operativa, estado, avance | No produce efectos automáticos |
| AsignacionLaborAgricola | Labor, trabajador, actor, estado | Un trabajador por labor sin duplicados |
| TareaLaboral | Tarea operativa existente | Integración opcional, no duplicación |
| Asistencia | Estado, entrada/salida, origen | Reglas automáticas existentes |
| Cosecha | Kilos, bins, trabajador, planilla, precio histórico | Decimal y trazabilidad |
| EntregaCapacho | Cantidad de capachos | Separada de kilos y bins |
