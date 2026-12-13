from django.conf import settings
from django.db import connection, transaction as sql_transaction

if getattr(settings, 'MONGODB_ACTIVO', False):
    from django_mongodb_backend import transaction
else:
    transaction = sql_transaction


def obtener_bloqueado(queryset, **filtros):
    if connection.vendor != 'mongodb':
        return queryset.select_for_update().get(**filtros)
    objeto = queryset.get(**filtros)
    # MongoDB usa concurrencia optimista. Tocar el documento dentro de la
    # transacción evita, por ejemplo, cosechar mientras se cierra una planilla.
    if connection.in_atomic_block_mongo:
        campo = objeto._meta.pk
        clave = campo.get_db_prep_value(objeto.pk, connection)
        connection.get_collection(objeto._meta.db_table).update_one(
            {campo.column: clave}, {'$inc': {'_agrokodit_revision': 1}}, session=connection.session,
        )
    return objeto
