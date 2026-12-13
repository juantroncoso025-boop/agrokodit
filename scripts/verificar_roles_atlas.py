"""Prueba con commits y procesos Django nuevos; limpia solo sus datos marcados.

No utiliza las contraseñas locales en Atlas. Los usuarios sintéticos tienen
contraseñas inutilizables y nunca se muestran sesiones ni credenciales.
"""
import argparse
import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import uuid

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')


def cargar(ruta):
    return json.loads(ruta.read_text(encoding='utf-8'))


def guardar(ruta, datos):
    ruta.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding='utf-8')


def principal():
    ruta = RAIZ / 'pruebas' / ('atlas_roles_' + uuid.uuid4().hex + '.json')
    ruta.parent.mkdir(exist_ok=True)
    guardar(ruta, {'ejecucion': uuid.uuid4().hex, 'creados': [], 'usuarios': {}, 'resultados': {}, 'correcto': False})
    correcto = True
    try:
        for fase in ('preparar', 'operar', 'leer'):
            print('Fase Atlas:', fase, flush=True)
            resultado = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--fase', fase, '--manifiesto', str(ruta)], cwd=RAIZ)
            estado = cargar(ruta)
            estado.setdefault('fases', {})[fase] = 'OK' if resultado.returncode == 0 else 'FALLÓ'
            guardar(ruta, estado)
            if resultado.returncode:
                correcto = False
                break
    finally:
        print('Fase Atlas: limpiar solo datos de esta ejecución', flush=True)
        resultado = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--fase', 'limpiar', '--manifiesto', str(ruta)], cwd=RAIZ)
        correcto = correcto and resultado.returncode == 0
        datos = cargar(ruta)
        datos['correcto'] = correcto
        guardar(ruta, datos)
        guardar(RAIZ / 'pruebas' / 'informe_atlas_roles.json', datos)
        print('Informe Atlas:', ruta, flush=True)
    return 0 if correcto else 1


