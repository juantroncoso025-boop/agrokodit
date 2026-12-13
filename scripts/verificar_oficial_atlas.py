"""Pruebas reales en Atlas: cada bloque revierte todas sus escrituras."""
from contextlib import contextmanager
import argparse
import json
import logging
import os
from pathlib import Path
import sys
import traceback
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'


class RevertirPrueba(Exception):
    pass


def ejecutar(solo_modulos=False):
    import django
    django.setup()
    from django.apps import apps
    from django.conf import settings
    from django.contrib.auth.models import User
    from django.db import connection
    from django.db.models.signals import post_save
    from django.test import Client, override_settings
    from django.urls import reverse
    from django.utils import timezone
    from django_mongodb_backend import transaction
    from pagina.acceso import ficha_personal
    from pagina.cuentas_prueba import CUENTAS, PERFILES
    from pagina.models import Asistencia, HistorialAsistencia, Trabajador
    from pagina.qr_asistencia import codigo_trabajador
    from pagina.roles import ADMINISTRADOR, obtener_rol, puede

    assert connection.vendor == 'mongodb' and connection.database.name == 'agrokodit'
    assert connection.database.command('ping')['ok'] == 1
    modelos = [m for app in ('auth', 'contenttypes', 'pagina', 'admin', 'sessions')
               for m in apps.get_app_config(app).get_models()]

    @contextmanager
    def aislado():
        creados = []

        def rastrear(sender, instance, created, **kwargs):
            if created and sender in modelos:
                creados.append((sender, instance.pk))

        post_save.connect(rastrear, weak=False)
        try:
            try:
                with transaction.atomic():
                    yield
                    raise RevertirPrueba
            except RevertirPrueba:
                pass
        finally:
            post_save.disconnect(rastrear)
        # Revisar solo las escrituras de esta prueba. Una sesion o marcacion
        # legitima concurrente no debe confundirse con datos que no se revirtieron.
        for modelo, pk in creados:
            assert not modelo.objects.filter(pk=pk).exists(), 'No se revirtio un registro temporal de ' + modelo._meta.label

    def cliente():
        c = Client(enforce_csrf_checks=True)
        assert c.get(reverse('api_csrf')).status_code == 200
        return c

    def enviar(c, url, datos, method='post'):
        return getattr(c, method)(url, json.dumps(datos), content_type='application/json',
            HTTP_X_CSRFTOKEN=c.cookies[settings.CSRF_COOKIE_NAME].value)

    def ingresar(rut, clave):
        c = cliente()
        assert enviar(c, reverse('api_ingresar'), {'username': rut, 'password': clave}).status_code == 200
        return c

    logging.disable(logging.CRITICAL)
    with override_settings(ALLOWED_HOSTS=['testserver'], DEBUG=False):
        cuentas_a_verificar = () if solo_modulos else CUENTAS
        for _, _, rut, clave, rol in cuentas_a_verificar:
            with aislado():
                usuario = User.objects.get(username=rut)
                assert usuario.check_password(clave) and obtener_rol(usuario) == rol
                assert not usuario.is_superuser and usuario.is_staff == (rol == ADMINISTRADOR)
                if rol != ADMINISTRADOR:
                    assert not puede(usuario, 'auth.change_user')
                c = ingresar(rut, clave)
                panel = c.get(reverse('panel'), follow=True)
                assert panel.status_code == 200
                texto = panel.content.decode()
                perfil = PERFILES[rut]
                assert perfil[0] + ' ' + perfil[2] in texto
                assert 'presentacion-panel-con-qr' in texto
                if rol == ADMINISTRADOR:
                    assert 'titulo-asistencia-personal' not in texto and 'titulo-qr-personal' not in texto
                else:
                    assert 'titulo-qr-personal' in texto
                assert 'Entorno de pruebas' not in texto
                trabajador = ficha_personal(usuario)
                assert trabajador and trabajador.rut == rut
                imagen = c.get(reverse('imagen_qr_trabajador', args=[trabajador.pk]))
                assert imagen.status_code == 200 and b'<svg' in imagen.content
                escaner = c.get(reverse('escanear_qr'))
                assert escaner.status_code == (200 if puede(usuario, 'pagina.add_asistencia') else 403)
            print('Cuenta, panel, permisos y QR:', rut, 'OK', flush=True)

        with aislado():
            c = ingresar('10101010-4', 'juan1010')
            respuesta = enviar(c, reverse('api_coleccion', args=['trabajadores']), {
                'rut': '6-K', 'primer_nombre': 'Prueba', 'segundo_nombre': '',
                'primer_apellido': 'Temporal', 'segundo_apellido': '',
                'telefono': '000000000', 'email': 'temporal@example.com',
                'rol_laboral': 'cosechador', 'fecha_ingreso': timezone.localdate().isoformat(),
                'activo': True, 'supervisor': '',
            })
            assert respuesta.status_code == 201, 'Registrar trabajador: ' + str(respuesta.status_code)
            persona = Trabajador.objects.get(rut='6-K')
            assert len(str(persona.pk)) == 24 and persona.qr_uuid
            codigo = codigo_trabajador(persona)
            assert persona.rut not in codigo
            # El encargado existente realiza las marcaciones de verdad.
            rh = ingresar('44444444-4', 'juan4444')
            assert enviar(rh, reverse('identificar_qr'), {'codigo': 'falso'}).status_code == 400
            identificacion = enviar(rh, reverse('identificar_qr'), {'codigo': codigo})
            assert identificacion.status_code == 200
            datos = {'codigo': codigo, 'confirmacion': identificacion.json()['confirmacion'],
                     'accion': 'salida', 'solicitud': str(uuid.uuid4()), 'identidad_confirmada': True}
            assert enviar(rh, reverse('registrar_qr'), datos).status_code == 409
            datos.update(accion='entrada', solicitud=str(uuid.uuid4()))
            assert enviar(rh, reverse('registrar_qr'), {**datos, 'identidad_confirmada': False}).status_code == 400
            respuesta = enviar(rh, reverse('registrar_qr'), datos)
            assert respuesta.status_code == 200, 'Entrada: ' + str(respuesta.status_code)
            assert respuesta.json()['modo_prueba'] is False
            assert enviar(rh, reverse('registrar_qr'), datos).status_code == 200
            assert enviar(rh, reverse('registrar_qr'), {**datos, 'solicitud': str(uuid.uuid4())}).status_code == 409
            salida = {**datos, 'accion': 'salida', 'solicitud': str(uuid.uuid4())}
            assert enviar(rh, reverse('registrar_qr'), salida).status_code == 200
            assert enviar(rh, reverse('registrar_qr'), {**salida, 'solicitud': str(uuid.uuid4())}).status_code == 409
            registro = Asistencia.objects.get(trabajador=persona)
            remoto = connection.database['asistencias'].find_one({'_id': registro.pk}, session=connection.session)
            assert remoto and remoto['trabajador_id'] == persona.pk and remoto['salida']
            assert registro.registrada_por.username == '44444444-4'
            assert registro.fecha == timezone.localdate() and registro.revision == registro.revision_atlas
            assert HistorialAsistencia.objects.filter(asistencia=registro).count() == 2
            respuesta = enviar(c, reverse('api_detalle', args=['asistencias', registro.pk]),
                               {'observaciones': 'Correccion temporal'}, 'patch')
            assert respuesta.status_code == 200, 'Correccion: ' + str(respuesta.status_code)
            assert HistorialAsistencia.objects.filter(asistencia=registro).count() == 3
            for nombre, args in [('lista_modulo', ['asistencias']), ('historial_asistencia', [registro.pk])]:
                assert c.get(reverse(nombre, args=args)).status_code == 200
            planilla = enviar(c, reverse('api_coleccion', args=['planillas']), {
                'fecha': timezone.localdate().isoformat(), 'cuartel': 'Prueba temporal', 'observaciones': ''})
            assert planilla.status_code == 201, 'Planilla: ' + str(planilla.status_code)
            planilla_id = planilla.json()['registro']['id']
            cosecha = enviar(c, reverse('api_coleccion', args=['cosechas']), {
                'trabajador': str(persona.pk), 'planilla': planilla_id,
                'cajas': 1, 'bins': 0, 'kilos': '3.50', 'observaciones': ''})
            assert cosecha.status_code == 201, 'Cosecha: ' + str(cosecha.status_code)
            from pagina.models import Cosecha, Planilla
            for modelo in (Trabajador, Asistencia, Planilla, Cosecha):
                objeto = (modelo.objects.get(pk=persona.pk) if modelo == Trabajador else
                          modelo.objects.get(pk=planilla_id) if modelo == Planilla else
                          modelo.objects.get(trabajador=persona))
                assert connection.database[modelo._meta.db_table].find_one(
                    {'_id': objeto.pk}, session=connection.session)
                print('Escritura y lectura real:', modelo._meta.db_table, 'OK', flush=True)
            filtros = {'trabajador': str(persona.pk), 'desde': timezone.localdate().isoformat(),
                       'hasta': timezone.localdate().isoformat()}
            for tipo in ('asistencia', 'produccion'):
                reporte = c.get(reverse('reporte', args=[tipo]), filtros)
                assert reporte.status_code == 200 and persona.nombre_completo in reporte.content.decode()
                csv = c.get(reverse('reporte', args=[tipo]), {**filtros, 'formato': 'csv'})
                assert csv.status_code == 200 and persona.nombre_completo in csv.content.decode('utf-8-sig')
                print('Reporte desde Atlas, filtros y CSV:', tipo, 'OK', flush=True)
            assert c.get(reverse('descargar_offline')).status_code == 200
            revocar = c.post(reverse('cambiar_qr_trabajador', args=[persona.pk]), {'accion': 'revocar'},
                HTTP_X_CSRFTOKEN=c.cookies[settings.CSRF_COOKIE_NAME].value)
            assert revocar.status_code == 302
            assert enviar(rh, reverse('identificar_qr'), {'codigo': codigo}).status_code == 400
        print('Registro, QR, entradas/salidas, duplicados, auditoria, produccion y consultas: OK', flush=True)
    print('Todas las escrituras de prueba se revirtieron; datos originales conservados.', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--solo-modulos', action='store_true', help='Verificar operaciones y reportes sin repetir las diez cuentas.')
    opciones = parser.parse_args()
    try:
        ejecutar(solo_modulos=opciones.solo_modulos)
    except Exception as error:
        print('ERROR:', type(error).__name__)
        if isinstance(error, AssertionError):
            print(str(error))
        for frame in traceback.extract_tb(error.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name)
        raise SystemExit(1) from None
