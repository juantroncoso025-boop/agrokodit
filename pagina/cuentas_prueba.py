"""Fixtures explícitas de desarrollo; nunca se usan en el inicio de sesión normal."""
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.sessions.models import Session
from django.core.management.base import CommandError
from django.db import connection
from django.db.models.deletion import ProtectedError
from django.test import Client
from django.urls import reverse

from .models import HistorialTrabajador, Trabajador
from .roles import (
    ADMINISTRADOR, COSECHERO, PLANILLERO, RECURSOS_HUMANOS, SUPERVISOR,
    JEFE_CUADRILLA, GERENCIA,
    ENCARGADO_ASISTENCIA, ENCARGADO_BODEGA, ENCARGADO_COSECHA,
    ENCARGADO_PRODUCCION, OPERARIO_AGRICOLA, PERMISOS_ROL, obtener_rol,
)
from .rut import normalizar_rut
from .acceso import puede_gestionar_bodega, puede_registrar_cosecha_qr
from .transacciones import transaction


MARCADOR = 'AgroKODIT cuentas de prueba aisladas v1'
AUDITORIA = 'Ficha ficticia de cuentas de prueba v1'
# cargo, etiqueta, RUT, contraseña ficticia indicada por el usuario, acceso
CUENTAS = (
    ('cosechador', 'Cosechador', '11111111-1', 'juan1111', COSECHERO),
    ('jefe_cuadrilla', 'Jefe de cuadrilla', '22222222-2', 'juan2222', SUPERVISOR),
    ('supervisor_campo', 'Supervisor de campo', '33333333-3', 'juan3333', SUPERVISOR),
    ('encargado_asistencia', 'Encargado de asistencia', '44444444-4', 'juan4444', ENCARGADO_ASISTENCIA),
    ('encargado_cosecha', 'Encargado de cosecha', '55555555-5', 'juan5555', ENCARGADO_COSECHA),
    ('encargado_produccion', 'Encargado de producción', '66666666-6', 'juan6666', ENCARGADO_PRODUCCION),
    ('planillero', 'Planillero', '77777777-7', 'juan7777', PLANILLERO),
    ('encargado_bodega', 'Encargado de bodega', '88888888-8', 'juan8888', ENCARGADO_BODEGA),
    ('operario_agricola', 'Operario agrícola', '99999999-9', 'juan9999', OPERARIO_AGRICOLA),
    ('administrador', 'Administrador de prueba', '10101010-4', 'juan1010', ADMINISTRADOR),
)
CUENTAS_SEIS = (
    ('cosechador', 'Cosechero', '12121212-9', 'demo_cosechero_121', COSECHERO),
    ('planillero', 'Planillero', '13131313-6', 'demo_planillero_131', PLANILLERO),
    ('encargado_asistencia', 'Recursos Humanos', '14141414-3', 'demo_rrhh_141', RECURSOS_HUMANOS),
    ('jefe_cuadrilla', 'Jefe de cuadrilla', '15151515-0', 'demo_jefe_151', JEFE_CUADRILLA),
    ('administrador', 'Administrador', '16161616-8', 'demo_admin_161', ADMINISTRADOR),
    ('', 'Gerencia', '17171717-5', 'demo_gerencia_171', GERENCIA),
)
PERFILES = {
    '11111111-1': ('Juan', 'Pablo', 'Pérez', 'Soto', 'juan.perez@example.com', '000000001'),
    '22222222-2': ('Diego', 'Andrés', 'Muñoz', 'Rojas', 'diego.munoz@example.com', '000000002'),
    '33333333-3': ('Camila', 'Fernanda', 'Torres', 'Díaz', 'camila.torres@example.com', '000000003'),
    '44444444-4': ('Valentina', 'Isabel', 'Morales', 'Vega', 'valentina.morales@example.com', '000000004'),
    '55555555-5': ('Matías', 'Felipe', 'Castillo', 'Reyes', 'matias.castillo@example.com', '000000005'),
    '66666666-6': ('Nicolás', 'Alejandro', 'Herrera', 'Silva', 'nicolas.herrera@example.com', '000000006'),
    '77777777-7': ('Catalina', 'Paz', 'Fuentes', 'López', 'catalina.fuentes@example.com', '000000007'),
    '88888888-8': ('Sebastián', 'Ignacio', 'González', 'Castro', 'sebastian.gonzalez@example.com', '000000008'),
    '99999999-9': ('Fernanda', 'Sofía', 'Navarro', 'Molina', 'fernanda.navarro@example.com', '000000009'),
    '10101010-4': ('Tomás', 'Eduardo', 'Ramírez', 'Campos', 'tomas.ramirez@example.com', '000000010'),
}
PERFILES_SEIS = {
    '12121212-9': ('Demo', 'Cosechero', 'Agro', 'KODIT', 'demo.cosechero@example.com', '000000012'),
    '13131313-6': ('Demo', 'Planillero', 'Agro', 'KODIT', 'demo.planillero@example.com', '000000013'),
    '14141414-3': ('Demo', 'RRHH', 'Agro', 'KODIT', 'demo.rrhh@example.com', '000000014'),
    '15151515-0': ('Demo', 'Jefe', 'Agro', 'KODIT', 'demo.jefe@example.com', '000000015'),
    '16161616-8': ('Demo', 'Administrador', 'Agro', 'KODIT', 'demo.admin@example.com', '000000016'),
    '17171717-5': ('Demo', 'Gerencia', 'Agro', 'KODIT', 'demo.gerencia@example.com', '000000017'),
}


