"""Prueba real aislada: revierte los datos locales y limpia solo su documento QR.

Ejecutar con .venv/Scripts/python.exe scripts/verificar_qr_atlas.py.
Requiere las dependencias opcionales de requirements-verificacion-qr.txt.
"""
from pathlib import Path
import json
import os
import re
import secrets
import sys
from unittest.mock import patch
import uuid
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')


def ejecutar():
    import django
    django.setup()
    from django.conf import settings
    from django.contrib.auth.models import User
    from django.db import transaction
    from django.test import Client, override_settings
    from django.urls import reverse
    from PIL import Image, ImageDraw
    import zxingcpp
    from config.atlas import base_de_datos
    from pagina.asistencias_atlas import sincronizar_asistencia
    from pagina.models import Asistencia, Trabajador
    from pagina.qr_asistencia import codigo_trabajador

    if settings.MONGODB_ACTIVO:
        raise RuntimeError('Esta prueba utiliza una transacción SQLite aislada.')
    base = base_de_datos()
    assert base.name == 'agrokodit'
    base.command('ping')
    print('Ping real a agrokodit: OK')
    coleccion = base['asistencias']
    identificador = uuid.uuid4()
    trabajador_id = None
    conteos = (User.objects.count(), Trabajador.objects.count(), Asistencia.objects.count())
    try:
        with override_settings(ALLOWED_HOSTS=['testserver'], SINCRONIZAR_ASISTENCIAS_ATLAS=False), transaction.atomic():
            usuario = User.objects.create(username='prueba_qr_' + uuid.uuid4().hex[:12], is_active=True, is_staff=True, is_superuser=True)
            while True:
                numero = str(90000000 + secrets.randbelow(9999999))
                suma = sum(int(d) * (2 + i % 6) for i, d in enumerate(reversed(numero)))
                dv = 11 - suma % 11
                rut = numero + '-' + ('0' if dv == 11 else 'K' if dv == 10 else str(dv))
                if not Trabajador.objects.filter(rut=rut).exists():
                    break
            persona = Trabajador.objects.create(rut=rut, primer_nombre='Prueba', segundo_nombre='Técnica',
                primer_apellido='QR', rol_laboral='cosechador')
            trabajador_id = str(persona.pk)
            cliente = Client()
            cliente.force_login(usuario)
            imagen = cliente.get(reverse('imagen_qr_trabajador', args=[persona.pk]))
            assert imagen.status_code == 200
            # Rasterizar los cuadrados del SVG entregado por la ruta real.
            svg = ElementTree.fromstring(imagen.content)
            ancho = round(float(svg.attrib['viewBox'].split()[2]) * 10)
            bitmap = Image.new('L', (ancho, ancho), color=255)
            dibujo = ImageDraw.Draw(bitmap)
            for ruta in svg.iter('{http://www.w3.org/2000/svg}path'):
                for x, y, x1, y1, _ in re.findall(r'M([\d.]+),([\d.]+)H([\d.]+)V([\d.]+)H([\d.]+)z', ruta.attrib['d']):
                    dibujo.rectangle((round(float(x)*10), round(float(y)*10), round(float(x1)*10)-1, round(float(y1)*10)-1), fill=0)
            lectura = zxingcpp.read_barcode(bitmap)
            assert lectura and lectura.text == codigo_trabajador(persona)
            assert rut not in lectura.text and persona.nombre_completo not in lectura.text
            print('SVG real generado y decodificado sin datos personales: OK')

            def post(nombre, datos):
                return cliente.post(reverse(nombre), json.dumps(datos), content_type='application/json')

            respuesta = post('identificar_qr', {'codigo': lectura.text})
            assert respuesta.status_code == 200
            datos = {'codigo': lectura.text, 'confirmacion': respuesta.json()['confirmacion'],
                     'accion': 'entrada', 'solicitud': str(uuid.uuid4()), 'identidad_confirmada': True}
            with patch.object(Asistencia._meta.get_field('atlas_id'), 'get_default', return_value=identificador):
                respuesta = post('registrar_qr', datos)
            assert respuesta.status_code == 200, 'La entrada no fue confirmada en Atlas.'
            registro = Asistencia.objects.get(atlas_id=identificador)
            remoto = coleccion.find_one({'_id': str(identificador)})
            assert remoto and remoto['trabajador_id'] == trabajador_id
            assert remoto['entrada'] == registro.entrada.isoformat() and remoto['salida'] is None
            assert remoto['registrada_por_id'] == str(usuario.pk)
            assert post('registrar_qr', datos).status_code == 200
            assert post('registrar_qr', {**datos, 'solicitud': str(uuid.uuid4())}).status_code == 409
            print('Entrada persistida, usuario responsable y prevención de duplicados en Atlas: OK')
            salida = {**datos, 'accion': 'salida', 'solicitud': str(uuid.uuid4())}
            assert post('registrar_qr', salida).status_code == 200
            registro.refresh_from_db()
            remoto = coleccion.find_one({'_id': str(identificador)})
            assert remoto['salida'] == registro.salida.isoformat() and len(remoto['historial']) == 2
            assert coleccion.count_documents({'_id': str(identificador)}) == 1
            print('Salida persistida en el mismo documento y auditoría de ambas marcaciones: OK')
            respuesta = cliente.patch(reverse('api_detalle', args=['asistencias', registro.pk]),
                json.dumps({'observaciones': 'Corrección técnica de prueba'}), content_type='application/json')
            assert respuesta.status_code == 200
            assert sincronizar_asistencia(registro.pk)
            remoto = coleccion.find_one({'_id': str(identificador)})
            assert remoto['observaciones'] == 'Corrección técnica de prueba' and len(remoto['historial']) == 3
            assert cliente.get(reverse('lista_modulo', args=['asistencias'])).status_code == 200
            assert cliente.get(reverse('historial_asistencia', args=[registro.pk])).status_code == 200
            assert cliente.post(reverse('cambiar_qr_trabajador', args=[persona.pk]), {'accion': 'revocar'}).status_code == 302
            assert post('identificar_qr', {'codigo': lectura.text}).status_code == 400
            print('Consulta, corrección autorizada, auditoría y revocación: OK')
            transaction.set_rollback(True)
    finally:
        # El filtro contiene únicamente el UUID aleatorio reservado por esta prueba.
        if trabajador_id is not None:
            coleccion.delete_one({'_id': str(identificador), 'trabajador_id': trabajador_id})
        assert coleccion.find_one({'_id': str(identificador)}) is None
    assert conteos == (User.objects.count(), Trabajador.objects.count(), Asistencia.objects.count())
    print('Prueba terminada: datos locales de prueba revertidos y documento remoto de prueba eliminado.')


if __name__ == '__main__':
    try:
        ejecutar()
    except Exception as error:
        print('La verificación falló. Tipo de error:', type(error).__name__)
        # Solo mostrar errores propios, nunca los mensajes del driver.
        if isinstance(error, AssertionError):
            print(str(error))
        raise SystemExit(1) from None
