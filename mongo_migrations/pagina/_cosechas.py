from django.db import migrations


class AgregarCampoSinSobrescribir(migrations.AddField):
    """MongoDB puede contener valores escritos antes de declarar la migración.

    El AddField del backend aplica el valor por defecto a todos los documentos.
    Completar solo campos ausentes conserva esos valores anteriores.
    """

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        modelo = to_state.apps.get_model(app_label, self.model_name)
        if not self.allow_migrate_model(schema_editor.connection.alias, modelo):
            return
        campo = modelo._meta.get_field(self.name)
        if campo.unique or campo.db_index or campo.is_relation:
            raise ValueError('Esta operación se limita a campos simples sin índices.')
        coleccion = schema_editor.connection.get_collection(modelo._meta.db_table)
        coleccion.update_many(
            {campo.column: {'$exists': False}},
            [{'$set': {campo.column: schema_editor.effective_default(campo)}}],
        )