def datos_perfil(rut):
    primero, segundo, paterno, materno, correo, telefono = {**PERFILES, **PERFILES_SEIS}[rut]
    return {'primer_nombre': primero, 'segundo_nombre': segundo, 'primer_apellido': paterno,
            'segundo_apellido': materno, 'email': correo, 'telefono': telefono}


def es_base_demo():
    if connection.vendor != 'sqlite' or getattr(settings, 'MONGODB_ACTIVO', False):
        return False
    ruta = Path(str(connection.settings_dict['NAME'])).resolve()
    esperada = (settings.BASE_DIR / 'pruebas' / 'cuentas_prueba.sqlite3').resolve()
    return ruta == esperada


def exigir_entorno_aislado():
    if not settings.DEBUG or not getattr(settings, 'CUENTAS_PRUEBA_PERMITIDAS', False) or not es_base_demo():
        raise CommandError('Este comando solo funciona en la base aislada de desarrollo. '
                           'Ejecuta con --settings=config.settings_demo; no se modificó la base actual.')
    if not getattr(settings, 'ATLAS_DESHABILITADO', False):
        raise CommandError('El entorno de prueba debe tener Atlas deshabilitado.')


def usuarios_propios(cuentas=CUENTAS):
    return get_user_model().objects.filter(username__in=[c[2] for c in cuentas], groups__name=MARCADOR).distinct()


def ficha_propia(usuario):
    return Trabajador.objects.filter(rut=usuario.username, historial__responsable=usuario,
                                    historial__descripcion=AUDITORIA).distinct().first()


@transaction.atomic
def crear_cuentas(cuentas=CUENTAS):
    User = get_user_model()
    existentes = {u.username: u for u in User.objects.filter(username__in=[c[2] for c in cuentas])}
    propias = {u.username: u for u in usuarios_propios(cuentas)}
    for _, _, rut, _, _ in cuentas:
        normalizar_rut(rut)
        ficha = Trabajador.objects.filter(rut=rut).first()
        if rut in existentes:
            if rut not in propias or ficha_propia(existentes[rut]) is None:
                raise CommandError(f'El RUT {rut} ya pertenece a una cuenta o ficha existente. No se sobrescribió nada.')
        elif ficha is not None:
            raise CommandError(f'Ya existe una ficha con RUT {rut}. No se modificó ni se asoció a otra cuenta.')
    grupos = {nombre: Group.objects.filter(name=nombre).first() for nombre in PERMISOS_ROL}
    if any(grupo is None for grupo in grupos.values()):
        raise CommandError('Primero aplica las migraciones en config.settings_demo para crear los roles existentes.')
    marcador, _ = Group.objects.get_or_create(name=MARCADOR)
    if marcador.permissions.exists():
        raise CommandError('El marcador de pruebas tiene permisos inesperados. No se modificó nada.')
    nuevos = 0
    usuarios = dict(existentes)
    for _, etiqueta, rut, clave, acceso in cuentas:
        if rut in existentes:
            continue
        primero, segundo, paterno, materno, correo, _ = {**PERFILES, **PERFILES_SEIS}[rut]
        usuario = User.objects.create_user(username=rut, password=clave, first_name=f'{primero} {segundo}',
                                           last_name=f'{paterno} {materno}', email=correo,
                                           is_staff=acceso == ADMINISTRADOR, is_superuser=False, is_active=True)
        usuario.groups.add(grupos[acceso], marcador)
        usuarios[rut] = usuario
        nuevos += 1
    supervisores = {'11111111-1': '22222222-2', '88888888-8': '33333333-3', '99999999-9': '33333333-3'}
    for cargo, etiqueta, rut, _, acceso in cuentas:
        if rut in existentes:
            continue
        usuario = usuarios[rut]
        ficha = Trabajador(rut=rut, **datos_perfil(rut),
                           rol_laboral=cargo,
                           usuario=usuario if acceso == COSECHERO else None,
                           supervisor=usuarios.get(supervisores.get(rut)))
        ficha.full_clean()
        ficha.save()
        HistorialTrabajador.objects.create(trabajador=ficha, responsable=usuario, descripcion=AUDITORIA,
                                          cambios={'origen': {'antes': '', 'despues': MARCADOR}})
    return nuevos


