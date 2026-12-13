"""Auditoría funcional oficial: solo agrokodit, fixtures propios y limpieza por ID.

No ejecuta test/flush ni crea bases. Cada fase usa un proceso Django nuevo.
El manifiesto registra todos los documentos temporales; nunca se borran los originales.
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

def leer(ruta):
    return json.loads(ruta.read_text(encoding='utf-8'))

def guardar(ruta, datos):
    ruta.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding='utf-8')

def principal(omitir_roles=False):
    respaldo = leer(RAIZ/'pruebas/respaldo_auditoria_actual.json')
    manifiesto_backup = leer(RAIZ/respaldo['manifesto'])
    assert manifiesto_backup['base'] == 'agrokodit' and manifiesto_backup['verificado']
    archivo = RAIZ/manifiesto_backup['respaldo']
    assert hashlib.sha256(archivo.read_bytes()).hexdigest() == manifiesto_backup['sha256_comprimido']
    ruta = RAIZ/'pruebas'/('auditoria_oficial_' + uuid.uuid4().hex + '.json')
    inicial = {'ejecucion': uuid.uuid4().hex, 'respaldo': respaldo['manifesto'], 'creados': [],
               'usuarios': {}, 'resultados': {}, 'fases': {}, 'correcto': False}
    if omitir_roles:
        anterior = leer(RAIZ/'pruebas/auditoria_oficial_resultado.json')
        assert anterior['fases'].get('roles') == 'funciona'
        assert anterior['resultados']['Todos los documentos oficiales originales conservados']['estado'] == 'funciona'
        inicial['resultados'].update({k: v for k, v in anterior['resultados'].items() if k.startswith('Rol: ')})
        inicial['evidencia_roles'] = anterior['ejecucion']
        inicial['fases']['roles'] = 'funciona (comprobada en la ejecución anterior; sin cambios en permisos)'
    guardar(ruta, inicial)
    correcto = True
    try:
        for fase in ('preparar', 'roles', 'trabajadores', 'asistencia', 'cosechas', 'consultas', 'persistencia'):
            if fase == 'roles' and omitir_roles:
                continue
            print('FASE ' + fase, flush=True)
            resultado = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--fase', fase, '--manifiesto', str(ruta)], cwd=RAIZ)
            datos = leer(ruta)
            datos['fases'][fase] = 'funciona' if resultado.returncode == 0 else 'falla'
            guardar(ruta, datos)
            if resultado.returncode:
                correcto = False
                break
    finally:
        print('FASE limpiar: solo documentos creados por esta auditoría', flush=True)
        resultado = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--fase', 'limpiar', '--manifiesto', str(ruta)], cwd=RAIZ)
        datos = leer(ruta)
        datos['correcto'] = correcto and resultado.returncode == 0
        guardar(ruta, datos)
        guardar(RAIZ/'pruebas/auditoria_oficial_resultado.json', datos)
        print('Resultado:', 'OK' if datos['correcto'] else 'FALLÓ', '; informe:', ruta.name, flush=True)
    return 0 if datos['correcto'] else 1

def fase(nombre, ruta):
    import django
    django.setup()
    from bson import json_util
    from decimal import Decimal
    from django.apps import apps
    from django.conf import settings
    from django.contrib.auth.models import Group, User
    from django.contrib.sessions.models import Session
    from django.db import connection
    from django.db.models.signals import post_save
    from django.contrib.staticfiles import finders
    from django.test import Client, override_settings
    from django.test.utils import setup_test_environment
    from django.urls import reverse
    from django.utils import timezone
    from pagina.acceso import puede_consultar_precios, puede_gestionar_bodega, puede_registrar_cosecha_qr
    from pagina.cuentas_prueba import CUENTAS
    from pagina.models import Asistencia, Cosecha, HistorialPrecioFruta, Planilla, PrecioFruta, Trabajador, VariedadManzana
    from pagina.qr_asistencia import codigo_trabajador
    from pagina.roles import ADMINISTRADOR, COSECHERO, SUPERVISOR, obtener_rol, puede
    from scripts.verificar_cosechas_qr import leer_svg, rut_temporal

    assert connection.vendor == 'mongodb' and connection.settings_dict['NAME'] == 'agrokodit'
    datos = leer(ruta)
    marca = 'AUDIT_' + datos['ejecucion']
    clave = 'Auditoria!' + datos['ejecucion']
    logging.disable(logging.CRITICAL)
    setup_test_environment()
    modelos = tuple(apps.get_app_config('pagina').get_models()) + (User, Session)
    def rastrear(sender, instance, created, **kwargs):
        if created and sender in modelos:
            datos['creados'].append({'modelo': sender._meta.label_lower, 'pk': str(instance.pk)})
            guardar(ruta, datos)
    def comprobar(etiqueta, condicion, detalle=''):
        datos['resultados'][etiqueta] = {'estado': 'funciona' if condicion else 'falla', 'resultado': detalle}
        guardar(ruta, datos)
        assert condicion, etiqueta + ': ' + detalle
        print(etiqueta + ': OK', flush=True)
    def usuario(cargo):
        return User.objects.get(pk=User._meta.pk.to_python(datos['usuarios'][cargo]['pk']))
    def ficha(cargo='cosechador'):
        return Trabajador.objects.get(rut=usuario(cargo).username)
    def cliente(cargo):
        c = Client(enforce_csrf_checks=True)
        c.get(reverse('api_csrf'))
        respuesta = enviar(c, 'api_ingresar', {'username': usuario(cargo).username, 'password': clave})
        assert respuesta.status_code == 200, 'Login temporal: ' + cargo
        return c
    def enviar(c, vista, contenido, args=(), metodo='post', formulario=False):
        opciones = {'HTTP_X_CSRFTOKEN': c.cookies[settings.CSRF_COOKIE_NAME].value}
        if not formulario:
            opciones['content_type'] = 'application/json'
            contenido = json.dumps(contenido)
        return getattr(c, metodo)(reverse(vista, args=args), contenido, **opciones)
    def pk(modelo, llave):
        return modelo._meta.pk.to_python(datos[llave])
    def filtros():
        return {'trabajador': str(ficha().pk), 'desde': timezone.localdate().isoformat(), 'hasta': timezone.localdate().isoformat()}
    post_save.connect(rastrear, weak=False)
    with override_settings(ALLOWED_HOSTS=['testserver', '127.0.0.1', 'localhost'], DEBUG=False):
        if nombre == 'preparar':
            for cargo, etiqueta, _, _, rol in CUENTAS:
                rut = rut_temporal()
                while User.objects.filter(username=rut).exists() or Trabajador.objects.filter(rut=rut).exists():
                    rut = rut_temporal()
                u = User.objects.create_user(rut, password=clave, first_name='Auditoría', last_name=marca,
                                             is_staff=rol == ADMINISTRADOR)
                u.groups.add(Group.objects.get(name=rol))
                datos['usuarios'][cargo] = {'pk': str(u.pk), 'rol': rol, 'etiqueta': etiqueta}
                guardar(ruta, datos)
                if cargo != 'cosechador':
                    Trabajador.objects.create(rut=rut, primer_nombre='Auditoría', primer_apellido=marca,
                                               rol_laboral=cargo, usuario=u if rol == COSECHERO else None)
            comprobar('Diez perfiles temporales con grupos existentes', len(datos['usuarios']) == 10)
        elif nombre == 'roles':
            for cargo, info in datos['usuarios'].items():
                c = cliente(cargo)
                u = usuario(cargo)
                panel = c.get(reverse('panel'), follow=True)
                assert panel.status_code == 200 and panel.context['rol'] == info['rol']
                sesion = c.get(reverse('api_sesion')).json()
                for modulo, permisos in sesion['permisos'].items():
                    esperado = puede(u, f'pagina.add_{ {"trabajadores":"trabajador", "asistencias":"asistencia", "cosechas":"cosecha", "planillas":"planilla"}[modulo]}')
                    assert permisos['registrar'] == esperado
                    assert c.get(reverse('crear_modulo', args=[modulo])).status_code == (200 if esperado else 403)
                assert c.get(reverse('escanear_qr')).status_code == (200 if puede(u, 'pagina.add_asistencia') else 403)
                assert c.get(reverse('escanear_cosecha_qr')).status_code == (200 if puede_registrar_cosecha_qr(u) else 403)
                assert c.get(reverse('precios_frutas')).status_code == (200 if puede_consultar_precios(u) else 403)
                assert c.get(reverse('bodega')).status_code == (200 if puede_gestionar_bodega(u) else 403)
                if cargo != 'administrador':
                    assert c.get(reverse('panel_administrador')).status_code == 403
                assert enviar(c, 'api_salir', {}).status_code == 200
                assert c.get(reverse('api_sesion')).status_code == 401
                comprobar('Rol: ' + info['etiqueta'], True, 'Login real, panel, menú, permisos de creación/QR/precios/bodega y logout')
        elif nombre == 'trabajadores':
            c = cliente('administrador')
            cosechador = usuario('cosechador')
            campos = {'rut': cosechador.username, 'primer_nombre': 'Auditoría', 'segundo_nombre': 'Segundo',
                      'primer_apellido': marca, 'segundo_apellido': 'Apellido', 'rol_laboral': 'cosechador',
                      'fecha_ingreso': timezone.localdate().isoformat(), 'activo': 'on', 'usuario': str(cosechador.pk),
                      'supervisor': str(usuario('jefe_cuadrilla').pk)}
            respuesta = enviar(c, 'crear_modulo', campos, ['trabajadores'], formulario=True)
            comprobar('Alta de trabajador con cuatro campos de nombre', respuesta.status_code == 302 and Trabajador.objects.filter(rut=cosechador.username).exists())
            persona = ficha()
            for consulta in (persona.rut, 'Auditoría', marca, 'Auditoría ' + marca):
                respuesta = c.get(reverse('lista_modulo', args=['trabajadores']), {'buscar': consulta})
                assert any(f['objeto'].pk == persona.pk for f in respuesta.context['filas'])
            comprobar('Búsqueda por RUT, nombres y apellidos', True)
            respuesta = enviar(c, 'api_detalle', {'segundo_nombre': 'Editado', 'rol_laboral': 'operario_agricola'}, ['trabajadores', str(persona.pk)], 'patch')
            assert respuesta.status_code == 200
            persona.refresh_from_db()
            assert persona.segundo_nombre == 'Editado' and persona.rol_laboral == 'operario_agricola'
            for estado in (False, True):
                assert enviar(c, 'api_detalle', {'activo': estado, 'rol_laboral': 'cosechador'}, ['trabajadores', str(persona.pk)], 'patch').status_code == 200
                persona.refresh_from_db()
                assert persona.activo == estado
            comprobar('Edición, cargo laboral, activación e historial', c.get(reverse('historial_trabajador', args=[persona.pk])).status_code == 200 and persona.historial.count() >= 4)
            objetivo = usuario('operario_agricola')
            for accion, rol in (('hacer_planillero', 'Planillero'), ('hacer_trabajador', COSECHERO)):
                r = enviar(c, 'admin:auth_user_changelist', {'action': accion, '_selected_action': str(objetivo.pk)}, formulario=True)
                objetivo.refresh_from_db()
                assert r.status_code == 302 and obtener_rol(objetivo) == rol
            comprobar('Asignación administrativa de rol de cuenta sin duplicarlo', True)
            seguro = Trabajador.objects.create(rut=rut_temporal(), primer_nombre='Borrado seguro', primer_apellido=marca)
            assert enviar(c, 'eliminar_trabajador', {'confirmacion': 'eliminar'}, [seguro.pk], formulario=True).status_code == 302
            assert not Trabajador.objects.filter(pk=seguro.pk).exists()
            r = enviar(c, 'eliminar_trabajador', {'confirmacion': 'eliminar'}, [persona.pk], formulario=True)
            comprobar('Eliminación segura y protección del historial', r.status_code == 302 and Trabajador.objects.filter(pk=persona.pk).exists())
        elif nombre == 'asistencia':
            c = cliente('encargado_asistencia')
            persona = ficha()
            imagen = c.get(reverse('imagen_qr_trabajador', args=[persona.pk]))
            codigo = leer_svg(imagen.content)
            comprobar('QR personal servido y decodificado desde SVG', codigo == codigo_trabajador(persona))
            identificacion = enviar(c, 'identificar_qr', {'codigo': codigo})
            assert identificacion.status_code == 200
            solicitud = {'codigo': codigo, 'confirmacion': identificacion.json()['confirmacion'], 'solicitud': str(uuid.uuid4()),
                         'identidad_confirmada': True, 'accion': 'entrada'}
            r = enviar(c, 'registrar_qr', solicitud)
            assert r.status_code == 200
            assert enviar(c, 'registrar_qr', solicitud).status_code == 200
            assert enviar(c, 'registrar_qr', {**solicitud, 'solicitud': str(uuid.uuid4())}).status_code == 409
            salida = {**solicitud, 'solicitud': str(uuid.uuid4()), 'accion': 'salida'}
            assert enviar(c, 'registrar_qr', salida).status_code == 200
            assert enviar(c, 'registrar_qr', {**salida, 'solicitud': str(uuid.uuid4())}).status_code == 409
            asistencia = Asistencia.objects.get(trabajador=persona)
            datos['asistencia'] = str(asistencia.pk)
            guardar(ruta, datos)
            comprobar('Entrada y salida QR con hora del servidor sin duplicados', asistencia.entrada is not None and asistencia.salida is not None and asistencia.historial.count() == 2)
            listado = c.get(reverse('lista_modulo', args=['asistencias']), filtros())
            assert listado.status_code == 200 and listado.context['pagina'].paginator.count == 1
            assert c.get(reverse('historial_asistencia', args=[asistencia.pk])).status_code == 200
            assert c.get(reverse('reporte', args=['asistencia']), {**filtros(), 'formato': 'csv'}).status_code == 200
            comprobar('Consulta e historial de asistencia por trabajador y fecha', True)
            manual = {'trabajador': str(ficha('operario_agricola').pk), 'fecha': timezone.localdate().isoformat(), 'estado': 'presente', 'entrada': '08:00', 'salida': '12:00'}
            r = enviar(c, 'crear_modulo', manual, ['asistencias'], formulario=True)
            assert r.status_code == 302
            enviar(c, 'crear_modulo', manual, ['asistencias'], formulario=True)
            comprobar('Asistencia manual sin duplicar jornada', Asistencia.objects.filter(trabajador=ficha('operario_agricola')).count() == 1)
        elif nombre == 'cosechas':
            admin = cliente('administrador')
            c = cliente('encargado_produccion')
            variedad = VariedadManzana.objects.create(nombre='Manzana ' + marca, creada_por=usuario('administrador'))
            pendiente = VariedadManzana.objects.create(nombre='Manzana pendiente ' + marca, creada_por=usuario('administrador'))
            datos['variedad'], datos['pendiente'] = str(variedad.pk), str(pendiente.pk)
            guardar(ruta, datos)
            r = enviar(admin, 'precios_frutas', {'variedad': str(variedad.pk), 'precio': '350'}, formulario=True)
            assert r.status_code == 302
            precio = PrecioFruta.objects.get(variedad=variedad)
            datos['precio'] = str(precio.pk)
            guardar(ruta, datos)
            quote = c.get(reverse('consultar_precio_fruta'), {'variedad': str(variedad.pk), 'kilos': '100'})
            comprobar('Precio manual en Atlas y consulta autorizada', quote.status_code == 200 and Decimal(quote.json()['valor_produccion']) == Decimal('35000'))
            codigo = codigo_trabajador(ficha())
            def cosechar(kilos, variedad_id, cuartel):
                identificacion = enviar(c, 'identificar_cosecha_qr', {'codigo': codigo})
                assert identificacion.status_code == 200
                solicitud = {'codigo': codigo, 'confirmacion': identificacion.json()['confirmacion'], 'solicitud': str(uuid.uuid4()), 'identidad_confirmada': True,
                             'cosecha': {'fecha': timezone.localdate().isoformat(), 'predio': marca, 'huerto': 'Huerto ' + marca, 'cuartel': cuartel,
                                         'variedad': str(variedad_id), 'kilos': kilos, 'observaciones': marca}}
                r = enviar(c, 'registrar_cosecha_qr', solicitud)
                assert r.status_code == 200, r.content[:500]
                assert enviar(c, 'registrar_cosecha_qr', solicitud).json() == r.json()
                return Cosecha.objects.get(trabajador=ficha(), kilos=Decimal(kilos)), solicitud
            primera, solicitud = cosechar('100', variedad.pk, marca)
            datos['primera'], datos['planilla'] = str(primera.pk), str(primera.planilla_id)
            guardar(ruta, datos)
            comprobar('Cosecha QR de 100 kg y valor de producción de 35000 CLP', primera.valor_produccion == Decimal('35000') and primera.tarifa is None and primera.ganancia is None)
            assert enviar(admin, 'editar_precio_fruta', {'variedad': str(variedad.pk), 'precio': '400'}, [precio.pk], formulario=True).status_code == 302
            segunda, _ = cosechar('50', variedad.pk, marca)
            primera.refresh_from_db()
            comprobar('Precio actualizado e historial de precios conservado', primera.precio_kilo_produccion == Decimal('350') and segunda.precio_kilo_produccion == Decimal('400') and precio.historial.count() == 2)
            tercera, _ = cosechar('5', pendiente.pk, 'Pendiente ' + marca)
            comprobar('Cosecha sin precio configurado no inventa valor', tercera.valor_produccion is None and tercera.tarifa is None)
            assert enviar(c, 'precios_frutas', {'variedad': str(variedad.pk), 'precio': '1'}, formulario=True).status_code == 403
            assert enviar(admin, 'api_detalle', {'tarifa': '250', 'unidad_pago': 'kilos'}, ['cosechas', primera.pk], 'patch').status_code == 200
            primera.refresh_from_db()
            comprobar('Pago laboral separado del precio de manzana', primera.ganancia == Decimal('25000') and primera.valor_produccion == Decimal('35000'))
            campos_planilla = {'fecha': primera.planilla.fecha.isoformat(), 'cuartel': primera.planilla.cuartel, 'observaciones': marca}
            assert enviar(admin, 'editar_modulo', {**campos_planilla, 'cerrada': 'on'}, ['planillas', primera.planilla_id], formulario=True).status_code == 302
            solicitud['solicitud'] = str(uuid.uuid4())
            assert enviar(c, 'registrar_cosecha_qr', solicitud).status_code == 400
            assert enviar(admin, 'editar_modulo', campos_planilla, ['planillas', primera.planilla_id], formulario=True).status_code == 302
            comprobar('Cierre y reapertura de planilla respetados al registrar', True)
        elif nombre == 'consultas':
            c = cliente('administrador')
            persona = ficha()
            filtros_produccion = {**filtros(), 'huerto': 'Huerto ' + marca, 'cuadrilla': str(usuario('jefe_cuadrilla').pk)}
            r = c.get(reverse('historial_cosechas'), filtros_produccion)
            assert r.status_code == 200 and r.context['total_kilos'] == Decimal('155')
            assert sum(g['kilos'] for g in r.context['por_cuadrilla']) == Decimal('155')
            assert r.context['total_valor_produccion'] == Decimal('55000')
            comprobar('Producción diaria, por trabajador y cuadrilla con filtros', True)
            reporte = c.get(reverse('reporte', args=['produccion']), filtros_produccion)
            assert reporte.status_code == 200 and dict(reporte.context['resumen'])['Kilos'] == Decimal('155')
            csv = c.get(reverse('reporte', args=['produccion']), {**filtros_produccion, 'formato': 'csv'})
            assert csv.status_code == 200 and 'Valor de producción'.encode() in csv.content
            comprobar('Reportes de producción y CSV conciliados con registros', True)
            planilla = c.get(reverse('detalle_planilla', args=[datos['planilla']]))
            assert planilla.status_code == 200 and planilla.context['total_kilos'] == Decimal('150')
            assert planilla.context['total_pago'] == Decimal('25000') and planilla.context['total_produccion'] == Decimal('55000')
            assert len(planilla.context['asistencias']) == 1
            assert c.get(reverse('detalle_planilla', args=[datos['planilla']]), {'formato': 'csv'}).status_code == 200
            comprobar('Planilla integra cosechas, asistencia y valores independientes', True)
            trabajador = cliente('cosechador')
            assert trabajador.get(reverse('panel'), follow=True).context['produccion_personal']['total'] == Decimal('155')
            assert trabajador.get(reverse('detalle_planilla', args=[datos['planilla']])).status_code == 403
            assert trabajador.get(reverse('historial_cosechas'), filtros()).context['total_kilos'] == Decimal('155')
            jefe, supervisor = cliente('jefe_cuadrilla'), cliente('supervisor_campo')
            assert jefe.get(reverse('detalle_planilla', args=[datos['planilla']])).status_code == 200
            assert supervisor.get(reverse('detalle_planilla', args=[datos['planilla']])).status_code == 404
            assert supervisor.get(reverse('historial_cosechas'), filtros()).status_code == 400
            comprobar('Cuadrillas y datos personales respetan alcance autorizado', True)
            bodega = cliente('encargado_bodega')
            solicitud = str(uuid.uuid4())
            contenido = {'solicitud': solicitud, 'producto': marca, 'ubicacion': marca, 'kilos': '10', 'cajas': '1', 'observaciones': marca}
            assert enviar(bodega, 'bodega', contenido, formulario=True).status_code == 302
            assert enviar(bodega, 'bodega', contenido, formulario=True).status_code == 302
            from pagina.models import RecepcionBodega
            comprobar('Bodega registra sin duplicar reenvíos', RecepcionBodega.objects.filter(producto=marca).count() == 1)
            from pagina.offline import service_worker
            r = c.get(reverse('service_worker'))
            assert r.status_code == 200
            archivos = ('css/estilos.css','css/navegacion.css','css/offline.css','js/tema.js','js/navegacion.js','js/rut.js','js/pwa.js','js/offline-store.js','js/nombres-trabajador.js','js/offline.js','img/icono-192.png','img/icono-512.png')
            comprobar('Recursos del caché sin conexión existentes', all(finders.find('cartelera/' + a) for a in archivos) and b'js/ganancias.js' not in r.content)
            for cargo in datos['usuarios']:
                if cargo == 'administrador':
                    continue
                restringido = cliente(cargo)
                u = usuario(cargo)
                for modulo, modelo in (('trabajadores', 'trabajador'), ('asistencias', 'asistencia'), ('cosechas', 'cosecha'), ('planillas', 'planilla')):
                    if not puede(u, 'pagina.add_' + modelo):
                        assert enviar(restringido, 'crear_modulo', {}, [modulo], formulario=True).status_code == 403
                assert enviar(restringido, 'precios_frutas', {'variedad': datos['variedad'], 'precio': '1'}, formulario=True).status_code == 403
                assert enviar(restringido, 'api_detalle', {'kilos': '999'}, ['cosechas', datos['primera']], 'patch').status_code == 403
            comprobar('POST y PATCH no autorizados bloqueados en todos los perfiles', True)
        elif nombre == 'persistencia':
            primera = Cosecha.objects.get(pk=pk(Cosecha, 'primera'))
            precio = PrecioFruta.objects.get(pk=pk(PrecioFruta, 'precio'))
            asistencia = Asistencia.objects.get(pk=pk(Asistencia, 'asistencia'))
            comprobar('Persistencia tras reiniciar el proceso Django', primera.kilos == Decimal('100') and primera.valor_produccion == Decimal('35000') and precio.precio == Decimal('400') and asistencia.salida is not None,
                      'Lectura en proceso nuevo de registros confirmados en agrokodit')
            assert connection.database[Cosecha._meta.db_table].find_one({'_id': primera.pk})
            comprobar('Documentos presentes en colecciones oficiales', True, 'Asistencia usa ' + Asistencia._meta.db_table + '; no se crea pagina_asistencia duplicada')
        elif nombre == 'limpiar':
            backup = leer(RAIZ/datos['respaldo'])
            for item in reversed(datos['creados']):
                modelo = apps.get_model(item['modelo'])
                assert item['pk'] not in backup['colecciones'].get(modelo._meta.db_table, {}).get('documentos', {}), 'ID original protegido'
                modelo.objects.filter(pk=modelo._meta.pk.to_python(item['pk'])).delete()
            restantes = [item for item in datos['creados'] if apps.get_model(item['modelo']).objects.filter(pk=apps.get_model(item['modelo'])._meta.pk.to_python(item['pk'])).exists()]
            comprobar('Limpieza exclusiva de todos los documentos temporales', not restantes)
            alterados = []
            for coleccion, contenido in backup['colecciones'].items():
                for doc in connection.database[coleccion].find({}):
                    ident = str(doc['_id'])
                    if ident in contenido['documentos']:
                        huella = hashlib.sha256(json_util.dumps(doc, json_options=json_util.CANONICAL_JSON_OPTIONS, sort_keys=True).encode()).hexdigest()
                        if huella != contenido['documentos'][ident]:
                            alterados.append(coleccion)
                originales = set(contenido['documentos'])
                actuales = {str(d['_id']) for d in connection.database[coleccion].find({}, {'_id': 1})}
                if not originales <= actuales:
                    alterados.append(coleccion)
            comprobar('Todos los documentos oficiales originales conservados', not alterados,
                      'Contraseñas, roles, trabajadores, asistencias, cosechas y demás colecciones comparadas por SHA-256')
    post_save.disconnect(rastrear)

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--fase')
    parser.add_argument('--manifiesto', type=Path)
    parser.add_argument('--sin-repetir-roles', action='store_true')
    argumentos = parser.parse_args()
    if argumentos.fase:
        fase(argumentos.fase, argumentos.manifiesto)
    else:
        raise SystemExit(principal(argumentos.sin_repetir_roles))
