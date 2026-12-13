"""Prueba real de eliminación en Atlas; revierte todas sus escrituras."""
from datetime import time
import hashlib
import json
import logging
import os
from pathlib import Path
import sys
import uuid

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')


class RevertirPrueba(Exception):
    pass


def ejecutar():
    import django
    django.setup()
    from bson import json_util
    from django.conf import settings
    from django.contrib.auth.models import Group, User
    from django.contrib.sessions.models import Session
    from django.db import connection
    from django.test import Client, override_settings
    from django.urls import reverse
    from pagina.identificadores import publico
    from pagina.models import Asistencia, Cosecha, HistorialTrabajador, OperacionOffline, Planilla, Trabajador
    from pagina.roles import RECURSOS_HUMANOS
    from pagina.transacciones import transaction
    from scripts.verificar_cosechas_qr import rut_temporal

    assert connection.vendor == 'mongodb' and connection.settings_dict['NAME'] == 'agrokodit'
    assert connection.database.command('ping')['ok'] == 1
    modelos = (User, Session, Trabajador, Asistencia, Cosecha, Planilla, HistorialTrabajador, OperacionOffline)

    def resumen_original():
        return {modelo._meta.db_table: {
            str(doc['_id']): hashlib.sha256(json_util.dumps(doc, sort_keys=True).encode()).hexdigest()
            for doc in connection.get_collection(modelo._meta.db_table).find({})
        } for modelo in modelos}

    originales = resumen_original()
    resultados = {}

    def comprobar(nombre, valido):
        resultados[nombre] = bool(valido)
        assert valido, nombre
        print(nombre + ': OK', flush=True)

    logging.disable(logging.CRITICAL)
    with override_settings(ALLOWED_HOSTS=['testserver'], DEBUG=False):
        try:
            with transaction.atomic():
                marca = 'prueba_eliminar_' + uuid.uuid4().hex
                admin = User.objects.create_user(username=marca, password=None, is_superuser=True, is_staff=True)
                rh = User.objects.create_user(username=marca + '_rh', password=None)
                rh.groups.add(Group.objects.get(name=RECURSOS_HUMANOS))

                def nueva_ficha(etiqueta):
                    rut = rut_temporal()
                    while Trabajador.objects.filter(rut=rut).exists():
                        rut = rut_temporal()
                    ficha = Trabajador(rut=rut, primer_nombre='Prueba', primer_apellido=marca + etiqueta, rol_laboral='cosechador')
                    ficha.full_clean()
                    ficha.save()
                    return ficha

                limpia = nueva_ficha(' limpia')
                otra = nueva_ficha(' conservar')
                c = Client(enforce_csrf_checks=True)
                c.force_login(admin)
                editar = reverse('editar_modulo', args=['trabajadores', limpia.pk])
                url = reverse('eliminar_trabajador', args=[limpia.pk])
                pantalla = c.get(editar)
                html = pantalla.content.decode()
                comprobar('Botones Guardar, Cancelar y Eliminar en ese orden', pantalla.status_code == 200 and html.index('Guardar registro') < html.index('>Cancelar</a>') < html.index('id="abrir-eliminar-trabajador"'))
                csrf = c.cookies[settings.CSRF_COOKIE_NAME].value
                antes = Trabajador.objects.filter(pk=limpia.pk).values().get()
                revisar = c.post(url, {'confirmacion': 'revisar', 'primer_nombre': 'No guardar'}, HTTP_X_CSRFTOKEN=csrf)
                comprobar('Confirmación sin guardar cambios del formulario', revisar.status_code == 200 and '¿Estás seguro de que deseas eliminar este trabajador?' in revisar.content.decode() and Trabajador.objects.filter(pk=limpia.pk).values().get() == antes)
                comprobar('GET y POST sin CSRF no eliminan', c.get(url).status_code == 405 and c.post(url, {'confirmacion': 'eliminar'}).status_code == 403 and Trabajador.objects.filter(pk=limpia.pk).exists())
                otra_antes = Trabajador.objects.filter(pk=otra.pk).values().get()
                respuesta = c.post(url, {'confirmacion': 'eliminar'}, HTTP_X_CSRFTOKEN=csrf)
                comprobar('Eliminación real de una ficha sin historial en Atlas', respuesta.status_code == 302 and respuesta.url == reverse('lista_modulo', args=['trabajadores']) and not Trabajador.objects.filter(pk=limpia.pk).exists())
                comprobar('Otros trabajadores y cuentas permanecen intactos', Trabajador.objects.filter(pk=otra.pk).values().get() == otra_antes and User.objects.filter(pk=admin.pk).exists())

                protegido = nueva_ficha(' historial')
                historial = HistorialTrabajador.objects.create(trabajador=protegido, responsable=admin, descripcion='Historial sintético que debe conservarse')
                asistencia_persona = nueva_ficha(' asistencia')
                asistencia = Asistencia.objects.create(trabajador=asistencia_persona, entrada=time(8), registrada_por=admin)
                cosecha_persona = nueva_ficha(' cosecha')
                planilla = Planilla.objects.create(cuartel=marca, creada_por=admin)
                cosecha = Cosecha.objects.create(trabajador=cosecha_persona, planilla=planilla, kilos=120, registrada_por=admin, actualizada_por=admin)
                offline_persona = nueva_ficha(' comprobante')
                comprobante = OperacionOffline.objects.create(id=uuid.uuid4(), usuario=admin, modulo='trabajadores', huella='a' * 64,
                                                              resultado={'registro': {'id': publico(offline_persona.pk)}})
                for ficha, etiqueta in ((protegido, 'historial'), (asistencia_persona, 'asistencia'), (cosecha_persona, 'cosecha/planilla'), (offline_persona, 'comprobante')):
                    respuesta = c.post(reverse('eliminar_trabajador', args=[ficha.pk]), {'confirmacion': 'eliminar'}, HTTP_X_CSRFTOKEN=csrf)
                    comprobar('Borrado bloqueado por ' + etiqueta, respuesta.status_code == 302 and 'eliminacion=bloqueada#id_activo' in respuesta.url and Trabajador.objects.filter(pk=ficha.pk, activo=True).exists())
                comprobar('Historial, asistencia, cosecha y planilla conservados', HistorialTrabajador.objects.filter(pk=historial.pk).exists() and Asistencia.objects.filter(pk=asistencia.pk).exists() and Cosecha.objects.filter(pk=cosecha.pk).exists() and Planilla.objects.filter(pk=planilla.pk).exists() and OperacionOffline.objects.filter(pk=comprobante.pk).exists())
                restringido = Client(enforce_csrf_checks=True)
                restringido.force_login(rh)
                restringido.get(reverse('api_csrf'))
                respuesta = restringido.post(reverse('eliminar_trabajador', args=[otra.pk]), {'confirmacion': 'eliminar'}, HTTP_X_CSRFTOKEN=restringido.cookies[settings.CSRF_COOKIE_NAME].value)
                comprobar('Recursos Humanos no puede eliminar', respuesta.status_code == 403 and Trabajador.objects.filter(pk=otra.pk).exists())
                raise RevertirPrueba
        except RevertirPrueba:
            pass
    comprobar('Prueba revertida y documentos originales sin cambios', resumen_original() == originales)
    ruta = RAIZ / 'pruebas' / 'informe_eliminar_trabajador_atlas.json'
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text(json.dumps({'base': 'agrokodit', 'correcto': all(resultados.values()), 'resultados': resultados}, indent=2, ensure_ascii=False), encoding='utf-8')
    print('Informe:', ruta, flush=True)


if __name__ == '__main__':
    try:
        ejecutar()
    except Exception as error:
        print('ERROR:', type(error).__name__, str(error) if isinstance(error, AssertionError) else 'No se muestran datos privados de conexión.', flush=True)
        raise SystemExit(1) from None
