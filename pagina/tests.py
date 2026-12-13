import re

from django.contrib.auth.models import Group, User
from django.test import Client, SimpleTestCase, TestCase
from django.core.exceptions import ValidationError

from .roles import (
    ADMINISTRADOR, SUPERVISOR, SUPERVISOR_CAMPO, JEFE_CUADRILLA, TRABAJADOR,
    PLANILLERO, RECURSOS_HUMANOS, ENCARGADO_COSECHA, ENCARGADO_PRODUCCION,
    ENCARGADO_ASISTENCIA, ENCARGADO_BODEGA, OPERARIO_AGRICOLA, ROLES,
    asignar_rol, obtener_rol, sincronizar_roles,
)
from .rut import normalizar_rut


class RolesAgroTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superusuario = User.objects.create_superuser('superadmin', password='Prueba_7429')
        cls.usuarios = {}
        for indice, rol in enumerate(ROLES):
            rut = ('12345678-5', '11111111-1', '6-K', '14-0', '1-9',
                   '22222222-2', '33333333-3', '44444444-4', '55555555-5',
                   '66666666-6', '77777777-7', '88888888-8')[indice]
            usuario = User.objects.create_user(rut, password='Prueba_7429')
            asignar_rol(usuario, rol, actor=cls.superusuario)
            cls.usuarios[rol] = usuario
        cls.sin_rol = User.objects.create_user('sin_rol', password='Prueba_7429')

    def test_migracion_crea_roles_y_es_idempotente(self):
        sincronizar_roles()
        sincronizar_roles()
        self.assertEqual(Group.objects.filter(name__in=ROLES).count(), len(ROLES))
        administrador = User.objects.get(pk=self.usuarios[ADMINISTRADOR].pk)
        for modelo in ('user', 'group'):
            for accion in ('add', 'change', 'delete', 'view'):
                self.assertTrue(administrador.has_perm(f'auth.{accion}_{modelo}'))
        for rol in (JEFE_CUADRILLA, TRABAJADOR):
            self.assertFalse(self.usuarios[rol].has_perm('auth.change_user'))

    def test_paneles_exigen_login(self):
        for ruta in ('/administrador/', '/jefe-cuadrilla/', '/trabajador/'):
            with self.subTest(ruta=ruta):
                self.assertRedirects(self.client.get(ruta), f'/login/?next={ruta}')

    def test_inicio_publico_tiene_presentacion_y_acceso_al_login(self):
        respuesta = self.client.get('/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertTemplateUsed(respuesta, 'pagina/inicio.html')
        self.assertContains(respuesta, 'Bienvenido a AgroKODIT')
        self.assertContains(respuesta, 'Iniciar sesión')
        self.assertContains(respuesta, 'href="/login/"')
        self.assertNotContains(respuesta, 'href="/administrador/"')
        self.assertNotContains(respuesta, 'href="/jefe-cuadrilla/"')
        self.assertNotContains(respuesta, 'href="/trabajador/"')
        self.assertNotContains(respuesta, 'Cerrar Sesion')
        self.assertEqual(self.client.get('/login/').status_code, 200)

    def test_login_del_inicio_esta_oculto_y_envia_al_login_protegido_con_csrf(self):
        respuesta = self.client.get('/')
        self.assertContains(respuesta, '<dialog id="modal-login"')
        self.assertNotContains(respuesta, '<dialog open')
        self.assertTemplateUsed(respuesta, 'pagina/formulario_login.html')
        self.assertContains(respuesta, 'action="/login/" method="post"')
        self.assertContains(respuesta, 'name="csrfmiddlewaretoken"')
        self.assertContains(respuesta, 'name="username"')
        self.assertContains(respuesta, 'name="password"')
        self.assertContains(respuesta, '/static/cartelera/js/login.js')
        self.client.force_login(self.usuarios[TRABAJADOR])
        respuesta = self.client.get('/', follow=True)
        self.assertNotContains(respuesta, '<dialog')
        self.assertNotContains(respuesta, '/static/cartelera/js/login.js')

    def test_matriz_de_acceso_por_rol(self):
        for rol, usuario in self.usuarios.items():
            self.client.force_login(usuario)
            for ruta, permitidos in (
                ('/administrador/', (ADMINISTRADOR,)),
                ('/jefe-cuadrilla/', (JEFE_CUADRILLA,)),
                ('/trabajador/', (ADMINISTRADOR, TRABAJADOR)),
            ):
                with self.subTest(rol=rol, ruta=ruta):
                    self.assertEqual(self.client.get(ruta).status_code, 200 if rol in permitidos else 403)
            self.client.logout()

    def test_html_propio_y_funciones_de_cada_rol(self):
        casos = (
            (ADMINISTRADOR, '/administrador/', 'pagina/administrador.html', ('Usuarios y roles', 'Trabajadores', 'Asistencia', 'Cosechas', 'Planillas')),
            (JEFE_CUADRILLA, '/jefe-cuadrilla/', 'pagina/panel_jefe.html', ('Mi cuadrilla', 'Asistencia de trabajadores', 'Producción')),
            (TRABAJADOR, '/trabajador/', 'pagina/trabajador.html', ('Asistencia', 'Cosechas', 'Producción')),
            (PLANILLERO, '/planillero/', 'pagina/planillero.html', ('Cosechas', 'Planillas')),
            (RECURSOS_HUMANOS, '/recursos-humanos/', 'pagina/recursos_humanos.html', ('Trabajadores', 'Asistencia')),
        )
        for rol, ruta, plantilla, funciones in casos:
            with self.subTest(rol=rol):
                self.client.force_login(self.usuarios[rol])
                respuesta = self.client.get(ruta)
                self.assertTemplateUsed(respuesta, plantilla)
                for funcion in funciones:
                    self.assertContains(respuesta, funcion)
                self.assertContains(respuesta, '/static/cartelera/css/estilos.css')
                self.assertContains(respuesta, '/static/cartelera/js/roles.js')
                self.assertNotContains(respuesta, 'Próximamente')
                if rol != ADMINISTRADOR:
                    self.assertNotContains(respuesta, 'href="/admin/auth/user/"')

    def test_resumen_administrador_utiliza_cuentas_reales(self):
        self.client.force_login(self.usuarios[ADMINISTRADOR])
        respuesta = self.client.get('/administrador/')
        self.assertEqual(respuesta.context['total_usuarios'], User.objects.count())
        self.assertEqual(respuesta.context['usuarios_activos'], User.objects.filter(is_active=True).count())

    def test_navegacion_muestra_solo_accesos_del_rol(self):
        for rol, usuario in self.usuarios.items():
            self.client.force_login(usuario)
            respuesta = self.client.get('/', follow=True)
            self.assertEqual(respuesta.context['rol'], rol)
            self.assertContains(respuesta, 'AgroKODIT')
            if rol == TRABAJADOR:
                self.assertContains(respuesta, 'href="/gestion/cosechas/"')
                self.assertNotContains(respuesta, 'href="/jefe-cuadrilla/"')
                self.assertNotContains(respuesta, 'href="/administrador/"')
            if rol == JEFE_CUADRILLA:
                self.assertContains(respuesta, 'href="/gestion/trabajadores/"')
                self.assertNotContains(respuesta, 'href="/trabajador/"')
                self.assertNotContains(respuesta, 'href="/administrador/"')

    def enlaces_cabecera(self, respuesta):
        cabecera = re.search(
            r'<header class="cabecera-agrokodit">(.*?)</header>',
            respuesta.content.decode(), re.S,
        )
        self.assertIsNotNone(cabecera)
        return re.findall(r'<a href="([^"]+)"', cabecera.group(1))

    def test_menu_del_rol_es_consistente_entre_paginas(self):
        for rol, usuario in self.usuarios.items():
            with self.subTest(rol=rol):
                self.client.force_login(usuario)
                self.assertRedirects(self.client.get('/'), '/panel/', target_status_code=302)
                inicio = self.client.get('/', follow=True)
                self.assertContains(inicio, '<details class="nav-menu">')
                enlaces = self.enlaces_cabecera(inicio)
                self.assertNotIn('/#inicio', enlaces)
                self.assertNotIn('/#conoce-agrokodit', enlaces)
                self.assertIn('/normativa/', enlaces)
                rutas = ['/normativa/', '/panel/']
                rutas.extend(
                    enlace for enlace in enlaces if enlace.startswith('/gestion/')
                )
                for ruta in rutas:
                    respuesta = self.client.get(ruta, follow=True)
                    self.assertEqual(respuesta.status_code, 200)
                    self.assertEqual(self.enlaces_cabecera(respuesta), enlaces)
                    self.assertContains(respuesta, '<details class="nav-menu">')
                    html = respuesta.content.decode()
                    desplegable = re.search(r'<details class="nav-menu">(.*?)</details>', html, re.S)
                    enlaces_menu = re.findall(r'<a href="([^"]+)"', desplegable.group(1))
                    self.assertEqual(enlaces_menu[0], '/panel/')
                    self.assertEqual(enlaces_menu[-1], '/normativa/')
                    self.assertEqual(enlaces_menu.count('/normativa/'), 1)
                    self.assertEqual(enlaces_menu.count('/panel/'), 1)
                    self.assertNotIn('href="/panel/"', html.split('<details', 1)[0])
                    if rol == ADMINISTRADOR:
                        self.assertEqual(enlaces_menu, [
                            '/panel/', '/gestion/trabajadores/',
                            '/gestion/asistencias/', '/gestion/cosechas/',
                            '/gestion/planillas/', '/reportes/produccion/',
                            '/reportes/asistencia/', '/ganancias/empresa/', '/frutas/precios/', '/cosechas/historial/',
                            '/recepcion-producto/', '/bodega/', '/admin/auth/user/',
                            '/admin/password_change/', '/normativa/',
                        ])
                if rol != ADMINISTRADOR:
                    denegada = self.client.get('/administrador/')
                    self.assertEqual(denegada.status_code, 403)
                    self.assertEqual(self.enlaces_cabecera(denegada), enlaces)
                    self.assertNotIn('/admin/auth/user/', enlaces)

    def test_menu_publico_y_acceso_a_la_administracion(self):
        enlaces_publicos = self.enlaces_cabecera(self.client.get('/'))
        self.assertEqual(enlaces_publicos, [
            '/', '/#inicio', '/#conoce-agrokodit', '/normativa/', '/login/',
        ])
        for ruta in ('/normativa/', '/login/'):
            respuesta = self.client.get(ruta)
            self.assertEqual(self.enlaces_cabecera(respuesta), enlaces_publicos)
            self.assertNotContains(respuesta, '<details class="nav-menu">')
        respuesta = self.client.get('/admin/login/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertTemplateUsed(respuesta, 'admin/base_site.html')
        self.client.force_login(self.usuarios[ADMINISTRADOR])
        for ruta in ('/admin/', '/admin/auth/user/', '/admin/auth/group/', '/admin/password_change/'):
            respuesta = self.client.get(ruta)
            self.assertEqual(respuesta.status_code, 200)
            self.assertTemplateUsed(respuesta, 'admin/base_site.html')
            self.assertNotContains(respuesta, 'class="cabecera-agrokodit"')

    def test_cabecera_resalta_la_seccion_actual(self):
        self.client.force_login(self.usuarios[ADMINISTRADOR])
        for ruta, destino in (
            ('/normativa/', '/normativa/'),
            ('/administrador/', '/panel/'),
            ('/gestion/trabajadores/', '/gestion/trabajadores/'),
            ('/gestion/trabajadores/registrar/', '/gestion/trabajadores/'),
        ):
            with self.subTest(ruta=ruta):
                respuesta = self.client.get(ruta)
                self.assertContains(respuesta, (
                    f'href="{destino}" class="enlace-seccion seccion-activa" aria-current="page"'
                ))

    def test_cuentas_sin_rol_o_con_roles_incompatibles_no_acceden(self):
        for grupos in ((), (JEFE_CUADRILLA, TRABAJADOR)):
            self.sin_rol.groups.set(Group.objects.filter(name__in=grupos))
            self.client.force_login(self.sin_rol)
            self.assertEqual(obtener_rol(self.sin_rol), 'Sin rol')
            self.assertContains(self.client.get('/'), 'Contacta al administrador')
            for ruta in ('/administrador/', '/jefe-cuadrilla/', '/trabajador/'):
                self.assertEqual(self.client.get(ruta).status_code, 403)

    def test_superusuario_conserva_administracion_pero_no_panel_exclusivo(self):
        self.client.force_login(self.superusuario)
        for ruta in ('/administrador/', '/supervisor/', '/trabajador/', '/admin/auth/user/'):
            self.assertEqual(self.client.get(ruta).status_code, 200)
        self.assertEqual(self.client.get('/jefe-cuadrilla/').status_code, 403)

    def test_asignacion_reemplaza_rol_y_controla_acceso_al_admin(self):
        usuario = self.usuarios[TRABAJADOR]
        grupo_original = Group.objects.create(name='Grupo existente')
        usuario.groups.add(grupo_original)
        asignar_rol(usuario, ADMINISTRADOR, actor=self.superusuario)
        self.assertTrue(usuario.is_staff)
        self.assertFalse(usuario.is_superuser)
        self.client.force_login(usuario)
        self.assertEqual(self.client.get('/admin/auth/user/').status_code, 200)
        asignar_rol(usuario, JEFE_CUADRILLA, actor=self.superusuario)
        self.assertFalse(usuario.is_staff)
        self.assertEqual(list(usuario.groups.filter(name__in=ROLES).values_list('name', flat=True)), [JEFE_CUADRILLA])
        self.assertTrue(usuario.groups.filter(pk=grupo_original.pk).exists())
        self.assertEqual(self.client.get('/admin/auth/user/').status_code, 403)

    def test_accion_admin_asigna_rol_a_otro_usuario(self):
        self.client.force_login(self.usuarios[ADMINISTRADOR])
        respuesta = self.client.post('/admin/auth/user/', {
            'action': 'hacer_jefe', '_selected_action': [self.sin_rol.pk],
        })
        self.assertEqual(respuesta.status_code, 302)
        self.sin_rol.refresh_from_db()
        self.assertEqual(obtener_rol(self.sin_rol), JEFE_CUADRILLA)
        self.assertFalse(self.sin_rol.is_staff)

    def test_accion_no_permite_quitarse_acceso_ni_degradar_superusuario(self):
        administrador = self.usuarios[ADMINISTRADOR]
        self.client.force_login(administrador)
        self.client.post('/admin/auth/user/', {
            'action': 'hacer_trabajador', '_selected_action': [administrador.pk, self.superusuario.pk],
        })
        administrador.refresh_from_db()
        self.assertTrue(administrador.is_staff)
        self.assertEqual(obtener_rol(administrador), ADMINISTRADOR)
        self.assertEqual(obtener_rol(self.superusuario), ADMINISTRADOR)

    def test_trabajador_no_puede_asignar_roles_por_post(self):
        self.client.force_login(self.usuarios[TRABAJADOR])
        respuesta = self.client.post('/admin/auth/user/', {
            'action': 'hacer_administrador', '_selected_action': [self.sin_rol.pk],
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(obtener_rol(self.sin_rol), 'Sin rol')

    def test_rol_invalido_no_modifica_cuenta(self):
        with self.assertRaises(ValueError):
            asignar_rol(self.usuarios[TRABAJADOR], 'Otro rol', actor=self.superusuario)
        self.assertEqual(obtener_rol(self.usuarios[TRABAJADOR]), TRABAJADOR)
        with self.assertRaises(ValueError):
            asignar_rol(self.superusuario, TRABAJADOR, actor=self.superusuario)

    def test_login_logout_y_csrf(self):
        respuesta = self.client.post('/login/', {
            'username': self.usuarios[TRABAJADOR].username,
            'password': 'Prueba_7429', 'next': '/trabajador/',
        })
        self.assertRedirects(respuesta, '/trabajador/')
        self.assertRedirects(self.client.post('/logout/'), '/login/')
        self.assertEqual(Client(enforce_csrf_checks=True).post('/login/', {}).status_code, 403)

    def test_login_y_recarga_muestran_directamente_el_panel_de_cada_rol(self):
        destinos = {
            ADMINISTRADOR: ('/administrador/', 'pagina/administrador.html'),
            SUPERVISOR: ('/supervisor/', 'pagina/jefe_cuadrilla.html'),
            SUPERVISOR_CAMPO: ('/supervisor/', 'pagina/jefe_cuadrilla.html'),
            JEFE_CUADRILLA: ('/jefe-cuadrilla/', 'pagina/panel_jefe.html'),
            TRABAJADOR: ('/cosechero/', 'pagina/trabajador.html'),
            PLANILLERO: ('/planillero/', 'pagina/planillero.html'),
            RECURSOS_HUMANOS: ('/recursos-humanos/', 'pagina/recursos_humanos.html'),
            ENCARGADO_COSECHA: ('/panel/gestion/', 'pagina/panel_gestion.html'),
            ENCARGADO_PRODUCCION: ('/panel/gestion/', 'pagina/panel_gestion.html'),
            ENCARGADO_ASISTENCIA: ('/panel/gestion/', 'pagina/panel_gestion.html'),
            ENCARGADO_BODEGA: ('/panel/gestion/', 'pagina/panel_gestion.html'),
            OPERARIO_AGRICOLA: ('/trabajador/', 'pagina/trabajador.html'),
        }
        for rol, usuario in self.usuarios.items():
            for siguiente in (None, '/', '/?origen=login#inicio', 'http://testserver/', 'https://externo.example/'):
                with self.subTest(rol=rol, siguiente=siguiente):
                    self.client.logout()
                    datos = {'username': usuario.username, 'password': 'Prueba_7429'}
                    if siguiente is not None:
                        datos['next'] = siguiente
                    respuesta = self.client.post('/login/', datos, follow=True)
                    ruta, plantilla = destinos[rol]
                    self.assertEqual(respuesta.redirect_chain, [('/panel/', 302), (ruta, 302)])
                    self.assertTemplateUsed(respuesta, plantilla)
                    self.assertNotContains(respuesta, 'class="bienvenido"')
                    self.assertNotContains(respuesta, f'Hola, {usuario.username}')
                    self.assertTemplateUsed(self.client.get(ruta), plantilla)
                    self.assertTemplateUsed(self.client.get('/', follow=True), plantilla)
                    self.assertRedirects(self.client.get('/panel/'), ruta)

class ValidacionRutTests(SimpleTestCase):
    def test_normaliza_puntos_guion_ceros_iniciales_y_k(self):
        for valor, esperado in (
            ('12.345.678-5', '12345678-5'), ('12345678-5', '12345678-5'),
            ('123456785', '12345678-5'), (' 12.345.678-5 ', '12345678-5'),
            ('6-k', '6-K'), ('06-k', '6-K'), ('14-0', '14-0'),
        ):
            with self.subTest(valor=valor):
                self.assertEqual(normalizar_rut(valor), esperado)

    def test_rechaza_formatos_y_digitos_invalidos(self):
        for valor in ('', 'admin', '0-0', '00000000-0', '12345678-9', '12..345.678-5',
                      '123456789-2', '12.345.678-5<script>', '-12345678-5'):
            with self.subTest(valor=valor), self.assertRaises(ValidationError):
                normalizar_rut(valor)


class AccesoRutTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.trabajador = User.objects.create_user('12345678-5', password='Prueba_7429')
        asignar_rol(cls.trabajador, TRABAJADOR, actor=cls.admin)

    def test_ingreso_con_distintos_formatos_del_mismo_rut(self):
        for valor in ('12.345.678-5', '12345678-5', '123456785'):
            with self.subTest(valor=valor):
                respuesta = self.client.post('/login/', {
                    'username': valor, 'password': 'Prueba_7429', 'next': '/trabajador/',
                })
                self.assertRedirects(respuesta, '/trabajador/')
                self.client.logout()

    def test_mantiene_el_acceso_admin_por_ambos_formularios(self):
        for ruta, siguiente, destino, estado in (
            ('/login/', '/', '/panel/', 302),
            ('/admin/login/', '/admin/', '/admin/', 200),
        ):
            with self.subTest(ruta=ruta):
                respuesta = self.client.post(ruta, {
                    'username': 'admin', 'password': 'Prueba_7429', 'next': siguiente,
                })
                self.assertRedirects(respuesta, destino, target_status_code=estado)
                self.client.logout()

    def test_login_admin_normaliza_rut_y_mantiene_restriccion_de_staff(self):
        respuesta = self.client.post('/admin/login/', {
            'username': '12.345.678-5', 'password': 'Prueba_7429', 'next': '/admin/',
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        asignar_rol(self.trabajador, ADMINISTRADOR, actor=self.admin)
        respuesta = self.client.post('/admin/login/', {
            'username': '12.345.678-5', 'password': 'Prueba_7429', 'next': '/admin/',
        })
        self.assertRedirects(respuesta, '/admin/')

    def test_rut_invalido_y_clave_incorrecta_no_autentican(self):
        for rut, clave in (('12345678-9', 'Prueba_7429'), ('12345678-5', 'incorrecta')):
            respuesta = self.client.post('/login/', {'username': rut, 'password': clave})
            self.assertEqual(respuesta.status_code, 200)
            self.assertTrue(respuesta.context['form'].errors)
            self.assertNotIn('_auth_user_id', self.client.session)

    def test_formularios_de_ingreso_muestran_rut(self):
        for ruta in ('/', '/login/', '/admin/login/'):
            respuesta = self.client.get(ruta)
            self.assertContains(respuesta, 'RUT')
            self.assertContains(respuesta, '12345678-5')
            self.assertContains(respuesta, 'data-rut')
            self.assertContains(respuesta, '/static/cartelera/js/rut.js')

    def test_admin_crea_rut_canonico_y_evitar_duplicados(self):
        self.client.force_login(self.admin)
        datos = {'username': '11.111.111-1', 'password1': 'Prueba_7429', 'password2': 'Prueba_7429'}
        respuesta = self.client.post('/admin/auth/user/add/', datos)
        self.assertEqual(respuesta.status_code, 302)
        usuario = User.objects.get(username='11111111-1')
        self.assertTrue(usuario.check_password('Prueba_7429'))
        datos['username'] = '111111111'
        respuesta = self.client.post('/admin/auth/user/add/', datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context['adminform'].form.errors)
        self.assertEqual(User.objects.filter(username='11111111-1').count(), 1)

    def test_admin_rechaza_creacion_sin_rut_o_con_digito_invalido(self):
        self.client.force_login(self.admin)
        for valor in ('jose', '12345678-9'):
            respuesta = self.client.post('/admin/auth/user/add/', {
                'username': valor, 'password1': 'Prueba_7429', 'password2': 'Prueba_7429',
            })
            self.assertEqual(respuesta.status_code, 200)
            self.assertIn('username', respuesta.context['adminform'].form.errors)
            self.assertFalse(User.objects.filter(username=valor).exists())

    def test_admin_puede_guardar_su_cuenta_sin_cambiar_el_identificador(self):
        self.client.force_login(self.admin)
        clave_antes = self.admin.password
        respuesta = self.client.post(f'/admin/auth/user/{self.admin.pk}/change/', {
            'username': 'admin', 'password': clave_antes, 'is_active': 'on',
            'is_staff': 'on', 'is_superuser': 'on',
            'date_joined_0': self.admin.date_joined.strftime('%Y-%m-%d'),
            'date_joined_1': self.admin.date_joined.strftime('%H:%M:%S'),
            '_save': 'Guardar',
        })
        self.assertEqual(respuesta.status_code, 302)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.username, 'admin')
        self.assertEqual(self.admin.password, clave_antes)
