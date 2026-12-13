"""Pruebas HTTP con las cuentas locales; todas las operaciones se revierten."""
from decimal import Decimal
import json
import uuid

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import CommandError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from .cuentas_prueba import CUENTAS, exigir_entorno_aislado, verificar_cuentas
from .models import Asistencia, Cosecha, Planilla, RecepcionBodega, Trabajador, VariedadManzana
from .qr_asistencia import codigo_trabajador
from .transacciones import transaction


class RevertirPrueba(Exception):
    pass


def exigir(condicion, mensaje):
    if not condicion:
        raise AssertionError(mensaje)


def probar_funciones():
    exigir_entorno_aislado()
    verificadas = verificar_cuentas()
    filas = {rut: {'rol': etiqueta, 'rut': rut, 'inicio_sesion': 'OK', 'panel': 'OK',
                    'permisos': 'OK', 'cierre_sesion': 'OK', 'funciones': 'Sin ejecutar', 'detalle': ''}
             for rut, etiqueta, _ in verificadas}
    clientes = {}

    def cliente(rut):
        if rut not in clientes:
            clave = next(c[3] for c in CUENTAS if c[2] == rut)
            c = Client(enforce_csrf_checks=True)
            c.get(reverse('login'))
            r = c.post(reverse('login'), {'username': rut, 'password': clave},
                       HTTP_X_CSRFTOKEN=c.cookies[settings.CSRF_COOKIE_NAME].value)
            exigir(r.status_code == 302, 'Inicio de sesión rechazado.')
            clientes[rut] = c
        return clientes[rut]

    def enviar(rut, nombre, datos, args=(), metodo='post'):
        c = cliente(rut)
        return getattr(c, metodo)(reverse(nombre, args=args), json.dumps(datos), content_type='application/json',
                                 HTTP_X_CSRFTOKEN=c.cookies[settings.CSRF_COOKIE_NAME].value)

    def abrir(rut, nombre, args=(), filtros=None, estado=200):
        respuesta = cliente(rut).get(reverse(nombre, args=args), filtros or {})
        exigir(respuesta.status_code == estado, f'{nombre}: HTTP {respuesta.status_code}, se esperaba {estado}.')
        return respuesta

    def ejecutar(rut, funcion):
        try:
            funcion()
        except Exception as error:
            filas[rut]['funciones'] = 'FALLÓ'
            filas[rut]['detalle'] = str(error) if isinstance(error, AssertionError) else type(error).__name__
        else:
            filas[rut]['funciones'] = 'OK'

    try:
        with transaction.atomic():
            marca = 'Prueba funcional ' + uuid.uuid4().hex
            from scripts.verificar_cosechas_qr import rut_temporal
            rut_temporal_prueba = rut_temporal()
            while Trabajador.objects.filter(rut=rut_temporal_prueba).exists():
                rut_temporal_prueba = rut_temporal()
            supervisor = User.objects.get(username='33333333-3')
            alta = enviar('10101010-4', 'api_coleccion', {
                'rut': rut_temporal_prueba, 'primer_nombre': 'Trabajador', 'segundo_nombre': '',
                'primer_apellido': marca, 'segundo_apellido': '', 'rol_laboral': 'cosechador',
                'fecha_ingreso': timezone.localdate().isoformat(), 'activo': True, 'supervisor': str(supervisor.pk),
            }, ['trabajadores'])
            exigir(alta.status_code == 201, 'No se pudo registrar el trabajador temporal con el administrador.')
            temporal = Trabajador.objects.get(rut=rut_temporal_prueba)
            trabajador = Trabajador.objects.get(rut='11111111-1')
            alta_planilla = enviar('77777777-7', 'api_coleccion', {
                'fecha': timezone.localdate().isoformat(), 'cuartel': marca, 'observaciones': marca,
            }, ['planillas'])
            exigir(alta_planilla.status_code == 201, 'El planillero no pudo crear la planilla de prueba.')
            planilla = Planilla.objects.get(cuartel=marca)
            cosecha_id = None

            def produccion():
                nonlocal cosecha_id
                abrir('66666666-6', 'escanear_cosecha_qr')
                codigo = codigo_trabajador(trabajador)
                imagen = abrir('11111111-1', 'imagen_qr_trabajador', [trabajador.pk])
                exigir(b'<svg' in imagen.content, 'No se generó el QR personal.')
                identificacion = enviar('66666666-6', 'identificar_cosecha_qr', {'codigo': codigo})
                exigir(identificacion.status_code == 200, 'No se identificó al cosechador.')
                exigir(identificacion.json()['nombre'] == trabajador.nombre_completo, 'Identidad incorrecta.')
                datos = {'codigo': codigo, 'confirmacion': identificacion.json()['confirmacion'],
                         'solicitud': str(uuid.uuid4()), 'identidad_confirmada': True,
                         'cosecha': {'fecha': timezone.localdate().isoformat(), 'predio': marca,
                                     'huerto': 'Manzanos de prueba', 'cuartel': marca,
                                     'variedad': str(VariedadManzana.objects.get(clave='manzana gala').pk), 'kilos': '120', 'observaciones': marca}}
                respuesta = enviar('66666666-6', 'registrar_cosecha_qr', datos)
                exigir(respuesta.status_code == 200, 'No se registraron los 120 kg.')
                exigir(enviar('66666666-6', 'registrar_cosecha_qr', datos).json() == respuesta.json(), 'El reintento no devolvió el mismo registro.')
                cosecha = Cosecha.objects.get(trabajador=trabajador, planilla=planilla)
                exigir(cosecha.kilos == Decimal('120') and cosecha.historial.count() == 1, 'Kilos o auditoría incorrectos.')
                cosecha_id = cosecha.pk
                abrir('66666666-6', 'historial_cosechas', filtros={'desde': datos['cosecha']['fecha'], 'trabajador': str(trabajador.pk), 'cuartel': marca})
                exigir(enviar('66666666-6', 'identificar_cosecha_qr', {'codigo': 'QR falso'}).status_code == 400, 'Se aceptó un QR falso.')
                for campo in ('activo', 'qr_activo'):
                    Trabajador.objects.filter(pk=temporal.pk).update(**{campo: False})
                    exigir(enviar('66666666-6', 'identificar_cosecha_qr', {'codigo': codigo_trabajador(temporal)}).status_code == 400, 'Se aceptó un trabajador inactivo o QR revocado.')
                    Trabajador.objects.filter(pk=temporal.pk).update(**{campo: True})
                abrir('66666666-6', 'editar_modulo', ['cosechas', cosecha.pk], estado=403)

            ejecutar('66666666-6', produccion)

            def asistencia():
                abrir('44444444-4', 'escanear_qr')
                codigo = codigo_trabajador(temporal)
                identificacion = enviar('44444444-4', 'identificar_qr', {'codigo': codigo})
                exigir(identificacion.status_code == 200, 'No se identificó al trabajador en asistencia.')
                datos = {'codigo': codigo, 'confirmacion': identificacion.json()['confirmacion'], 'accion': 'entrada',
                         'solicitud': str(uuid.uuid4()), 'identidad_confirmada': True}
                exigir(enviar('44444444-4', 'registrar_qr', datos).status_code == 200, 'Entrada rechazada.')
                exigir(enviar('44444444-4', 'registrar_qr', datos).status_code == 200, 'No se pudo reintentar sin duplicar.')
                exigir(enviar('44444444-4', 'registrar_qr', {**datos, 'solicitud': str(uuid.uuid4())}).status_code == 409, 'Entrada duplicada aceptada.')
                exigir(enviar('44444444-4', 'registrar_qr', {**datos, 'accion': 'salida', 'solicitud': str(uuid.uuid4())}).status_code == 200, 'Salida rechazada.')
                registro = Asistencia.objects.get(trabajador=temporal)
                exigir(registro.salida is not None and registro.historial.count() == 2, 'La asistencia o su historial está incompleto.')
                abrir('44444444-4', 'historial_asistencia', [registro.pk])
                exigir(enviar('44444444-4', 'identificar_qr', {'codigo': 'falso'}).status_code == 400, 'QR inválido aceptado.')
                Trabajador.objects.filter(pk=temporal.pk).update(activo=False)
                exigir(enviar('44444444-4', 'identificar_qr', {'codigo': codigo}).status_code == 400, 'Trabajador inactivo aceptado.')
                Trabajador.objects.filter(pk=temporal.pk).update(activo=True)

            ejecutar('44444444-4', asistencia)

            def cosecha():
                respuesta = enviar('55555555-5', 'api_coleccion', {
                    'trabajador': str(temporal.pk), 'planilla': str(planilla.pk), 'kilos': '10', 'cajas': 0, 'bins': 0,
                    'fruta': 'Manzanas', 'huerto': 'Huerto supervisado', 'predio': marca, 'observaciones': marca,
                }, ['cosechas'])
                exigir(respuesta.status_code == 201, 'El encargado de cosecha no pudo guardar el registro.')
                registro = Cosecha.objects.get(trabajador=temporal, planilla=planilla)
                exigir(registro.kilos == Decimal('10'), 'Asociación o kilos incorrectos.')
                abrir('55555555-5', 'ficha_cosecha', [registro.pk])
                abrir('55555555-5', 'historial_cosechas', filtros={'trabajador': str(temporal.pk)})

            ejecutar('55555555-5', cosecha)

            def cosechador():
                exigir(cosecha_id is not None, 'No se preparó la cosecha de 120 kg.')
                abrir('11111111-1', 'ficha_trabajador', [trabajador.pk])
                contenido = abrir('11111111-1', 'historial_cosechas', filtros={'cuartel': marca}).content.decode()
                exigir('120' in contenido and trabajador.nombre_completo in contenido, 'Los 120 kg no aparecen en el historial del cosechador.')
                panel = abrir('11111111-1', 'panel_cosechero').content.decode()
                exigir('Kilos de hoy' in panel and 'Kilos acumulados' in panel, 'Faltan los totales personales.')
                abrir('11111111-1', 'lista_modulo', ['asistencias'])
                abrir('11111111-1', 'ficha_trabajador', [temporal.pk], estado=404)
                exigir(enviar('11111111-1', 'api_detalle', {'kilos': '999'}, ['cosechas', cosecha_id], 'patch').status_code == 403, 'El cosechador pudo cambiar kilos.')

            ejecutar('11111111-1', cosechador)

            def jefe():
                contenido = abrir('22222222-2', 'lista_modulo', ['trabajadores']).content.decode()
                exigir(trabajador.nombre_completo in contenido and temporal.nombre_completo not in contenido, 'Se mezclaron cuadrillas en la lista de trabajadores.')
                abrir('22222222-2', 'lista_modulo', ['asistencias'])
                contenido = abrir('22222222-2', 'historial_cosechas', filtros={'cuartel': marca}).content.decode()
                exigir('120' in contenido and temporal.nombre_completo not in contenido, 'Producción de otra cuadrilla expuesta.')
                abrir('22222222-2', 'ficha_trabajador', [temporal.pk], estado=404)

            ejecutar('22222222-2', jefe)

            def supervisor_campo():
                exigir(temporal.nombre_completo in abrir('33333333-3', 'lista_modulo', ['trabajadores']).content.decode(), 'No ve su equipo asignado.')
                abrir('33333333-3', 'lista_modulo', ['asistencias'])
                contenido = abrir('33333333-3', 'historial_cosechas', filtros={'huerto': 'Huerto supervisado', 'cuartel': marca}).content.decode()
                exigir(temporal.nombre_completo in contenido and trabajador.nombre_completo not in contenido, 'Filtro de huerto/cuartel o aislamiento incorrecto.')
                if cosecha_id is not None:
                    abrir('33333333-3', 'ficha_cosecha', [cosecha_id], estado=404)

            ejecutar('33333333-3', supervisor_campo)

            def planillero():
                abrir('77777777-7', 'lista_modulo', ['planillas'])
                abrir('77777777-7', 'editar_modulo', ['planillas', planilla.pk])
                abrir('77777777-7', 'lista_modulo', ['trabajadores'])
                ajena = Planilla.objects.create(cuartel=marca + ' ajena', creada_por=User.objects.get(username='55555555-5'))
                abrir('77777777-7', 'editar_modulo', ['planillas', ajena.pk], estado=403)

            ejecutar('77777777-7', planillero)

            def bodega():
                abrir('88888888-8', 'bodega')
                c = cliente('88888888-8')
                datos = {'solicitud': str(uuid.uuid4()), 'producto': 'Manzanas', 'ubicacion': marca,
                         'kilos': '120', 'cajas': '6', 'observaciones': marca}
                for _ in range(2):
                    respuesta = c.post(reverse('bodega'), datos, HTTP_X_CSRFTOKEN=c.cookies[settings.CSRF_COOKIE_NAME].value)
                    exigir(respuesta.status_code == 302, 'No se guardó la recepción de bodega.')
                exigir(RecepcionBodega.objects.filter(pk=uuid.UUID(datos['solicitud'])).count() == 1, 'Recepción duplicada.')
                exigir(marca in abrir('88888888-8', 'bodega').content.decode(), 'La recepción no aparece en bodega.')
                abrir('11111111-1', 'bodega', estado=403)
                abrir('99999999-9', 'bodega', estado=403)

            ejecutar('88888888-8', bodega)

            def operario():
                ficha = Trabajador.objects.get(rut='99999999-9')
                exigir('Información laboral' in abrir('99999999-9', 'ficha_trabajador', [ficha.pk]).content.decode(), 'Falta la información laboral propia.')
                abrir('99999999-9', 'lista_modulo', ['asistencias'])
                abrir('99999999-9', 'ficha_trabajador', [trabajador.pk], estado=404)
                abrir('99999999-9', 'escanear_qr', estado=403)
                abrir('99999999-9', 'escanear_cosecha_qr', estado=403)

            ejecutar('99999999-9', operario)

            def administrador():
                for modulo in ('trabajadores', 'asistencias', 'cosechas', 'planillas'):
                    abrir('10101010-4', 'lista_modulo', [modulo])
                exigir(cliente('10101010-4').get(reverse('admin:auth_user_changelist')).status_code == 200, 'No puede administrar usuarios.')
                exigir(enviar('10101010-4', 'api_detalle', {'telefono': '000000000'}, ['trabajadores', temporal.pk], 'patch').status_code == 200, 'No pudo editar el trabajador de prueba.')
                abrir('10101010-4', 'historial_trabajador', [temporal.pk])
                abrir('10101010-4', 'historial_cosechas')
                abrir('10101010-4', 'bodega')

            ejecutar('10101010-4', administrador)
            raise RevertirPrueba
    except RevertirPrueba:
        pass
    except Exception as error:
        for fila in filas.values():
            if fila['funciones'] == 'Sin ejecutar':
                fila['detalle'] = 'Preparación interrumpida: ' + (str(error) if isinstance(error, AssertionError) else type(error).__name__)
    return {'entorno': 'Cuentas locales aisladas; escrituras revertidas', 'fecha': timezone.localtime().isoformat(),
            'roles': [filas[rut] for rut, _, _ in verificadas],
            'correcto': all(fila['funciones'] == 'OK' for fila in filas.values())}
