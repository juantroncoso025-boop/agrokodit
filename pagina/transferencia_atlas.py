"""Transferencia comprobable de fixtures de SQLite al backend oficial de MongoDB."""
from copy import deepcopy
import hashlib
import json

from bson import ObjectId
from django.apps import apps
from django.core import serializers
from django.db import models


def clave_atlas(valor):
    if isinstance(valor, bool):
        raise ValueError('Identificador de origen no válido.')
    numero = int(valor)
    if not 0 < numero < 2 ** 63:
        raise ValueError('Identificador de origen fuera de rango.')
    return f'{numero:024x}'


def convertir_fixture(registros):
    """Mantener los identificadores públicos y todas las claves relacionadas."""
    resultado = deepcopy(registros)
    tipos = {str(r['pk']): (r['fields']['app_label'], r['fields']['model'])
             for r in registros if r['model'] == 'contenttypes.contenttype'}
    for registro in resultado:
        modelo = apps.get_model(registro['model'])
        if isinstance(modelo._meta.pk, models.AutoField):
            registro['pk'] = clave_atlas(registro['pk'])
        for nombre, valor in registro['fields'].items():
            campo = modelo._meta.get_field(nombre)
            if campo.is_relation and isinstance(campo.remote_field.model._meta.pk, models.AutoField):
                if campo.many_to_many:
                    registro['fields'][nombre] = [clave_atlas(pk) for pk in valor]
                elif valor is not None:
                    registro['fields'][nombre] = clave_atlas(valor)
        if registro['model'] == 'admin.logentry':
            campos = registro['fields']
            original = next(r for r in registros if r['model'] == 'admin.logentry' and clave_atlas(r['pk']) == registro['pk'])
            tipo = tipos.get(str(original['fields']['content_type']))
            if tipo and campos['object_id'] and campos['object_id'].isdigit():
                try:
                    destino = apps.get_model(*tipo)
                except LookupError:
                    continue
                if isinstance(destino._meta.pk, models.AutoField):
                    campos['object_id'] = clave_atlas(campos['object_id'])
    return resultado


def documentos_fixture(registros, conexion):
    """Usar las conversiones del backend para fechas, decimales, UUID y JSON."""
    documentos = {}
    for deserializado in serializers.deserialize('python', registros):
        objeto = deserializado.object
        modelo = type(objeto)
        documento = {campo.column: campo.get_db_prep_save(getattr(objeto, campo.attname), conexion)
                     for campo in modelo._meta.local_concrete_fields}
        documentos.setdefault(modelo._meta.db_table, []).append(documento)
        for nombre, claves in (deserializado.m2m_data or {}).items():
            campo = modelo._meta.get_field(nombre)
            intermedia = campo.remote_field.through
            origen = intermedia._meta.get_field(campo.m2m_field_name())
            destino = intermedia._meta.get_field(campo.m2m_reverse_field_name())
            for clave in claves:
                relacion = {
                    intermedia._meta.pk.column: ObjectId(),
                    origen.column: origen.get_db_prep_save(objeto.pk, conexion),
                    destino.column: destino.get_db_prep_save(clave, conexion),
                }
                documentos.setdefault(intermedia._meta.db_table, []).append(relacion)
    return documentos


def huella_fixture(registros):
    datos = deepcopy(registros)
    for registro in datos:
        modelo = apps.get_model(registro['model'])
        for campo in modelo._meta.many_to_many:
            if campo.name in registro['fields']:
                registro['fields'][campo.name].sort(key=str)
    datos.sort(key=lambda r: (r['model'], str(r['pk'])))
    return hashlib.sha256(json.dumps(datos, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def verificar_fixture(registros):
    actuales = []
    for etiqueta in ('contenttypes', 'auth', 'pagina', 'admin'):
        for modelo in apps.get_app_config(etiqueta).get_models():
            actuales.extend(json.loads(serializers.serialize('json', modelo._default_manager.all().order_by('pk'))))
    if huella_fixture(actuales) != huella_fixture(registros):
        raise ValueError('Los datos de Atlas no coinciden con el respaldo; no activar Atlas.')