@transaction.atomic
def actualizar_datos_prueba():
    propias = {u.username: u for u in usuarios_propios()}
    fichas = {}
    for rut in (cuenta[2] for cuenta in CUENTAS):
        usuario = propias.get(rut)
        ficha = ficha_propia(usuario) if usuario is not None else None
        if ficha is None:
            raise CommandError(f'La cuenta o ficha {rut} no está marcada como propia de las pruebas. No se modificó nada.')
        fichas[rut] = ficha
    actualizadas = 0
    for rut, usuario in propias.items():
        ficha = fichas[rut]
        datos = datos_perfil(rut)
        cambios = {campo: {'antes': getattr(ficha, campo), 'despues': valor}
                   for campo, valor in datos.items() if getattr(ficha, campo) != valor}
        nombres_usuario = {
            'first_name': f"{datos['primer_nombre']} {datos['segundo_nombre']}",
            'last_name': f"{datos['primer_apellido']} {datos['segundo_apellido']}",
            'email': datos['email'],
        }
        campos_usuario = [campo for campo, valor in nombres_usuario.items() if getattr(usuario, campo) != valor]
        for campo in campos_usuario:
            setattr(usuario, campo, nombres_usuario[campo])
        if campos_usuario:
            usuario.save(update_fields=campos_usuario)
        if cambios:
            for campo in cambios:
                setattr(ficha, campo, datos[campo])
            ficha.full_clean()
            ficha.save(update_fields=list(cambios))
            HistorialTrabajador.objects.create(trabajador=ficha, responsable=usuario,
                descripcion='Datos ficticios de prueba actualizados', cambios=cambios)
        if campos_usuario or cambios:
            actualizadas += 1
    return actualizadas


