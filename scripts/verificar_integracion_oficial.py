"""Prueba real con commits y lectura en otro proceso; limpia solo sus propios IDs."""
import argparse
import hashlib
import json
import logging
import os
from pathlib import Path
import secrets
import subprocess
import sys
import uuid

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')


def leer(ruta):
    return json.loads(ruta.read_text(encoding='utf-8'))


def guardar(ruta, datos):
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding='utf-8')


def principal():
    respaldo = leer(RAIZ / 'pruebas/respaldo_auditoria_actual.json')['manifesto']
    meta = leer(RAIZ / respaldo)
    assert meta['base'] == 'agrokodit' and meta['verificado']
    assert hashlib.sha256((RAIZ / meta['respaldo']).read_bytes()).hexdigest() == meta['sha256_comprimido']
    ruta = RAIZ / 'pruebas' / f'integracion_oficial_{uuid.uuid4().hex}.json'
    guardar(ruta, {'ejecucion': uuid.uuid4().hex, 'respaldo': respaldo, 'creados': [], 'resultados': [], 'correcto': False})
    correcto = False
    try:
        for nombre in ('operar', 'persistencia', 'http'):
            print(f'FASE {nombre}', flush=True)
            resultado = subprocess.run([sys.executable, __file__, '--fase', nombre, '--manifiesto', str(ruta)], cwd=RAIZ)
            if resultado.returncode:
                break
        else:
            correcto = True
    finally:
        print('FASE limpiar y conservar: únicamente IDs propios', flush=True)
        limpieza = subprocess.run([sys.executable, __file__, '--fase', 'limpiar', '--manifiesto', str(ruta)], cwd=RAIZ)
        datos = leer(ruta)
        datos['correcto'] = correcto and limpieza.returncode == 0
        guardar(ruta, datos)
        guardar(RAIZ / 'pruebas/integracion_oficial_resultado.json', datos)
    print('Resultado:', 'OK' if datos['correcto'] else 'FALLÓ', flush=True)
    return 0 if datos['correcto'] else 1


