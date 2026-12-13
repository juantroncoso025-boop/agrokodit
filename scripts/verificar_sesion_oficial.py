"""Verifica login y cookies contra Atlas sin crear cuentas ni cambiar permisos.

Usa las cuentas ficticias ya existentes y ambos logins reales de Django.
Solo produce los efectos normales del login (last_login y sesiones propias);
cierra las sesiones creadas. Nunca imprime credenciales, cookies ni registros.
"""
import hashlib
import json
import logging
import os
from pathlib import Path
import sys

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')


def ejecutar():
    import django
    django.setup()
    from django.conf import settings
    from django.contrib.auth import SESSION_KEY
    from django.contrib.auth.models import Group, User
    from django.contrib.sessions.models import Session
    from django.db import connection
    from django.test import Client, override_settings
    from django.urls import reverse
    from django.utils import timezone
    from pagina.acceso import registros_visibles
    from pagina.cuentas_prueba import CUENTAS
    from pagina.identificadores import publico
    from pagina.operaciones import MODULOS
    from pagina.roles import obtener_rol, puede

    assert connection.vendor == 'mongodb' and connection.settings_dict['NAME'] == 'agrokodit', 'Se requiere el Atlas oficial.'

    def huella_acceso():
        datos = {
            'usuarios': list(User.objects.order_by('pk').values(
                'pk', 'username', 'password', 'is_active', 'is_staff', 'is_superuser',
            )),
            'grupos': [(str(u.pk), list(u.groups.order_by('pk').values_list('pk', flat=True)),
                        list(u.user_permissions.order_by('pk').values_list('pk', flat=True)))
                       for u in User.objects.order_by('pk')],
            'permisos': [(str(g.pk), g.name, list(g.permissions.order_by('pk').values_list('pk', flat=True)))
                         for g in Group.objects.order_by('pk')],
        }
        return hashlib.sha256(json.dumps(datos, default=str, sort_keys=True).encode()).hexdigest()

    resultados = []
    propias = set()
    antes = huella_acceso()
    logging.getLogger('django.request').setLevel(logging.ERROR)
    with override_settings(ALLOWED_HOSTS=['testserver']):
        try:
            anonimo = Client(enforce_csrf_checks=True)
            assert anonimo.get(reverse('login')).status_code == 200
            assert anonimo.get(reverse('api_sesion')).status_code == 401
            resultados.append({'prueba': 'Visitante anónimo: login 200 y API protegida 401', 'ok': True})
            for cargo, _, rut, clave, rol in CUENTAS:
                print(f'Verificando {cargo}: formulario, JSON y cookies...', flush=True)
                usuario = User.objects.get(username=rut)
                assert obtener_rol(usuario) == rol
                for modo in ('formulario', 'json'):
                    cliente = Client(enforce_csrf_checks=True)
                    try:
                        cliente.get(reverse('login') if modo == 'formulario' else reverse('api_csrf'))
                        token = cliente.cookies[settings.CSRF_COOKIE_NAME].value
                        datos = {'username': rut, 'password': clave}
                        if modo == 'formulario':
                            respuesta = cliente.post(reverse('login'), {**datos, 'csrfmiddlewaretoken': token})
                            assert respuesta.status_code == 302
                        else:
                            respuesta = cliente.post(reverse('api_ingresar'), json.dumps(datos),
                                content_type='application/json', HTTP_X_CSRFTOKEN=token)
                            assert respuesta.status_code == 200
                        llave = cliente.cookies[settings.SESSION_COOKIE_NAME].value
                        propias.add(llave)
                        assert Session.objects.get(session_key=llave).get_decoded()[SESSION_KEY] == str(usuario.pk)
                        nuevo = Client(enforce_csrf_checks=True)
                        nuevo.cookies[settings.SESSION_COOKIE_NAME] = llave
                        sesion = nuevo.get(reverse('api_sesion'))
                        assert sesion.status_code == 200
                        perfil = sesion.json()
                        assert perfil['usuario']['id'] == publico(usuario.pk) and perfil['usuario']['rol'] == rol
                        for modulo, (modelo, _, _, _) in MODULOS.items():
                            permitido = puede(usuario, f'pagina.view_{modelo._meta.model_name}')
                            assert perfil['permisos'][modulo]['consultar'] == permitido
                            respuesta = nuevo.get(reverse('api_coleccion', args=[modulo]))
                            assert respuesta.status_code == (200 if permitido else 403)
                            if permitido:
                                visibles = registros_visibles(usuario, modelo)
                                assert respuesta.json()['total'] == visibles.count()
                                assert [fila['id'] for fila in respuesta.json()['resultados']] == [publico(o.pk) for o in visibles[:40]]
                        assert nuevo.post(reverse('api_salir'), HTTP_X_CSRFTOKEN=perfil['csrf']).status_code == 200
                        assert cliente.get(reverse('api_sesion')).status_code == 401
                        assert not Session.objects.filter(session_key=llave).exists()
                        resultados.append({'prueba': f'{cargo}: login {modo}, cookie persistida, sesión 200, datos autorizados y logout', 'ok': True})
                    finally:
                        # Solo claves emitidas por este login, nunca sesiones ajenas.
                        cookie = cliente.cookies.get(settings.SESSION_COOKIE_NAME)
                        if cookie and cookie.value:
                            propias.add(cookie.value)
        finally:
            Session.objects.filter(session_key__in=list(propias)).delete()
        assert huella_acceso() == antes, 'Cambió una cuenta, rol o permiso durante la comprobación.'
        assert not Session.objects.filter(session_key__in=list(propias)).exists()
    resultados.append({'prueba': 'Cuentas, contraseñas, roles y permisos conservados; sesiones de prueba cerradas', 'ok': True})
    informe = {'fecha': timezone.localtime().isoformat(), 'base': 'agrokodit', 'backend': connection.vendor,
               'correcto': True, 'comprobaciones': resultados,
               'limite': 'Prueba con middleware Django y cookies; no ejecuta un navegador ni reproduce su caché.',
               'efectos': 'Únicamente los efectos normales del login: last_login y sesiones propias, cerradas al terminar.'}
    ruta = RAIZ / 'pruebas' / 'verificacion_sesion_oficial.json'
    ruta.write_text(json.dumps(informe, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'OK: {len(resultados)} comprobaciones. Informe: pruebas/verificacion_sesion_oficial.json')


if __name__ == '__main__':
    try:
        ejecutar()
    except Exception as error:
        print(f'No se completó la verificación ({type(error).__name__}). No se imprime información privada.', file=sys.stderr)
        raise SystemExit(1) from None