def verificar_cuentas(cuentas=CUENTAS):
    propias = {u.username: u for u in usuarios_propios(cuentas)}
    paneles = {
        ADMINISTRADOR: 'panel_administrador', SUPERVISOR: 'panel_supervisor',
        JEFE_CUADRILLA: 'panel_jefe', GERENCIA: 'panel_gerencia',
        COSECHERO: 'panel_cosechero', PLANILLERO: 'panel_planillero',
        RECURSOS_HUMANOS: 'panel_recursos_humanos',
        ENCARGADO_ASISTENCIA: 'panel_gestion', ENCARGADO_COSECHA: 'panel_gestion',
        ENCARGADO_PRODUCCION: 'panel_gestion', ENCARGADO_BODEGA: 'panel_gestion',
        OPERARIO_AGRICOLA: 'panel_trabajador',
    }
    modulos = {'trabajadores': 'trabajador', 'asistencias': 'asistencia', 'cosechas': 'cosecha', 'planillas': 'planilla'}
    comprobadas = []
    for _, etiqueta, rut, clave, acceso in cuentas:
        usuario = propias.get(rut)
        if usuario is None or ficha_propia(usuario) is None:
            raise CommandError(f'Falta la cuenta o ficha de prueba {rut}. No se modificó ninguna cuenta existente.')
        if (not usuario.check_password(clave) or usuario.is_superuser or not usuario.is_active
                or usuario.is_staff != (acceso == ADMINISTRADOR) or obtener_rol(usuario) != acceso
                or usuario.get_all_permissions() != PERMISOS_ROL[acceso]):
            raise CommandError(f'La cuenta de prueba {rut} no conserva las credenciales o permisos esperados. No se sobrescribió.')
        cliente = Client(enforce_csrf_checks=True)
        try:
            cliente.get(reverse('login'))
            csrf = cliente.cookies.get(settings.CSRF_COOKIE_NAME)
            if csrf is None:
                raise CommandError('El formulario de inicio de sesión no entregó la protección CSRF.')
            respuesta = cliente.post(reverse('login'), {'username': rut, 'password': clave}, HTTP_X_CSRFTOKEN=csrf.value)
            if respuesta.status_code != 302 or respuesta.url != reverse('panel'):
                raise CommandError(f'No se pudo iniciar sesión con la cuenta {rut}.')
            respuesta = cliente.get(reverse('panel'))
            if respuesta.status_code != 302 or respuesta.url != reverse(paneles[acceso]):
                raise CommandError(f'El panel de {rut} no corresponde a su rol de acceso.')
            panel = cliente.get(respuesta.url)
            if panel.status_code != 200:
                raise CommandError(f'No se pudo abrir el panel de {rut}.')
            texto_panel = panel.content.decode()
            for nombre, permitido in (('escanear_cosecha_qr', puede_registrar_cosecha_qr(usuario)),
                                      ('bodega', puede_gestionar_bodega(usuario))):
                if cliente.get(reverse(nombre)).status_code != (200 if permitido else 403):
                    raise CommandError(f'Acceso inesperado para {rut} en {nombre}.')
                if (f'href="{reverse(nombre)}' in texto_panel) != permitido:
                    raise CommandError(f'El menú de {rut} no coincide con su permiso para {nombre}.')
            if acceso == ADMINISTRADOR or (acceso == GERENCIA and cuentas is CUENTAS_SEIS):
                # El control de esta cuenta privilegiada se realiza en el
                # panel propio y en cada permiso backend; no se exige que
                # todos los paneles de otros perfiles sean redirecciones.
                comprobadas.append((rut, etiqueta, acceso))
                cliente.logout()
                continue
            for modulo, modelo in modulos.items():
                for ruta, accion in (('lista_modulo', 'view'), ('crear_modulo', 'add')):
                    tiene_permiso = f'pagina.{accion}_{modelo}' in PERMISOS_ROL[acceso]
                    # Cosechero usa exclusivamente sus rutas personales. La
                    # Planillera sí puede consultar/registrar módulos de su
                    # padrón formal; el backend filtra el objeto autorizado.
                    acceso_restringido = acceso == COSECHERO
                    esperado = 200 if tiene_permiso and not acceso_restringido else 403
                    if cliente.get(reverse(ruta, args=[modulo])).status_code != esperado:
                        raise CommandError(f'Permiso inesperado para {rut} en {modulo}.')
            esperado = 200 if 'pagina.add_asistencia' in PERMISOS_ROL[acceso] else 403
            if cliente.get(reverse('escanear_qr')).status_code != esperado:
                raise CommandError(f'Permiso de escaneo inesperado para {rut}.')
            for otro_acceso, panel in paneles.items():
                alias_trabajador = (
                    acceso in (COSECHERO, OPERARIO_AGRICOLA)
                    and panel in ('panel_cosechero', 'panel_trabajador')
                )
                alias_planillero = acceso == PLANILLERO and panel in (
                    'panel_cosechero', 'panel_trabajador'
                )
                # El panel de Administrador no convierte las vistas de cada
                # perfil en rutas públicas; la compatibilidad histórica de
                # diez cuentas conserva la expectativa anterior sólo para su
                # verificador legado.
                permitido = (acceso == ADMINISTRADOR and cuentas is CUENTAS) or paneles[acceso] == panel or alias_trabajador or alias_planillero
                respuesta_panel = cliente.get(reverse(panel))
                redireccion_panel_planillero = alias_planillero
                esperado_panel = 302 if redireccion_panel_planillero else (200 if permitido else 403)
                if respuesta_panel.status_code != esperado_panel:
                    raise CommandError(
                        f'Acceso inesperado a un panel ajeno para {rut}: '
                        f'{panel} devolvió {respuesta_panel.status_code}, esperado {esperado_panel}.'
                    )
                if redireccion_panel_planillero and respuesta_panel.url != reverse('panel_planillero'):
                    raise CommandError(f'El acceso legado de trabajador no redirige al panel de planillera para {rut}.')
            salida = cliente.post(reverse('logout'), HTTP_X_CSRFTOKEN=cliente.cookies[settings.CSRF_COOKIE_NAME].value)
            if salida.status_code != 302 or '_auth_user_id' in cliente.session or cliente.get(reverse('panel')).status_code != 302:
                raise CommandError(f'No se pudo cerrar correctamente la sesión de {rut}.')
            comprobadas.append((rut, etiqueta, acceso))
        finally:
            cliente.logout()
    return comprobadas


@transaction.atomic
def eliminar_cuentas():
    usuarios = list(usuarios_propios())
    fichas = [ficha_propia(u) for u in usuarios]
    if any(ficha is None for ficha in fichas):
        raise CommandError('Falta la marca de origen de una ficha; se conserva todo para no borrar datos ajenos.')
    ids = [u.pk for u in usuarios]
    try:
        HistorialTrabajador.objects.filter(trabajador__in=fichas).delete()
        Trabajador.objects.filter(pk__in=[f.pk for f in fichas]).delete()
        get_user_model().objects.filter(pk__in=ids).delete()
    except ProtectedError:
        raise CommandError('Hay registros relacionados que deben conservarse. No se eliminó ninguna cuenta ni asistencia.') from None
    # Solo invalidar las sesiones de las cuentas que creó este comando.
    for sesion in Session.objects.all().iterator():
        if sesion.get_decoded().get('_auth_user_id') in {str(pk) for pk in ids}:
            sesion.delete()
    marcador = Group.objects.filter(name=MARCADOR).first()
    if marcador is not None and not marcador.user_set.exists() and not marcador.permissions.exists():
        marcador.delete()
    return len(ids)
