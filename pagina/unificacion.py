"""Unificar fixtures sin sobrescribir cuentas ni relaciones de la base habitual."""
from copy import deepcopy

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import models


def combinar_fixtures(oficiales, pruebas):
    resultado = deepcopy(oficiales)
    mapas = {}
    maximos = {}
    naturales = {}
    for registro in oficiales:
        modelo = apps.get_model(registro['model'])
        if isinstance(modelo._meta.pk, models.AutoField):
            maximos[registro['model']] = max(maximos.get(registro['model'], 0), int(registro['pk']))
        mapas[(registro['model'], 'oficial', str(registro['pk']))] = registro['pk']
        clave = clave_natural(registro)
        if clave is not None:
            naturales[(registro['model'], clave)] = registro

    # Las claves naturales de permisos dependen primero de los tipos de contenido.
    orden = {'contenttypes.contenttype': 0, 'auth.permission': 1, 'auth.group': 2}
    pendientes = sorted(deepcopy(pruebas), key=lambda r: orden.get(r['model'], 3))
    nuevos = []
    for registro in pendientes:
        etiqueta = registro['model']
        modelo = apps.get_model(etiqueta)
        # Resolver las claves para comparar tipos, permisos y grupos compartidos.
        comparable = deepcopy(registro)
        if etiqueta == 'auth.permission':
            comparable['fields']['content_type'] = mapas[('contenttypes.contenttype', 'pruebas', str(registro['fields']['content_type']))]
        clave = clave_natural(comparable)
        existente = naturales.get((etiqueta, clave)) if clave is not None else None
        if existente is not None:
            if etiqueta not in ('contenttypes.contenttype', 'auth.permission', 'auth.group'):
                raise ValidationError(f'Hay un registro repetido de {etiqueta}; se conserva el origen y se cancela la unión.')
            mapas[(etiqueta, 'pruebas', str(registro['pk']))] = existente['pk']
            if etiqueta == 'auth.group':
                permisos = {mapas[('auth.permission', 'pruebas', str(pk))] for pk in registro['fields']['permissions']}
                if permisos != set(existente['fields']['permissions']):
                    raise ValidationError('Un grupo compartido tiene permisos diferentes. No se sobrescribieron.')
            continue
        anterior = registro['pk']
        if isinstance(modelo._meta.pk, models.AutoField):
            maximos[etiqueta] = maximos.get(etiqueta, 0) + 1
            registro['pk'] = maximos[etiqueta]
        elif any(r['model'] == etiqueta and str(r['pk']) == str(anterior) for r in resultado):
            raise ValidationError('Hay identificadores de operaciones repetidos; se cancela la unión.')
        mapas[(etiqueta, 'pruebas', str(anterior))] = registro['pk']
        nuevos.append(registro)
        if clave is not None:
            naturales[(etiqueta, clave)] = registro

    tipos_prueba = {str(r['pk']): (r['fields']['app_label'], r['fields']['model'])
                    for r in pruebas if r['model'] == 'contenttypes.contenttype'}
    for registro in nuevos:
        modelo = apps.get_model(registro['model'])
        for nombre, valor in list(registro['fields'].items()):
            campo = modelo._meta.get_field(nombre)
            if not campo.is_relation:
                continue
            destino = campo.remote_field.model._meta.label_lower
            if campo.many_to_many:
                registro['fields'][nombre] = [mapas[(destino, 'pruebas', str(pk))] for pk in valor]
            elif valor is not None:
                registro['fields'][nombre] = mapas[(destino, 'pruebas', str(valor))]
        if registro['model'] == 'admin.logentry':
            # Buscar el tipo original antes de remapear su clave.
            tipo = next((valor for clave, valor in tipos_prueba.items()
                         if mapas[('contenttypes.contenttype', 'pruebas', clave)] == registro['fields']['content_type']), None)
            identificador = registro['fields'].get('object_id')
            if tipo and identificador and str(identificador).isdigit():
                destino = '.'.join(tipo)
                registro['fields']['object_id'] = str(mapas.get((destino, 'pruebas', str(identificador)), identificador))
        if registro['model'] == 'pagina.operacionoffline':
            recibo = registro['fields'].get('resultado', {}).get('registro')
            destinos = {'trabajadores': 'pagina.trabajador', 'asistencias': 'pagina.asistencia',
                        'cosechas': 'pagina.cosecha', 'planillas': 'pagina.planilla'}
            if recibo:
                destino = destinos[registro['fields']['modulo']]
                recibo['id'] = mapas[(destino, 'pruebas', str(recibo['id']))]
                for campo, destino in (('trabajador', 'pagina.trabajador'), ('planilla', 'pagina.planilla'), ('supervisor', 'auth.user')):
                    valor = recibo.get('datos', {}).get(campo)
                    if valor not in (None, ''):
                        recibo['datos'][campo] = mapas[(destino, 'pruebas', str(valor))]
    resultado.extend(nuevos)
    return resultado


def clave_natural(registro):
    campos = registro['fields']
    if registro['model'] == 'contenttypes.contenttype':
        return campos['app_label'], campos['model']
    if registro['model'] == 'auth.permission':
        return campos['content_type'], campos['codename']
    if registro['model'] == 'auth.group':
        return campos['name']
    if registro['model'] == 'auth.user':
        return campos['username']
    if registro['model'] == 'pagina.trabajador':
        return campos['rut']
    return None
