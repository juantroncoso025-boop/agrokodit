"""Generación y lectura real del QR, registro y consulta; revierte la prueba."""
from decimal import Decimal
import json
import logging
import os
from pathlib import Path
import re
import sys
import uuid
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')


class RevertirPrueba(Exception):
    pass


def leer_svg(contenido):
    from PIL import Image, ImageDraw
    import zxingcpp
    svg = ElementTree.fromstring(contenido)
    ancho = round(float(svg.attrib['viewBox'].split()[2]) * 10)
    imagen = Image.new('L', (ancho, ancho), color=255)
    dibujo = ImageDraw.Draw(imagen)
    for ruta in svg.iter('{http://www.w3.org/2000/svg}path'):
        for x, y, x1, y1, _ in re.findall(r'M([\d.]+),([\d.]+)H([\d.]+)V([\d.]+)H([\d.]+)z', ruta.attrib['d']):
            dibujo.rectangle((round(float(x)*10), round(float(y)*10), round(float(x1)*10)-1, round(float(y1)*10)-1), fill=0)
    lectura = zxingcpp.read_barcode(imagen)
    assert lectura, 'No se pudo decodificar el SVG servido por Django.'
    return lectura.text


def rut_temporal():
    numero = str(80000000 + uuid.uuid4().int % 9999999)
    suma = sum(int(d) * (2 + i % 6) for i, d in enumerate(reversed(numero)))
    dv = 11 - suma % 11
    return numero + '-' + ('0' if dv == 11 else 'K' if dv == 10 else str(dv))


