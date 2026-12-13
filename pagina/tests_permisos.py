from datetime import datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Permission, User
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import CosechaForm, TrabajadorForm
from .models import Asistencia, Cosecha, Planilla, Trabajador
from .operaciones import guardar_formulario
from .roles import ADMINISTRADOR, COSECHERO, PLANILLERO, RECURSOS_HUMANOS, SUPERVISOR, asignar_rol, puede


class PermisosOperativosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.raiz = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.usuarios = {}
        for rol, nombre in (
            (ADMINISTRADOR, 'administrador_rol'), (SUPERVISOR, 'supervisor'),
            (COSECHERO, '12345678-5'), (PLANILLERO, 'planillero'), (RECURSOS_HUMANOS, 'rrhh'),
        ):
            usuario = User.objects.create_user(nombre, password='Prueba_7429')
            asignar_rol(usuario, rol, actor=cls.raiz)
            cls.usuarios[rol] = usuario
        cls.otro_supervisor = User.objects.create_user('otro_supervisor')
        asignar_rol(cls.otro_supervisor, SUPERVISOR, actor=cls.raiz)
        cls.otro_planillero = User.objects.create_user('otro_planillero')
        asignar_rol(cls.otro_planillero, PLANILLERO, actor=cls.raiz)
        cls.otro_cosechero = User.objects.create_user('11111111-1')
        asignar_rol(cls.otro_cosechero, COSECHERO, actor=cls.raiz)
        cls.trabajador = Trabajador.objects.create(
            rut='12345678-5', primer_nombre='Persona', primer_apellido='Propia',
            rol_laboral=Trabajador.RolLaboral.COSECHADOR,
            usuario=cls.usuarios[COSECHERO], supervisor=cls.usuarios[SUPERVISOR],
        )
        # La visibilidad de Planillera exige una asignación formal; no se
        # infiere desde la pertenencia histórica a una planilla.
        cls.trabajador.planillera = cls.usuarios[PLANILLERO]
        cls.trabajador.huerto_asignado = 'Huerto de prueba'
        cls.trabajador.save(update_fields=['planillera', 'huerto_asignado'])
        cls.otro_trabajador = Trabajador.objects.create(
            rut='11111111-1', primer_nombre='Persona', primer_apellido='Ajena',
            rol_laboral=Trabajador.RolLaboral.COSECHADOR,
            usuario=cls.otro_cosechero, supervisor=cls.otro_supervisor,
        )
        cls.planilla = Planilla.objects.create(cuartel='Manzano Norte', huerto='Huerto de prueba', creada_por=cls.usuarios[PLANILLERO])
        cls.otra_planilla = Planilla.objects.create(cuartel='Manzano Sur', huerto='Huerto ajeno', creada_por=cls.otro_planillero)
        # La cuenta de Planillera debe tener ficha laboral y ámbito formal;
        # una coincidencia de planilla por sí sola no autoriza trabajadores.
        cls.ficha_planillera = Trabajador.objects.create(
            rut='99999999-9', primer_nombre='Planillera', primer_apellido='Prueba',
            rol_laboral=Trabajador.RolLaboral.PLANILLERO, usuario=cls.usuarios[PLANILLERO],
            huerto_asignado='Huerto de prueba',
        )
        cls.cosecha = Cosecha.objects.create(
            trabajador=cls.trabajador, planilla=cls.planilla, cajas=10, bins=2, kilos=100,
            registrada_por=cls.usuarios[PLANILLERO], actualizada_por=cls.usuarios[PLANILLERO],
        )
        cls.otra_cosecha = Cosecha.objects.create(
            trabajador=cls.otro_trabajador, planilla=cls.otra_planilla, cajas=999, bins=9, kilos=999,
            registrada_por=cls.otro_planillero, actualizada_por=cls.otro_planillero,
        )
        cls.asistencia = Asistencia.objects.create(
            trabajador=cls.trabajador, entrada=time(8), salida=time(17), registrada_por=cls.usuarios[RECURSOS_HUMANOS],
        )
        cls.otra_asistencia = Asistencia.objects.create(
            trabajador=cls.otro_trabajador, entrada=time(8), salida=time(17), registrada_por=cls.usuarios[RECURSOS_HUMANOS],
        )

    def entrar(self, rol):
        self.client.force_login(self.usuarios[rol])

    def url(self, nombre, *args):
        return reverse(nombre, args=args)

    def datos_cosecha(self, **extras):
        datos = {'trabajador': self.trabajador.pk, 'planilla': self.planilla.pk, 'cajas': 12, 'bins': 1, 'kilos': '125.50'}
        datos.update(extras)
        return datos

    def test_cada_rol_es_enviado_a_su_panel(self):
        for rol, ruta in (
            (ADMINISTRADOR, '/administrador/'), (SUPERVISOR, '/supervisor/'),
            (COSECHERO, '/cosechero/'), (PLANILLERO, '/planillero/'), (RECURSOS_HUMANOS, '/recursos-humanos/'),
        ):
            with self.subTest(rol=rol):
                self.entrar(rol)
                self.assertRedirects(self.client.get('/panel/'), ruta)

    def test_login_sin_destino_envia_al_panel_del_rol(self):
        respuesta = self.client.post('/login/', {'username': '12345678-5', 'password': 'Prueba_7429'})
        self.assertRedirects(respuesta, '/panel/', target_status_code=302)

    def test_panel_planillero_enlaza_sus_planillas_y_explica_como_empezar(self):
        self.entrar(PLANILLERO)
        respuesta = self.client.get('/planillero/')
        self.assertContains(respuesta, 'Asistencia de trabajadores')
        self.assertContains(respuesta, self.url('asistencia_planilla', self.planilla.pk))
        self.assertNotContains(respuesta, self.url('asistencia_planilla', self.otra_planilla.pk))

        sin_planilla = User.objects.create_user('planillero_sin_planilla')
        asignar_rol(sin_planilla, PLANILLERO, actor=self.raiz)
        self.client.force_login(sin_planilla)
        respuesta = self.client.get('/planillero/')
        self.assertContains(respuesta, 'Aún no has creado planillas')
        self.assertContains(respuesta, self.url('crear_modulo', 'planillas'))

    def test_matriz_de_consulta_de_modulos_en_servidor(self):
        permitidos = {
            ADMINISTRADOR: {'trabajadores', 'asistencias', 'cosechas', 'planillas'},
            SUPERVISOR: {'trabajadores', 'asistencias', 'cosechas', 'planillas'},
            COSECHERO: set(),
            PLANILLERO: {'trabajadores', 'asistencias', 'cosechas', 'planillas'},
            RECURSOS_HUMANOS: {'trabajadores', 'asistencias'},
        }
        for rol, modulos in permitidos.items():
            self.entrar(rol)
            for modulo in ('trabajadores', 'asistencias', 'cosechas', 'planillas'):
                with self.subTest(rol=rol, modulo=modulo):
                    respuesta = self.client.get(self.url('lista_modulo', modulo))
                    self.assertEqual(respuesta.status_code, 200 if modulo in modulos else 403)

    def test_matriz_de_creacion_get_y_post_no_autorizados(self):
        permitidos = {
            ADMINISTRADOR: {'trabajadores', 'asistencias', 'cosechas', 'planillas'},
            SUPERVISOR: set(), COSECHERO: set(),
            PLANILLERO: {'cosechas', 'planillas'}, RECURSOS_HUMANOS: {'trabajadores', 'asistencias'},
        }
        for rol, modulos in permitidos.items():
            self.entrar(rol)
            for modulo in ('trabajadores', 'asistencias', 'cosechas', 'planillas'):
                ruta = self.url('crear_modulo', modulo)
                with self.subTest(rol=rol, modulo=modulo):
                    self.assertEqual(self.client.get(ruta).status_code, 200 if modulo in modulos else 403)
                    if modulo not in modulos:
                        self.assertEqual(self.client.post(ruta, {'is_superuser': True}).status_code, 403)

    def test_sin_login_se_protegen_registros_y_reportes(self):
        for ruta in (self.url('lista_modulo', 'cosechas'), self.url('crear_modulo', 'asistencias'), self.url('reporte', 'produccion')):
            self.assertEqual(self.client.get(ruta).status_code, 302)

    def test_cosechero_solo_ve_sus_registros(self):
        self.entrar(COSECHERO)
        panel = self.client.get('/cosechero/')
        self.assertContains(panel, 'Mi asistencia de hoy')
        self.assertContains(panel, 'Presente')
        # La matriz definitiva separa el panel personal de las listas
        # operativas; el acceso genérico se rechaza para evitar exposición.
        self.assertNotContains(panel, self.url('lista_modulo', 'asistencias'))
        for modulo in ('asistencias', 'cosechas'):
            respuesta = self.client.get(self.url('lista_modulo', modulo))
            if modulo == 'asistencias':
                self.assertEqual(respuesta.status_code, 403)
                continue
            self.assertEqual(respuesta.status_code, 403)
        for estado, etiqueta in (('ausente', 'Ausente'), ('atrasado', 'Atrasado')):
            self.asistencia.estado = estado
            self.asistencia.save(update_fields=['estado'])
            self.assertContains(self.client.get('/cosechero/'), etiqueta)
        self.assertEqual(self.client.get(self.url('editar_modulo', 'cosechas', self.cosecha.pk)).status_code, 403)
        self.assertEqual(self.client.post(self.url('editar_modulo', 'cosechas', self.otra_cosecha.pk), self.datos_cosecha()).status_code, 403)

    def test_supervisor_solo_ve_trabajadores_y_produccion_asignados(self):
        self.entrar(SUPERVISOR)
        for modulo in ('trabajadores', 'asistencias', 'cosechas', 'planillas'):
            respuesta = self.client.get(self.url('lista_modulo', modulo))
            self.assertEqual(respuesta.context['pagina'].paginator.count, 1)
        respuesta = self.client.get(self.url('lista_modulo', 'trabajadores'))
        self.assertContains(respuesta, 'Propia')
        self.assertNotContains(respuesta, 'Ajena')

    def test_supervisor_valida_solo_asistencia_asignada_y_solo_por_post(self):
        self.entrar(SUPERVISOR)
        propia = self.url('validar_asistencia', self.asistencia.pk)
        ajena = self.url('validar_asistencia', self.otra_asistencia.pk)
        self.assertEqual(self.client.get(propia).status_code, 405)
        self.assertEqual(self.client.post(ajena).status_code, 404)
        self.assertEqual(self.client.post(propia).status_code, 302)
        self.asistencia.refresh_from_db()
        self.otra_asistencia.refresh_from_db()
        self.assertTrue(self.asistencia.validada)
        self.assertEqual(self.asistencia.validada_por, self.usuarios[SUPERVISOR])
        self.assertFalse(self.otra_asistencia.validada)

    def test_solo_admin_y_supervisor_pueden_validar_asistencia(self):
        for rol in (COSECHERO, PLANILLERO, RECURSOS_HUMANOS):
            self.entrar(rol)
            self.assertEqual(self.client.post(self.url('validar_asistencia', self.asistencia.pk)).status_code, 403)

    def test_planillero_registra_produccion_y_no_puede_falsificar_responsable(self):
        self.entrar(PLANILLERO)
        respuesta = self.client.post(self.url('crear_modulo', 'cosechas'), self.datos_cosecha(
            registrada_por=self.otro_planillero.pk, actualizada_por=self.raiz.pk,
        ))
        self.assertEqual(respuesta.status_code, 302)
        nuevo = Cosecha.objects.latest('pk')
        self.assertEqual(nuevo.registrada_por, self.usuarios[PLANILLERO])
        self.assertEqual(nuevo.actualizada_por, self.usuarios[PLANILLERO])
        self.assertEqual(nuevo.kilos, Decimal('125.50'))

    def test_planillero_corrige_solo_registros_propios_abiertos(self):
        self.entrar(PLANILLERO)
        propia = self.url('editar_modulo', 'cosechas', self.cosecha.pk)
        ajena = self.url('editar_modulo', 'cosechas', self.otra_cosecha.pk)
        self.assertEqual(self.client.post(propia, self.datos_cosecha()).status_code, 302)
        self.assertEqual(self.client.get(ajena).status_code, 404)
        self.assertEqual(self.client.post(ajena, self.datos_cosecha()).status_code, 404)
        self.planilla.cerrada = True
        self.planilla.save()
        self.assertEqual(self.client.post(propia, self.datos_cosecha()).status_code, 403)
        with self.assertRaises(PermissionDenied):
            CosechaForm(actor=self.usuarios[PLANILLERO], instance=self.otra_cosecha)

    def test_planillero_no_edita_ni_cierra_planillas_ajenas(self):
        self.entrar(PLANILLERO)
        ajena = self.url('editar_modulo', 'planillas', self.otra_planilla.pk)
        # Ocultar objetos ajenos con 404 evita confirmar su existencia.
        self.assertEqual(self.client.post(ajena, {}).status_code, 404)
        respuesta = self.client.post(self.url('editar_modulo', 'planillas', self.planilla.pk), {
            'fecha': self.planilla.fecha.isoformat(), 'cuartel': 'Manzano Norte', 'cerrada': 'on',
        })
        self.assertEqual(respuesta.status_code, 302)
        self.planilla.refresh_from_db()
        self.assertFalse(self.planilla.cerrada)

    def test_se_revisa_el_cierre_de_planilla_nuevamente_antes_de_guardar(self):
        formulario = CosechaForm(data=self.datos_cosecha(), actor=self.usuarios[PLANILLERO])
        self.assertTrue(formulario.is_valid())
        self.planilla.cerrada = True
        self.planilla.save()
        cantidad = Cosecha.objects.count()
        with self.assertRaises(ValidationError):
            guardar_formulario(formulario, self.usuarios[PLANILLERO])
        self.assertEqual(Cosecha.objects.count(), cantidad)

    def test_rh_registra_trabajador_sin_crear_usuario_y_con_historial(self):
        self.entrar(RECURSOS_HUMANOS)
        antes = User.objects.count()
        respuesta = self.client.post(self.url('crear_modulo', 'trabajadores'), {
            'rut': '6-k', 'primer_nombre': 'Nueva', 'primer_apellido': 'Persona',
            'fecha_ingreso': timezone.localdate().isoformat(), 'activo': 'on',
        })
        self.assertEqual(respuesta.status_code, 302)
        persona = Trabajador.objects.get(rut='6-K')
        self.assertEqual(User.objects.count(), antes)
        self.assertEqual(persona.historial.count(), 1)
        self.assertEqual(persona.historial.first().responsable, self.usuarios[RECURSOS_HUMANOS])
        respuesta = self.client.get(self.url('historial_trabajador', persona.pk))
        self.assertContains(respuesta, 'Trabajador registrado')

    def test_rh_no_puede_asociar_trabajador_a_una_cuenta_de_otro_rol(self):
        self.entrar(RECURSOS_HUMANOS)
        respuesta = self.client.post(self.url('crear_modulo', 'trabajadores'), {
            'rut': '6-K', 'primer_nombre': 'Nueva', 'primer_apellido': 'Persona',
            'fecha_ingreso': timezone.localdate().isoformat(), 'usuario': self.usuarios[ADMINISTRADOR].pk,
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Trabajador.objects.filter(rut='6-K').exists())

    def test_modificar_asistencia_quita_validacion_anterior(self):
        self.asistencia.validada = True
        self.asistencia.validada_por = self.usuarios[SUPERVISOR]
        self.asistencia.save()
        self.entrar(RECURSOS_HUMANOS)
        respuesta = self.client.post(self.url('editar_modulo', 'asistencias', self.asistencia.pk), {
            'trabajador': self.trabajador.pk, 'fecha': self.asistencia.fecha.isoformat(),
            'estado': 'presente', 'entrada': '09:00', 'salida': '17:00', 'validada': 'on',
        })
        self.assertEqual(respuesta.status_code, 302)
        self.asistencia.refresh_from_db()
        self.assertFalse(self.asistencia.validada)
        self.assertIsNone(self.asistencia.validada_por)

    def test_registros_invalidos_no_se_guardan(self):
        self.entrar(PLANILLERO)
        antes = Cosecha.objects.count()
        for datos in (self.datos_cosecha(cajas=-1), self.datos_cosecha(cajas=0, bins=0, kilos=0)):
            self.assertEqual(self.client.post(self.url('crear_modulo', 'cosechas'), datos).status_code, 200)
        self.assertEqual(Cosecha.objects.count(), antes)
        self.entrar(RECURSOS_HUMANOS)
        respuesta = self.client.post(self.url('crear_modulo', 'asistencias'), {
            'trabajador': self.trabajador.pk, 'fecha': (timezone.localdate() + timedelta(days=1)).isoformat(),
            'estado': 'presente', 'entrada': '17:00', 'salida': '08:00',
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Asistencia.objects.count(), 2)

    def test_asistencia_y_planilla_duplicadas_muestran_error_de_formulario(self):
        self.entrar(RECURSOS_HUMANOS)
        respuesta = self.client.post(self.url('crear_modulo', 'asistencias'), {
            'trabajador': self.trabajador.pk, 'fecha': self.asistencia.fecha.isoformat(),
            'estado': 'presente', 'entrada': '08:00', 'salida': '17:00',
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context['formulario'].errors)
        self.assertEqual(Asistencia.objects.count(), 2)
        self.entrar(PLANILLERO)
        respuesta = self.client.post(self.url('crear_modulo', 'planillas'), {
            'fecha': self.planilla.fecha.isoformat(), 'cuartel': self.planilla.cuartel, 'huerto': self.planilla.huerto,
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context['formulario'].errors)
        self.assertEqual(Planilla.objects.count(), 2)

    def test_planillero_marca_asistencia_solo_a_trabajadores_de_su_planilla(self):
        self.entrar(PLANILLERO)
        self.assertContains(
            self.client.get(self.url('detalle_planilla', self.planilla.pk)),
            self.url('asistencia_planilla', self.planilla.pk),
        )
        pagina_asistencia = self.client.get(self.url('asistencia_planilla', self.planilla.pk))
        self.assertEqual(pagina_asistencia.status_code, 200)
        self.assertContains(pagina_asistencia, 'Propia')
        self.assertNotContains(pagina_asistencia, 'Ajena')
        for estado in ('presente', 'ausente', 'atrasado'):
            self.assertContains(pagina_asistencia, f'name="estado" value="{estado}"')

        self.asistencia.validada = True
        self.asistencia.validada_por = self.usuarios[SUPERVISOR]
        self.asistencia.save()
        marcar = self.url('marcar_asistencia_planilla', self.planilla.pk, self.trabajador.pk)
        hora_atraso = timezone.make_aware(datetime.combine(timezone.localdate(), time(9, 15)))
        with patch('pagina.planillas.timezone.localtime', return_value=hora_atraso):
            respuesta = self.client.post(marcar, {'estado': 'atrasado'})
        self.assertRedirects(respuesta, self.url('asistencia_planilla', self.planilla.pk))
        self.asistencia.refresh_from_db()
        self.assertEqual(self.asistencia.estado, 'atrasado')
        self.assertEqual(self.asistencia.entrada.isoformat(), '09:15:00')
        self.assertEqual(self.asistencia.horas_trabajadas, Decimal('7.75'))
        self.assertEqual(self.asistencia.actualizada_por, self.usuarios[PLANILLERO])
        self.assertFalse(self.asistencia.validada)
        self.assertIsNone(self.asistencia.validada_por)
        self.assertEqual(self.asistencia.historial.latest('pk').accion, 'planillero_marcar')

        nuevo_trabajador = Trabajador.objects.create(
            rut='55555555-5', primer_nombre='Nueva', primer_apellido='Persona',
        )
        self.planilla.trabajadores.add(nuevo_trabajador)
        hora_presente = timezone.make_aware(datetime.combine(timezone.localdate(), time(8, 0)))
        with patch('pagina.planillas.timezone.localtime', return_value=hora_presente):
            respuesta = self.client.post(
                self.url('marcar_asistencia_planilla', self.planilla.pk, nuevo_trabajador.pk),
                {'estado': 'presente'},
            )
        self.assertRedirects(respuesta, self.url('asistencia_planilla', self.planilla.pk))
        asistencia_nueva = Asistencia.objects.get(trabajador=nuevo_trabajador, fecha=self.planilla.fecha)
        self.assertEqual(asistencia_nueva.estado, 'presente')
        self.assertEqual(asistencia_nueva.registrada_por, self.usuarios[PLANILLERO])
        self.assertEqual(asistencia_nueva.entrada.isoformat(), '08:00:00')

        respuesta = self.client.post(marcar, {'estado': 'ausente', 'entrada': ''})
        self.assertRedirects(respuesta, self.url('asistencia_planilla', self.planilla.pk))
        self.asistencia.refresh_from_db()
        self.assertEqual(self.asistencia.estado, 'ausente')
        self.assertIsNone(self.asistencia.entrada)
        self.assertIsNone(self.asistencia.salida)

        respuesta = self.client.post(
            self.url('marcar_asistencia_planilla', self.planilla.pk, self.otro_trabajador.pk),
            {'estado': 'presente', 'entrada': '08:00'},
        )
        self.assertEqual(respuesta.status_code, 404)
        respuesta = self.client.post(
            self.url('marcar_asistencia_planilla', self.otra_planilla.pk, self.otro_trabajador.pk),
            {'estado': 'presente', 'entrada': '08:00'},
        )
        self.assertEqual(respuesta.status_code, 404)

    def test_reporte_de_asistencia_resume_atrasos_por_separado(self):
        self.asistencia.estado = 'atrasado'
        self.asistencia.save(update_fields=['estado'])
        self.entrar(RECURSOS_HUMANOS)
        respuesta = self.client.get(self.url('reporte', 'asistencia'))
        self.assertEqual(respuesta.status_code, 200)
        resumen = dict(respuesta.context['resumen'])
        self.assertEqual(resumen['Atrasos'], 1)

    def test_planillero_rechaza_estado_invalido_y_otros_roles_no_marcan(self):
        self.entrar(PLANILLERO)
        url = self.url('marcar_asistencia_planilla', self.planilla.pk, self.trabajador.pk)
        respuesta = self.client.post(url, {'estado': 'no_es_un_estado'})
        self.assertRedirects(respuesta, self.url('asistencia_planilla', self.planilla.pk))
        self.asistencia.refresh_from_db()
        self.assertEqual(self.asistencia.estado, 'presente')
        self.entrar(SUPERVISOR)
        self.assertEqual(self.client.post(url, {'estado': 'ausente'}).status_code, 403)

    def test_reporte_y_csv_respetan_datos_personales_y_asignaciones(self):
        self.entrar(COSECHERO)
        self.assertEqual(self.client.get(self.url('reporte', 'produccion')).status_code, 403)
        for rol in (SUPERVISOR,):
            self.entrar(rol)
            respuesta = self.client.get(self.url('reporte', 'produccion'))
            self.assertEqual(dict(respuesta.context['resumen'])['Cajas'], 10)
            self.assertEqual(respuesta.context['pagina'].paginator.count, 1)
            csv = self.client.get(self.url('reporte', 'produccion'), {'formato': 'csv'})
            self.assertContains(csv, 'Propia')
            self.assertNotContains(csv, 'Ajena')
            invalido = self.client.get(self.url('reporte', 'produccion'), {'trabajador': self.otro_trabajador.pk})
            self.assertEqual(invalido.status_code, 400)

    def test_matriz_de_reportes_y_descargas(self):
        for rol in self.usuarios:
            self.entrar(rol)
            for tipo, roles in (
                ('produccion', (ADMINISTRADOR, SUPERVISOR, PLANILLERO)),
                # Compatibilidad histórica de consulta; no añade un perfil
                # efectivo a la matriz definitiva de seis perfiles.
                ('asistencia', (ADMINISTRADOR, RECURSOS_HUMANOS, SUPERVISOR)),
            ):
                with self.subTest(rol=rol, tipo=tipo):
                    self.assertEqual(self.client.get(self.url('reporte', tipo), {'formato': 'csv'}).status_code, 200 if rol in roles else 403)

    def test_no_se_escalan_permisos_con_staff_o_permisos_directos(self):
        intruso = self.usuarios[RECURSOS_HUMANOS]
        intruso.is_staff = True
        intruso.save()
        intruso.user_permissions.add(*Permission.objects.filter(content_type__app_label='auth'))
        self.client.force_login(intruso)
        for ruta in ('/admin/auth/user/', '/admin/auth/group/', f'/admin/auth/user/{self.raiz.pk}/change/'):
            self.assertEqual(self.client.get(ruta).status_code, 403)
        with self.assertRaises(PermissionDenied):
            asignar_rol(self.otro_cosechero, ADMINISTRADOR, actor=intruso)
        self.assertFalse(puede(intruso, 'auth.change_user'))

    def test_nadie_asigna_roles_sin_actor_administrador(self):
        with self.assertRaises(PermissionDenied):
            asignar_rol(self.otro_cosechero, ADMINISTRADOR)
        for rol in (SUPERVISOR, COSECHERO, PLANILLERO, RECURSOS_HUMANOS):
            with self.subTest(rol=rol), self.assertRaises(PermissionDenied):
                asignar_rol(self.otro_cosechero, ADMINISTRADOR, actor=self.usuarios[rol])

    def test_roles_incompatibles_o_cuenta_inactiva_no_tienen_acceso(self):
        usuario = self.usuarios[PLANILLERO]
        usuario.groups.add(self.usuarios[SUPERVISOR].groups.get())
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(self.url('lista_modulo', 'cosechas')).status_code, 403)
        self.usuarios[COSECHERO].is_active = False
        self.usuarios[COSECHERO].save()
        self.assertFalse(puede(self.usuarios[COSECHERO], 'pagina.view_cosecha'))

    def test_formulario_protege_permisos_aunque_se_use_directamente(self):
        with self.assertRaises(PermissionDenied):
            TrabajadorForm(actor=self.usuarios[PLANILLERO])
        with self.assertRaises(PermissionDenied):
            CosechaForm(actor=self.usuarios[COSECHERO], instance=self.cosecha)

    def test_csrf_exigido_para_registrar_y_validar(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.usuarios[PLANILLERO])
        self.assertEqual(cliente.post(self.url('crear_modulo', 'cosechas'), self.datos_cosecha()).status_code, 403)
        self.assertEqual(cliente.post(
            self.url('marcar_asistencia_planilla', self.planilla.pk, self.trabajador.pk),
            {'estado': 'ausente'},
        ).status_code, 403)
        cliente.force_login(self.usuarios[SUPERVISOR])
        self.assertEqual(cliente.post(self.url('validar_asistencia', self.asistencia.pk)).status_code, 403)