def ejecutar_fase(fase, ruta):
    import django
    django.setup()
    from bson import json_util
    from django.apps import apps
    from django.conf import settings
    from django.contrib.auth.models import Group, User
    from django.db import connection
    from django.db.models.signals import post_save
    from django.test import Client, override_settings
    from django.urls import reverse
    from django.utils import timezone
    from decimal import Decimal
    from pagina.models import Asistencia, Cosecha, HistorialAsistencia, HistorialCosecha, HistorialTrabajador, MarcacionQR, OperacionOffline, Planilla, RecepcionBodega, Trabajador, VariedadManzana
    from pagina.roles import ADMINISTRADOR, COSECHERO, RECURSOS_HUMANOS, SUPERVISOR
    from pagina.rut import normalizar_rut
    from pagina.transacciones import transaction
    from scripts.verificar_cosechas_qr import leer_svg, rut_temporal
    from django.contrib.sessions.models import Session

    assert connection.vendor == 'mongodb' and connection.settings_dict['NAME'] == 'agrokodit', 'La prueba requiere la conexión existente a agrokodit en Atlas.'
    assert connection.database.command('ping')['ok'] == 1
    logging.disable(logging.CRITICAL)
    datos = cargar(ruta)
    marca = 'PRUEBA_ROLES_ATLAS_' + datos['ejecucion']
    modelos = (User, Trabajador, Asistencia, Cosecha, Planilla, HistorialAsistencia, HistorialCosecha,
               HistorialTrabajador, MarcacionQR, OperacionOffline, RecepcionBodega, Session)

    def huella(documento):
        return hashlib.sha256(json_util.dumps(documento, sort_keys=True).encode()).hexdigest()

    def rastrear(sender, instance, created, **kwargs):
        if created and sender in modelos:
            datos['creados'].append({'modelo': sender._meta.label_lower, 'pk': str(instance.pk)})
            guardar(ruta, datos)

    def comprobar(nombre, condicion):
        datos['resultados'][nombre] = bool(condicion)
        guardar(ruta, datos)
        assert condicion, nombre
        print(nombre + ': OK', flush=True)

    def persona(clave):
        return User.objects.get(pk=User._meta.pk.to_python(datos['usuarios'][clave]['pk']))

    def trabajador_prueba():
        return Trabajador.objects.get(pk=Trabajador._meta.pk.to_python(datos['trabajador']))

    def nuevo_rut():
        valor = normalizar_rut(rut_temporal())
        while User.objects.filter(username=valor).exists() or Trabajador.objects.filter(rut=valor).exists():
            valor = normalizar_rut(rut_temporal())
        return valor

    def cliente(clave):
        c = Client(enforce_csrf_checks=True)
        c.force_login(persona(clave))
        assert c.get(reverse('api_csrf')).status_code == 200
        return c

    def enviar(c, nombre, contenido, args=()):
        return c.post(reverse(nombre, args=args), json.dumps(contenido), content_type='application/json',
                      HTTP_X_CSRFTOKEN=c.cookies[settings.CSRF_COOKIE_NAME].value)

    post_save.connect(rastrear, weak=False)
    with override_settings(ALLOWED_HOSTS=['testserver'], DEBUG=False):
        if fase == 'preparar':
            datos['base'] = connection.settings_dict['NAME']
            datos['colecciones'] = {modelo._meta.label_lower: modelo._meta.db_table for modelo in modelos}
            datos['originales'] = {modelo._meta.db_table: {
                str(doc['_id']): huella(doc) for doc in connection.get_collection(modelo._meta.db_table).find({})
            } for modelo in modelos}
            guardar(ruta, datos)
            with transaction.atomic():
                for clave, cargo, rol in (
                    ('cosechador', 'cosechador', COSECHERO), ('produccion', 'encargado_produccion', SUPERVISOR),
                    ('asistencia', 'encargado_asistencia', RECURSOS_HUMANOS), ('bodega', 'encargado_bodega', COSECHERO),
                    ('admin', 'administrador', ADMINISTRADOR),
                ):
                    rut = nuevo_rut()
                    usuario = User.objects.create_user(username=rut, password=None, first_name='Prueba Atlas', last_name=marca + ' ' + clave,
                                                        is_staff=rol == ADMINISTRADOR)
                    usuario.groups.add(Group.objects.get(name=rol))
                    ficha = Trabajador(rut=rut, primer_nombre='Prueba', primer_apellido=marca + ' ' + clave,
                                        rol_laboral=cargo, usuario=usuario if rol == COSECHERO else None)
                    ficha.full_clean()
                    ficha.save()
                    datos['usuarios'][clave] = {'pk': str(usuario.pk), 'rut': rut, 'ficha': str(ficha.pk)}
                    guardar(ruta, datos)
                datos['trabajador'] = datos['usuarios']['cosechador']['ficha']
                guardar(ruta, datos)
            comprobar('Usuarios sintéticos sin contraseña utilizable y fichas válidas', all(not persona(clave).has_usable_password() for clave in datos['usuarios']))

        elif fase == 'operar':
            trabajador = trabajador_prueba()
            c = cliente('cosechador')
            imagen = c.get(reverse('imagen_qr_trabajador', args=[trabajador.pk]))
            assert imagen.status_code == 200
            codigo = leer_svg(imagen.content)
            comprobar('Generación y lectura real del QR personal sin RUT', trabajador.rut not in codigo)
            produccion = cliente('produccion')
            assert produccion.get(reverse('escanear_cosecha_qr')).status_code == 200
            identificacion = enviar(produccion, 'identificar_cosecha_qr', {'codigo': codigo})
            assert identificacion.status_code == 200
            solicitud = {'codigo': codigo, 'confirmacion': identificacion.json()['confirmacion'],
                         'identidad_confirmada': True, 'solicitud': str(uuid.uuid4()),
                         'cosecha': {'fecha': timezone.localdate().isoformat(), 'predio': marca,
                                     'huerto': 'Manzanos de prueba', 'cuartel': marca, 'variedad': str(VariedadManzana.objects.get(clave='manzana gala').pk),
                                     'kilos': '120', 'observaciones': marca}}
            respuesta = enviar(produccion, 'registrar_cosecha_qr', solicitud)
            assert respuesta.status_code == 200, 'Registro QR rechazado: ' + str(respuesta.status_code)
            cosecha = Cosecha.objects.get(trabajador=trabajador)
            datos['cosecha'] = str(cosecha.pk)
            datos['planilla'] = str(cosecha.planilla_id)
            guardar(ruta, datos)
            comprobar('Cosecha de 120 kg de manzanas confirmada en Atlas', cosecha.kilos == Decimal('120') and cosecha.historial.count() == 1)
            comprobar('Reenvío de cosecha sin duplicados', enviar(produccion, 'registrar_cosecha_qr', solicitud).json() == respuesta.json() and Cosecha.objects.filter(trabajador=trabajador).count() == 1)
            rh = cliente('asistencia')
            identificacion = enviar(rh, 'identificar_qr', {'codigo': codigo})
            assert identificacion.status_code == 200
            solicitud_asistencia = {'codigo': codigo, 'confirmacion': identificacion.json()['confirmacion'],
                                    'identidad_confirmada': True, 'solicitud': str(uuid.uuid4()), 'accion': 'entrada'}
            assert enviar(rh, 'registrar_qr', solicitud_asistencia).status_code == 200
            assert enviar(rh, 'registrar_qr', solicitud_asistencia).status_code == 200
            assert enviar(rh, 'registrar_qr', {**solicitud_asistencia, 'solicitud': str(uuid.uuid4())}).status_code == 409
            assert enviar(rh, 'registrar_qr', {**solicitud_asistencia, 'solicitud': str(uuid.uuid4()), 'accion': 'salida'}).status_code == 200
            asistencia = Asistencia.objects.get(trabajador=trabajador)
            datos['asistencia'] = str(asistencia.pk)
            guardar(ruta, datos)
            comprobar('Entrada y salida QR en Atlas, con historial y sin duplicados', asistencia.entrada is not None and asistencia.salida is not None and asistencia.historial.count() == 2)
            for nombre, usuario in (('identificar_cosecha_qr', produccion), ('identificar_qr', rh)):
                assert enviar(usuario, nombre, {'codigo': 'QR falso'}).status_code == 400
                Trabajador.objects.filter(pk=trabajador.pk).update(activo=False)
                assert enviar(usuario, nombre, {'codigo': codigo}).status_code == 400
                Trabajador.objects.filter(pk=trabajador.pk).update(activo=True, qr_activo=False)
                assert enviar(usuario, nombre, {'codigo': codigo}).status_code == 400
                Trabajador.objects.filter(pk=trabajador.pk).update(qr_activo=True)
            comprobar('QR falsos, revocados y trabajadores inactivos rechazados', True)
            assert c.get(reverse('escanear_cosecha_qr')).status_code == 403
            assert c.get(reverse('escanear_qr')).status_code == 403
            assert c.get(reverse('editar_modulo', args=['cosechas', cosecha.pk])).status_code == 403
            comprobar('Cosechador sin permisos para registrar ni corregir kilos', True)
            bodega = cliente('bodega')
            solicitud_bodega = {'solicitud': str(uuid.uuid4()), 'producto': 'Manzanas', 'ubicacion': marca,
                                'kilos': '120', 'cajas': '6', 'observaciones': marca}
            for _ in range(2):
                assert bodega.post(reverse('bodega'), solicitud_bodega, HTTP_X_CSRFTOKEN=bodega.cookies[settings.CSRF_COOKIE_NAME].value).status_code == 302
            datos['bodega'] = solicitud_bodega['solicitud']
            guardar(ruta, datos)
            comprobar('Recepción de bodega persistida sin duplicados', RecepcionBodega.objects.filter(pk=uuid.UUID(datos['bodega'])).count() == 1)
            for conexion in (c, produccion, rh, bodega):
                assert conexion.post(reverse('logout'), HTTP_X_CSRFTOKEN=conexion.cookies[settings.CSRF_COOKIE_NAME].value).status_code == 302

        elif fase == 'leer':
            trabajador = trabajador_prueba()
            cosecha = Cosecha.objects.get(pk=Cosecha._meta.pk.to_python(datos['cosecha']))
            asistencia = Asistencia.objects.get(pk=Asistencia._meta.pk.to_python(datos['asistencia']))
            comprobar('Persistencia después de finalizar y reiniciar el proceso Django', cosecha.kilos == Decimal('120') and asistencia.salida is not None and RecepcionBodega.objects.filter(pk=uuid.UUID(datos['bodega'])).exists())
            c = cliente('cosechador')
            historial = c.get(reverse('historial_cosechas'), {'cuartel': marca})
            comprobar('El cosechador consulta los 120 kg después del reinicio', historial.status_code == 200 and b'120' in historial.content and marca.encode() in historial.content)
            assert c.get(reverse('historial_asistencia', args=[asistencia.pk])).status_code == 200
            c.post(reverse('logout'), HTTP_X_CSRFTOKEN=c.cookies[settings.CSRF_COOKIE_NAME].value)
            datos['coleccion_asistencia_real'] = Asistencia._meta.db_table
            guardar(ruta, datos)

        elif fase == 'limpiar':
            creados = {modelo: [] for modelo in modelos}
            for registro in datos['creados']:
                modelo = apps.get_model(registro['modelo'])
                assert modelo in creados, 'Modelo de limpieza no autorizado.'
                creados[modelo].append(modelo._meta.pk.to_python(registro['pk']))
            for modelo, ids in creados.items():
                assert not {str(pk) for pk in ids}.intersection(datos.get('originales', {}).get(modelo._meta.db_table, {})), 'Un ID pertenece a los registros originales; se conserva.'
            usuarios = list(User.objects.filter(pk__in=creados[User]))
            for usuario in usuarios:
                assert not usuario.has_usable_password() and marca in usuario.last_name, 'Cuenta sin marca de prueba; se conserva.'
            for ficha in Trabajador.objects.filter(pk__in=creados[Trabajador]):
                assert marca in ficha.primer_apellido and ficha.rut in [u.username for u in usuarios], 'Ficha sin marca; se conserva.'
            for registro in Cosecha.objects.filter(pk__in=creados[Cosecha]):
                assert registro.predio == marca and registro.trabajador_id in creados[Trabajador] and registro.registrada_por_id in creados[User]
            for registro in Asistencia.objects.filter(pk__in=creados[Asistencia]):
                assert registro.trabajador_id in creados[Trabajador] and registro.registrada_por_id in creados[User]
            for registro in Planilla.objects.filter(pk__in=creados[Planilla]):
                assert registro.cuartel == marca and registro.creada_por_id in creados[User]
            for registro in RecepcionBodega.objects.filter(pk__in=creados[RecepcionBodega]):
                assert registro.observaciones == marca and registro.responsable_id in creados[User]
            for registro in OperacionOffline.objects.filter(pk__in=creados[OperacionOffline]):
                assert registro.usuario_id in creados[User]
            with transaction.atomic():
                for modelo in (Session, MarcacionQR, HistorialAsistencia, HistorialCosecha, HistorialTrabajador,
                               OperacionOffline, RecepcionBodega, Asistencia, Cosecha, Planilla, Trabajador, User):
                    modelo.objects.filter(pk__in=creados[modelo]).delete()
            comprobar('Datos sintéticos de esta ejecución eliminados sin tocar otros IDs', all(not modelo.objects.filter(pk__in=ids).exists() for modelo, ids in creados.items()))
            originales_intactos = True
            for coleccion, documentos in datos.get('originales', {}).items():
                actuales = {str(doc['_id']): huella(doc) for doc in connection.get_collection(coleccion).find({})}
                if any(actuales.get(pk) != valor for pk, valor in documentos.items()):
                    originales_intactos = False
            comprobar('Registros anteriores, contraseñas y valores originales conservados', originales_intactos)
    post_save.disconnect(rastrear)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fase', choices=('preparar', 'operar', 'leer', 'limpiar'))
    parser.add_argument('--manifiesto', type=Path)
    opciones = parser.parse_args()
    try:
        if opciones.fase:
            assert opciones.manifiesto is not None
            ejecutar_fase(opciones.fase, opciones.manifiesto)
        else:
            raise SystemExit(principal())
    except Exception as error:
        print('ERROR:', type(error).__name__, str(error) if isinstance(error, AssertionError) else 'Revisar la fase indicada; no se muestran credenciales.', flush=True)
        raise SystemExit(1) from None