def ejecutar():
    import django
    django.setup()
    from django.conf import settings
    from django.contrib.auth.models import Group, User
    from django.contrib.sessions.models import Session
    from django.db import connection
    from django.test import Client, override_settings
    from django.urls import reverse
    from django.utils import timezone
    from pagina.models import Asistencia, Cosecha, HistorialCosecha, OperacionOffline, Planilla, Trabajador, VariedadManzana
    from pagina.qr_asistencia import codigo_trabajador
    from pagina.roles import COSECHERO, SUPERVISOR
    from pagina.transacciones import transaction

    mongo = connection.vendor == 'mongodb'
    print('Base existente:', connection.settings_dict['NAME'], flush=True)
    if mongo:
        assert connection.database.command('ping')['ok'] == 1
        print('Conexión real a Atlas: OK', flush=True)
    modelos = (User, Trabajador, Cosecha, HistorialCosecha, OperacionOffline, Planilla, Asistencia, Session)
    cantidades = {modelo: modelo.objects.count() for modelo in modelos}
    logging.disable(logging.CRITICAL)
    with override_settings(ALLOWED_HOSTS=['testserver'], DEBUG=False):
        try:
            with transaction.atomic():
                ruts = [rut_temporal(), rut_temporal()]
                while len(set(ruts)) != 2 or Trabajador.objects.filter(rut__in=ruts).exists() or User.objects.filter(username__in=ruts).exists():
                    ruts = [rut_temporal(), rut_temporal()]
                encargado = User.objects.create(username=ruts[0], first_name='Encargado', last_name='Prueba QR')
                encargado.groups.add(Group.objects.get(name=SUPERVISOR))
                Trabajador.objects.create(rut=ruts[0], primer_nombre='Encargado', primer_apellido='Prueba', rol_laboral='encargado_produccion')
                cuenta = User.objects.create(username=ruts[1])
                cuenta.groups.add(Group.objects.get(name=COSECHERO))
                persona = Trabajador.objects.create(rut=ruts[1], primer_nombre='Cosechador', segundo_nombre='Prueba',
                                                     primer_apellido='QR', usuario=cuenta, rol_laboral='cosechador')

                def cliente(usuario):
                    c = Client(enforce_csrf_checks=True)
                    c.force_login(usuario)
                    assert c.get(reverse('api_csrf')).status_code == 200
                    return c

                def enviar(c, nombre, datos):
                    return c.post(reverse(nombre), json.dumps(datos), content_type='application/json',
                                  HTTP_X_CSRFTOKEN=c.cookies[settings.CSRF_COOKIE_NAME].value)

                trabajador = cliente(cuenta)
                panel = trabajador.get(reverse('panel_cosechero'))
                assert panel.status_code == 200 and b'Descargar QR' in panel.content
                imagen = trabajador.get(reverse('imagen_qr_trabajador', args=[persona.pk]))
                assert imagen.status_code == 200
                codigo = leer_svg(imagen.content)
                assert codigo == codigo_trabajador(persona) and persona.rut not in codigo
                print('QR personal real generado, reutilizado y decodificado: OK', flush=True)
                produccion = cliente(encargado)
                assert produccion.get(reverse('escanear_cosecha_qr')).status_code == 200
                identificacion = enviar(produccion, 'identificar_cosecha_qr', {'codigo': codigo})
                assert identificacion.status_code == 200
                datos = {'codigo': codigo, 'confirmacion': identificacion.json()['confirmacion'],
                         'solicitud': str(uuid.uuid4()), 'identidad_confirmada': True,
                         'cosecha': {'fecha': timezone.localdate().isoformat(), 'predio': 'Predio de prueba',
                                     'huerto': 'Manzanos de prueba', 'cuartel': 'QR prueba ' + uuid.uuid4().hex,
                                     'variedad': str(VariedadManzana.objects.get(clave='manzana gala').pk), 'kilos': '42.75', 'observaciones': 'Prueba transaccional revertida'}}
                respuesta = enviar(produccion, 'registrar_cosecha_qr', datos)
                assert respuesta.status_code == 200, respuesta.content[:400]
                cosecha = Cosecha.objects.get(trabajador=persona)
                assert cosecha.kilos == Decimal('42.75') and cosecha.registrada_por_id == encargado.pk
                assert cosecha.historial.get().responsable_id == encargado.pk
                if mongo:
                    remoto = connection.get_collection(Cosecha._meta.db_table).find_one({'_id': cosecha.pk}, session=connection.session)
                    assert remoto['trabajador_id'] == persona.pk and remoto['registrada_por_id'] == encargado.pk
                    assert Decimal(str(remoto['kilos'])) == Decimal('42.75')
                    print('Documento real en agrokodit.' + Cosecha._meta.db_table + ', kilos, responsable y auditoría: OK', flush=True)
                assert enviar(produccion, 'registrar_cosecha_qr', datos).json() == respuesta.json()
                assert Cosecha.objects.filter(trabajador=persona).count() == 1
                print('Reenvío sin duplicados: OK', flush=True)
                consulta = trabajador.get(reverse('historial_cosechas'))
                assert consulta.status_code == 200
                assert b'42,75' in consulta.content or b'42.75' in consulta.content
                filtrado = produccion.get(reverse('historial_cosechas'), {
                    'desde': datos['cosecha']['fecha'], 'hasta': datos['cosecha']['fecha'],
                    'trabajador': str(persona.pk), 'huerto': datos['cosecha']['huerto'],
                    'cuartel': datos['cosecha']['cuartel'],
                })
                assert filtrado.status_code == 200
                assert b'42,75' in filtrado.content or b'42.75' in filtrado.content
                assert trabajador.get(reverse('escanear_cosecha_qr')).status_code == 403
                assert trabajador.get(reverse('editar_modulo', args=['cosechas', cosecha.pk])).status_code == 403
                administrador = User.objects.create(username='verif_cosecha_' + uuid.uuid4().hex, is_superuser=True, is_staff=True)
                admin = cliente(administrador)
                correccion = admin.patch(reverse('api_detalle', args=['cosechas', cosecha.pk]),
                    json.dumps({'kilos': '50.25'}), content_type='application/json',
                    HTTP_X_CSRFTOKEN=admin.cookies[settings.CSRF_COOKIE_NAME].value)
                assert correccion.status_code == 200, correccion.content[:400]
                cosecha.refresh_from_db()
                assert cosecha.kilos == Decimal('50.25') and cosecha.estado == 'corregido'
                assert cosecha.historial.count() == 2
                assert cosecha.historial.first().responsable_id == administrador.pk
                if mongo:
                    remoto = connection.get_collection(Cosecha._meta.db_table).find_one({'_id': cosecha.pk}, session=connection.session)
                    assert Decimal(str(remoto['kilos'])) == Decimal('50.25')
                print('Filtros y corrección autorizada con valores anteriores y responsable en auditoría: OK', flush=True)
                qr_cosecha = produccion.get(reverse('imagen_qr_cosecha', args=[cosecha.pk]))
                codigo_registro = leer_svg(qr_cosecha.content)
                assert enviar(produccion, 'identificar_cosecha_qr', {'codigo': codigo_registro}).json()['tipo'] == 'cosecha'
                Trabajador.objects.filter(pk=persona.pk).update(qr_activo=False)
                assert enviar(produccion, 'identificar_cosecha_qr', {'codigo': codigo}).status_code == 400
                assert Asistencia.objects.count() == cantidades[Asistencia]
                print('Consulta del cosechador, permisos, revocación y separación de asistencia: OK', flush=True)
                raise RevertirPrueba
        except RevertirPrueba:
            pass
    assert all(modelo.objects.count() == cantidad for modelo, cantidad in cantidades.items()), 'No se revirtieron todos los datos de prueba.'
    print('Prueba revertida íntegramente; datos anteriores conservados: OK', flush=True)


if __name__ == '__main__':
    ejecutar()