def fase(nombre, ruta):
    import gzip
    from decimal import Decimal
    from io import BytesIO
    import django
    django.setup()
    from bson import json_util
    from django.apps import apps
    from django.conf import settings
    from django.contrib.auth.models import Group, User
    from django.contrib.sessions.models import Session
    from django.db import connection
    from django.db.models.signals import post_save
    from django.test import Client, override_settings
    from django.test.utils import setup_test_environment
    from django.urls import reverse
    from django.utils import timezone
    from openpyxl import load_workbook
    from pypdf import PdfReader
    from pagina.cuentas_prueba import CUENTAS
    from pagina.models import Asistencia, Cosecha, MovimientoFinanciero, Planilla, PrecioFruta, RecepcionBodega, Trabajador, VariedadManzana
    from pagina.roles import ADMINISTRADOR, COSECHERO, obtener_rol
    from scripts.verificar_cosechas_qr import leer_svg, rut_temporal

    assert connection.vendor == 'mongodb' and connection.settings_dict['NAME'] == 'agrokodit'
    datos = leer(ruta)
    marca = 'INTEGRACION_' + datos['ejecucion']
    logging.disable(logging.CRITICAL)
    setup_test_environment()

    def comprobar(etiqueta, condicion):
        datos['resultados'].append({'prueba': etiqueta, 'ok': bool(condicion)})
        guardar(ruta, datos)
        assert condicion, etiqueta
        print(etiqueta + ': OK', flush=True)

    def rastrear(sender, instance, created, **kwargs):
        if created and sender._meta.app_label in ('pagina', 'auth'):
            datos['creados'].append({'modelo': sender._meta.label_lower, 'pk': str(instance.pk)})
            guardar(ruta, datos)

    def objeto(modelo, clave):
        return modelo.objects.get(pk=modelo._meta.pk.to_python(datos[clave]))

    def enviar(cliente, vista, contenido, args=(), metodo='post', json_body=False):
        opciones = {'HTTP_X_CSRFTOKEN': cliente.cookies[settings.CSRF_COOKIE_NAME].value}
        if json_body:
            contenido = json.dumps(contenido)
            opciones['content_type'] = 'application/json'
        return getattr(cliente, metodo)(reverse(vista, args=args), contenido, **opciones)

    with override_settings(ALLOWED_HOSTS=['testserver'], DEBUG=False):
        if nombre == 'operar':
            post_save.connect(rastrear, weak=False)
            clientes, usuarios, fichas = {}, {}, {}
            clave = secrets.token_urlsafe(30)
            try:
                for cargo, _, _, _, rol in CUENTAS:
                    rut = rut_temporal()
                    while User.objects.filter(username=rut).exists() or Trabajador.objects.filter(rut=rut).exists():
                        rut = rut_temporal()
                    u = User.objects.create_user(rut, password=clave, first_name='Verificación', last_name=marca, is_staff=rol == ADMINISTRADOR)
                    u.groups.add(Group.objects.get(name=rol))
                    usuarios[cargo] = u
                    fichas[cargo] = Trabajador.objects.create(rut=rut, primer_nombre='Verificación', primer_apellido=cargo,
                        usuario=u if rol == COSECHERO else None, rol_laboral=cargo)
                    c = Client(enforce_csrf_checks=True)
                    clientes[cargo] = c
                    assert c.get(reverse('login')).status_code == 200
                    assert enviar(c, 'login', {'username': rut, 'password': clave}).status_code == 302
                    assert c.get(reverse('api_sesion')).status_code == 200
                    assert c.get(reverse('panel'), follow=True).status_code == 200
                    comprobar('Login real, sesión y panel: ' + cargo, obtener_rol(u) == rol)
                cosechador = fichas['cosechador']
                cosechador.supervisor = usuarios['jefe_cuadrilla']
                cosechador.save(update_fields=['supervisor'])
                admin, produccion, bodega, rh = (clientes[k] for k in ('administrador', 'encargado_produccion', 'encargado_bodega', 'encargado_asistencia'))
                variedad = VariedadManzana.objects.create(nombre=marca, creada_por=usuarios['administrador'])
                datos['variedad'] = str(variedad.pk)
                guardar(ruta, datos)
                assert enviar(admin, 'precios_frutas', {'variedad': str(variedad.pk), 'precio': '350'}).status_code == 302
                precio = PrecioFruta.objects.get(variedad=variedad)
                comprobar('Precio manual real e historial inicial en Atlas', precio.precio == Decimal('350') and precio.historial.count() == 1)
                assert enviar(admin, 'crear_modulo', {'fecha': timezone.localdate().isoformat(), 'cuartel': marca,
                    'trabajadores': [str(cosechador.pk)]}, ['planillas']).status_code == 302
                planilla = Planilla.objects.get(cuartel=marca)
                datos['planilla'] = str(planilla.pk)
                guardar(ruta, datos)
                imagen = clientes['cosechador'].get(reverse('imagen_qr_trabajador', args=[cosechador.pk]))
                codigo = leer_svg(imagen.content)
                comprobar('QR personal servido y decodificado de verdad', imagen.status_code == 200 and cosechador.rut not in codigo)
                identificacion = enviar(produccion, 'identificar_cosecha_qr', {'codigo': codigo}, json_body=True)
                assert identificacion.status_code == 200
                solicitud = {'codigo': codigo, 'confirmacion': identificacion.json()['confirmacion'], 'solicitud': str(uuid.uuid4()),
                    'identidad_confirmada': True, 'cosecha': {'fecha': timezone.localdate().isoformat(), 'cuartel': marca,
                        'predio': marca, 'huerto': marca, 'variedad': str(variedad.pk), 'kilos': '100', 'observaciones': 'Prueba reversible'}}
                assert enviar(produccion, 'registrar_cosecha_qr', solicitud, json_body=True).status_code == 200
                assert enviar(produccion, 'registrar_cosecha_qr', solicitud, json_body=True).status_code == 200
                cosecha = Cosecha.objects.get(planilla=planilla)
                datos['cosecha'] = str(cosecha.pk)
                guardar(ruta, datos)
                comprobar('Cosecha QR real y reenvío idempotente', cosecha.kilos == Decimal('100') and cosecha.valor_produccion == Decimal('35000'))
                assert enviar(admin, 'editar_precio_fruta', {'variedad': str(variedad.pk), 'precio': '400'}, [precio.pk]).status_code == 302
                solicitud['solicitud'] = str(uuid.uuid4())
                solicitud['cosecha']['kilos'] = '50'
                assert enviar(produccion, 'registrar_cosecha_qr', solicitud, json_body=True).status_code == 200
                cosecha.refresh_from_db()
                comprobar('Precio nuevo e importes históricos conservados', cosecha.precio_kilo_produccion == Decimal('350')
                    and precio.historial.count() == 2 and Cosecha.objects.filter(planilla=planilla, valor_produccion=20000).exists())
                identificacion = enviar(rh, 'identificar_qr', {'codigo': codigo}, json_body=True)
                asistencia_datos = {'codigo': codigo, 'confirmacion': identificacion.json()['confirmacion'], 'identidad_confirmada': True,
                                     'solicitud': str(uuid.uuid4()), 'accion': 'entrada'}
                assert enviar(rh, 'registrar_qr', asistencia_datos, json_body=True).status_code == 200
                assert enviar(rh, 'registrar_qr', asistencia_datos, json_body=True).status_code == 200
                asistencia_datos.update(accion='salida', solicitud=str(uuid.uuid4()))
                assert enviar(rh, 'registrar_qr', asistencia_datos, json_body=True).status_code == 200
                asistencia = Asistencia.objects.get(trabajador=cosechador)
                comprobar('Asistencia QR: entrada/salida automáticas y sin duplicados', asistencia.entrada is not None and asistencia.salida is not None)
                assert enviar(rh, 'editar_modulo', {'trabajador': str(cosechador.pk), 'fecha': timezone.localdate().isoformat(),
                    'estado': 'presente', 'entrada': '08:30', 'salida': '17:00', 'observaciones': 'Corrección controlada reversible'},
                    ['asistencias', asistencia.pk]).status_code == 302
                entrega = {'solicitud': str(uuid.uuid4()), 'cosecha': str(cosecha.pk), 'ubicacion': marca, 'kilos': '40',
                            'cajas': '0', 'calidad': 'primera', 'estado': 'recibido', 'observaciones': 'Prueba reversible'}
                assert enviar(bodega, 'recepcion_producto', entrega).status_code == 302
                assert enviar(bodega, 'recepcion_producto', entrega).status_code == 302
                assert enviar(bodega, 'recepcion_producto', {**entrega, 'solicitud': str(uuid.uuid4()), 'kilos': '61'}).status_code == 200
                assert cosecha.recepciones.count() == 1
                entrega.update(solicitud=str(uuid.uuid4()), kilos='60')
                assert enviar(bodega, 'recepcion_producto', entrega).status_code == 302
                comprobar('Recepciones parciales: 100 kg, reenvío sin duplicación y exceso rechazado', cosecha.recepciones.count() == 2)
                assert enviar(admin, 'api_detalle', {'kilos': '99'}, ['cosechas', cosecha.pk], metodo='patch', json_body=True).status_code == 400
                assert enviar(admin, 'api_detalle', {'tarifa': '250', 'unidad_pago': 'kilos'}, ['cosechas', cosecha.pk], metodo='patch', json_body=True).status_code == 200
                reporte = admin.get(reverse('historial_cosechas'), {'cuartel': marca})
                comprobar('Producción conciliada: 150 cosechados, 100 recibidos, 50 pendientes', reporte.context['total_kilos'] == Decimal('150')
                    and reporte.context['kilos_recibidos'] == Decimal('100') and reporte.context['kilos_pendientes'] == Decimal('50'))
                comprobar('Desgloses semanales, mensuales, por huerto/cuartel y variedad', all(sum(f['kilos'] for f in g['filas']) == Decimal('150') for g in reporte.context['desgloses']))
                detalle = admin.get(reverse('detalle_planilla', args=[planilla.pk]))
                comprobar('Planilla: trabajador, asistencia y pago separados de producción', detalle.context['total_pago'] == Decimal('25000')
                    and detalle.context['total_produccion'] == Decimal('55000') and len(detalle.context['asistencias']) == 1
                    and len(detalle.context['trabajadores_asociados']) == 1)
                for tipo, monto in (('venta', '60000'), ('costo', '10000'), ('gasto', '5000'), ('remuneracion', '25000')):
                    movimiento = {'solicitud': str(uuid.uuid4()), 'tipo': tipo, 'fecha': timezone.localdate().isoformat(), 'concepto': marca,
                        'monto': monto, 'variedad': str(variedad.pk), 'predio': marca, 'huerto': marca, 'cuartel': marca}
                    assert enviar(admin, 'registrar_movimiento', movimiento).status_code == 302
                    assert enviar(admin, 'registrar_movimiento', movimiento).status_code == 302
                finanzas = admin.get(reverse('ganancias_empresa'), {'cuartel': marca})
                comprobar('Ganancia neta real: 60000 - 10000 - 5000 - 25000 = 20000 CLP', finanzas.context['ganancia_neta'] == Decimal('20000')
                    and finanzas.context['valor_estimado'] == Decimal('55000') and MovimientoFinanciero.objects.filter(cuartel=marca).count() == 4)
                for cargo, c in clientes.items():
                    assert c.get(reverse('recepcion_producto')).status_code == (200 if cargo in ('administrador', 'encargado_bodega') else 403)
                    assert c.get(reverse('ganancias_empresa')).status_code == (200 if cargo == 'administrador' else 403)
                    assert enviar(c, 'registrar_movimiento', {}).status_code == (200 if cargo == 'administrador' else 403)
                comprobar('Diez perfiles: permisos de recepción y finanzas conservados', True)
                filtros = {'trabajador': str(cosechador.pk), 'cuadrilla': str(usuarios['jefe_cuadrilla'].pk)}
                for formato in ('pdf', 'xlsx'):
                    archivo = rh.get(reverse('reporte', args=['asistencia']), {**filtros, 'formato': formato})
                    assert archivo.status_code == 200
                    (RAIZ / f'pruebas/reporte_asistencia_controlado.{formato}').write_bytes(archivo.content)
                    if formato == 'pdf':
                        texto = '\n'.join(p.extract_text() for p in PdfReader(BytesIO(archivo.content)).pages)
                        assert cosechador.nombre_completo in texto and '8:30:00' in texto
                    else:
                        hoja = load_workbook(BytesIO(archivo.content)).active
                        assert hoja.max_row == 4 and hoja['C4'].value == cosechador.nombre_completo
                comprobar('PDF y Excel reales filtrados con horas válidas', True)
                datos['asistencia'] = str(asistencia.pk)
                datos['bodeguero'] = str(usuarios['encargado_bodega'].pk)
                guardar(ruta, datos)
            finally:
                for c in clientes.values():
                    if settings.CSRF_COOKIE_NAME in c.cookies:
                        enviar(c, 'api_salir', {})
                post_save.disconnect(rastrear)
        elif nombre == 'persistencia':
            cosecha, planilla = objeto(Cosecha, 'cosecha'), objeto(Planilla, 'planilla')
            asistencia = objeto(Asistencia, 'asistencia')
            comprobar('Proceso independiente: cosecha y precio histórico persistidos', cosecha.kilos == Decimal('100') and cosecha.valor_produccion == Decimal('35000'))
            comprobar('Proceso independiente: recepción, responsable y ubicación persistidos', cosecha.recepciones.count() == 2
                and all(r.responsable_id == objeto(User, 'bodeguero').pk and r.huerto == marca for r in cosecha.recepciones.all()))
            comprobar('Proceso independiente: asistencia corregida y asociación de planilla persistidas', asistencia.horas_trabajadas == Decimal('8.50') and planilla.trabajadores.count() == 1)
            comprobar('Proceso independiente: cuatro movimientos financieros persistidos', MovimientoFinanciero.objects.filter(cuartel=marca).count() == 4)
        elif nombre == 'http':
            # HTTP real contra el servidor oficial. Solo se cambia la clave de
            # una cuenta sintética propia; nunca la de una cuenta preexistente.
            import http.cookiejar
            import re
            import urllib.error
            import urllib.parse
            import urllib.request
            post_save.connect(rastrear, weak=False)
            rut = rut_temporal()
            while User.objects.filter(username=rut).exists():
                rut = rut_temporal()
            temporal = User.objects.create_user(rut, is_staff=True, first_name='Verificación HTTP', last_name=marca)
            temporal.groups.add(Group.objects.get(name=ADMINISTRADOR))
            assert obtener_rol(temporal) == ADMINISTRADOR
            clave_http = secrets.token_urlsafe(30)
            temporal.set_password(clave_http)
            temporal.save(update_fields=['password'])
            base = 'http://127.0.0.1:8000'
            cookies = http.cookiejar.CookieJar()
            navegador = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))
            formulario = navegador.open(base + '/login/', timeout=30).read().decode()
            token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', formulario).group(1)
            cuerpo = urllib.parse.urlencode({'username': temporal.username, 'password': clave_http, 'csrfmiddlewaretoken': token}).encode()
            assert navegador.open(base + '/login/', data=cuerpo, timeout=30).status == 200
            perfil = json.loads(navegador.open(base + '/api/v1/sesion/', timeout=30).read())
            from pagina.identificadores import publico
            assert perfil['usuario']['id'] == publico(temporal.pk)
            cookie = next(c.value for c in cookies if c.name == settings.SESSION_COOKIE_NAME)
            siguiente = urllib.request.build_opener()
            peticion = urllib.request.Request(base + '/api/v1/sesion/', headers={'Cookie': settings.SESSION_COOKIE_NAME + '=' + cookie})
            assert siguiente.open(peticion, timeout=30).status == 200
            for direccion in ('/recepcion-producto/', '/ganancias/empresa/', '/api/v1/trabajadores/'):
                assert navegador.open(base + direccion, timeout=30).status == 200
            salida = urllib.request.Request(base + '/api/v1/salir/', data=b'{}',
                headers={'X-CSRFToken': perfil['csrf'], 'Content-Type': 'application/json'})
            assert navegador.open(salida, timeout=30).status == 200
            try:
                siguiente.open(peticion, timeout=30)
            except urllib.error.HTTPError as error:
                assert error.code == 401
            else:
                raise AssertionError('La cookie revocada todavía permite acceder.')
            comprobar('Servidor HTTP oficial: login, cookies, API y pantallas reales 200; logout revoca sesión', True)
        elif nombre == 'limpiar':
            meta = leer(RAIZ / datos['respaldo'])
            for r in datos['creados']:
                modelo = apps.get_model(r['modelo'])
                assert r['pk'] not in meta['colecciones'].get(modelo._meta.db_table, {}).get('documentos', {}), 'Un ID original nunca puede limpiarse.'
            usuarios = [User._meta.pk.to_python(r['pk']) for r in datos['creados'] if r['modelo'] == 'auth.user']
            # Las sesiones no se escriben en el manifiesto: son credenciales.
            for sesion in Session.objects.all():
                if sesion.get_decoded().get('_auth_user_id') in {str(u) for u in usuarios}:
                    Session.objects.filter(pk=sesion.pk).delete()
            User.groups.through.objects.filter(user_id__in=usuarios).delete()
            User.user_permissions.through.objects.filter(user_id__in=usuarios).delete()
            planillas = [Planilla._meta.pk.to_python(r['pk']) for r in datos['creados'] if r['modelo'] == 'pagina.planilla']
            Planilla.trabajadores.through.objects.filter(planilla_id__in=planillas).delete()
            for r in reversed(datos['creados']):
                modelo = apps.get_model(r['modelo'])
                pk = modelo._meta.pk.to_python(r['pk'])
                campo = modelo._meta.pk
                clave = campo.get_db_prep_value(pk, connection)
                connection.get_collection(modelo._meta.db_table).delete_one({campo.column: clave})
            comprobar('Todos los documentos temporales retirados por sus IDs', all(
                not apps.get_model(r['modelo']).objects.filter(pk=apps.get_model(r['modelo'])._meta.pk.to_python(r['pk'])).exists()
                for r in datos['creados']))
            meta = leer(RAIZ / datos['respaldo'])
            with gzip.open(RAIZ / meta['respaldo'], 'rb') as archivo:
                original = json_util.loads(archivo.read().decode())
            cantidad = 0
            for nombre_coleccion, contenido in original['colecciones'].items():
                for anterior in contenido['documentos']:
                    actual = connection.database[nombre_coleccion].find_one({'_id': anterior['_id']})
                    assert actual is not None and all(k in actual for k in anterior), 'Falta un documento/campo original.'
                    proyeccion = {k: actual[k] for k in anterior}
                    assert json_util.dumps(proyeccion, sort_keys=True) == json_util.dumps(anterior, sort_keys=True), 'Cambió información oficial anterior.'
                    cantidad += 1
            comprobar(f'Conservación exacta de todos los campos de {cantidad} documentos oficiales originales', True)
        else:
            raise ValueError('Fase desconocida')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--fase', choices=['operar', 'persistencia', 'http', 'limpiar'])
    parser.add_argument('--manifiesto', type=Path)
    argumentos = parser.parse_args()
    if argumentos.fase:
        try:
            fase(argumentos.fase, argumentos.manifiesto)
        except Exception as error:
            import traceback
            lugar = traceback.extract_tb(error.__traceback__)[-1]
            print(f'FALLÓ fase {argumentos.fase}: {type(error).__name__}, {Path(lugar.filename).name}:{lugar.lineno}. Datos privados omitidos.', file=sys.stderr)
            raise SystemExit(1) from None
    else:
        raise SystemExit(principal())
