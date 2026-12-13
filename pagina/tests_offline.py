import json
from pathlib import Path
from uuid import uuid4

from django.contrib.auth.models import Group, User
from django.contrib.staticfiles import finders
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Asistencia, Cosecha, OperacionOffline, Planilla, Trabajador
from .roles import ADMINISTRADOR, COSECHERO, PLANILLERO, RECURSOS_HUMANOS, SUPERVISOR, asignar_rol


class OfflineTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.raiz = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.usuarios = {}
        for rol, nombre in (
            (ADMINISTRADOR, '10101010-4'), (COSECHERO, '12345678-5'),
            (PLANILLERO, '99999999-9'), (RECURSOS_HUMANOS, 'rrhh'), (SUPERVISOR, 'supervisor'),
        ):
            usuario = User.objects.create_user(nombre)
            asignar_rol(usuario, rol, actor=cls.raiz)
            cls.usuarios[rol] = usuario
        cls.trabajador = Trabajador.objects.create(
            rut='12345678-5', primer_nombre='Ana', primer_apellido='Pérez',
            usuario=cls.usuarios[COSECHERO], supervisor=cls.usuarios[SUPERVISOR],
            rol_laboral=Trabajador.RolLaboral.COSECHADOR, huerto_asignado='Norte',
        )
        cls.otro = Trabajador.objects.create(rut='11111111-1', primer_nombre='Persona', primer_apellido='Ajena')
        Trabajador.objects.create(rut='99999999-9', primer_nombre='Planillera', primer_apellido='Prueba',
                                  rol_laboral=Trabajador.RolLaboral.PLANILLERO,
                                  huerto_asignado='Norte', usuario=None)
        cls.trabajador.planillera = cls.usuarios[PLANILLERO]
        cls.trabajador.save(update_fields=('planillera',))
        cls.planilla = Planilla.objects.create(cuartel='Norte', huerto='Norte', creada_por=cls.usuarios[PLANILLERO])
        cls.planilla.trabajadores.add(cls.trabajador)
        cls.asistencia = Asistencia.objects.create(trabajador=cls.trabajador, entrada='08:00', registrada_por=cls.raiz)
        cls.cosecha = Cosecha.objects.create(
            trabajador=cls.trabajador, planilla=cls.planilla, cajas=5,
            registrada_por=cls.usuarios[PLANILLERO], actualizada_por=cls.usuarios[PLANILLERO],
        )

    def entrar(self, rol=ADMINISTRADOR):
        self.client.force_login(self.usuarios[rol])

    def datos_trabajador(self, **extras):
        datos = {'rut': '6-K', 'primer_nombre': 'Nueva', 'primer_apellido': 'Persona', 'telefono': '912345678',
                 'rol_laboral': 'cosechador', 'fecha_ingreso': timezone.localdate().isoformat(), 'activo': True}
        datos.update(extras)
        return datos

    def cosecha_datos(self, **extras):
        datos = {'trabajador': self.trabajador.pk, 'planilla': self.planilla.pk, 'cajas': 12, 'bins': 0, 'kilos': '3.50'}
        datos.update(extras)
        return datos

    def enviar(self, modulo, datos, identificador=None, cliente=None):
        return (cliente or self.client).post(reverse('sincronizar_offline'),
            data=json.dumps({'id': str(identificador or uuid4()), 'modulo': modulo, 'datos': datos}), content_type='application/json')

    def test_documento_publico_es_identico_con_sesion_y_sin_sesion(self):
        anonimo = self.client.get(reverse('aplicacion_offline'))
        self.entrar()
        autenticado = self.client.get(reverse('aplicacion_offline'))
        self.assertEqual(anonimo.content, autenticado.content)
        self.assertNotContains(autenticado, '10101010-4')
        self.assertNotContains(autenticado, 'csrfmiddlewaretoken')
        self.assertNotIn('csrftoken', autenticado.cookies)
        self.assertContains(autenticado, 'Guardar en el dispositivo')

    def test_manifiesto_iconos_y_worker_estan_disponibles_sin_login(self):
        respuesta = self.client.get(reverse('manifiesto_offline'))
        self.assertEqual(respuesta['Content-Type'], 'application/manifest+json')
        datos = respuesta.json()
        self.assertEqual(datos['start_url'], '/sin-conexion/')
        for tamano in (192, 512):
            ruta = finders.find(f'cartelera/img/icono-{tamano}.png')
            self.assertTrue(Path(ruta).read_bytes().startswith(b'\x89PNG'))
        respuesta = self.client.get(reverse('service_worker'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Service-Worker-Allowed'], '/')
        self.assertIn('no-store', respuesta['Cache-Control'])
        self.assertNotContains(respuesta, '/api/offline/descargar/')
        self.assertNotContains(respuesta, '/gestion/trabajadores/')
        self.assertContains(respuesta, 'request.method !==')

    def test_api_exige_sesion_y_no_se_cachea(self):
        for respuesta in (self.client.get(reverse('descargar_offline')), self.enviar('trabajadores', self.datos_trabajador())):
            self.assertEqual(respuesta.status_code, 401)
            self.assertIn('no-store', respuesta['Cache-Control'])
        self.assertEqual(OperacionOffline.objects.count(), 0)

    def test_descarga_respeta_ambito_y_permisos_por_rol(self):
        for rol in (ADMINISTRADOR, SUPERVISOR, COSECHERO, PLANILLERO, RECURSOS_HUMANOS):
            self.entrar(rol)
            respuesta = self.client.get(reverse('descargar_offline'))
            self.assertEqual(respuesta.status_code, 200)
            self.assertIn('no-store', respuesta['Cache-Control'])
            datos = respuesta.json()
            self.assertEqual(datos['usuario']['id'], self.usuarios[rol].pk)
            if rol == SUPERVISOR:
                self.assertEqual([row['id'] for row in datos['registros']['trabajadores']], [self.trabajador.pk])
            if rol == COSECHERO:
                self.assertEqual(datos['registros']['trabajadores'], [])
                self.assertEqual([row['id'] for row in datos['registros']['asistencias']], [self.asistencia.pk])
                self.assertFalse(any(permiso['crear'] for permiso in datos['permisos'].values()))
            self.assertEqual(datos['asigna_rol'], rol == ADMINISTRADOR)
            for prohibido in ('password', 'is_staff', 'is_superuser', 'user_permissions'):
                self.assertNotIn(prohibido, respuesta.content.decode())

    def test_registro_y_reintento_no_duplican_trabajador_ni_historial(self):
        self.entrar()
        identificador = uuid4()
        primera = self.enviar('trabajadores', self.datos_trabajador(), identificador)
        segunda = self.enviar('trabajadores', self.datos_trabajador(), identificador)
        self.assertEqual(primera.status_code, 201, primera.content)
        self.assertEqual(segunda.status_code, 200)
        self.assertEqual(primera.json(), segunda.json())
        persona = Trabajador.objects.get(rut='6-K')
        self.assertEqual(persona.historial.count(), 1)
        self.assertEqual(OperacionOffline.objects.count(), 1)

    def test_mismo_identificador_con_datos_distintos_no_sobrescribe(self):
        self.entrar()
        identificador = uuid4()
        self.assertEqual(self.enviar('trabajadores', self.datos_trabajador(), identificador).status_code, 201)
        respuesta = self.enviar('trabajadores', self.datos_trabajador(primer_nombre='Alterada'), identificador)
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(Trabajador.objects.get(rut='6-K').primer_nombre, 'Nueva')

    def test_otra_cuenta_no_puede_reutilizar_comprobante(self):
        self.entrar()
        identificador = uuid4()
        self.enviar('trabajadores', self.datos_trabajador(), identificador)
        self.client.force_login(self.raiz)
        respuesta = self.enviar('trabajadores', self.datos_trabajador(), identificador)
        self.assertEqual(respuesta.status_code, 409)
        self.assertNotIn('registro', respuesta.json())

    def test_datos_invalidos_no_dejan_registro_ni_comprobante_y_se_pueden_corregir(self):
        self.entrar()
        identificador = uuid4()
        respuesta = self.enviar('trabajadores', self.datos_trabajador(rut='12345678-9'), identificador)
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('rut', respuesta.json()['campos'])
        self.assertFalse(OperacionOffline.objects.filter(pk=identificador).exists())
        self.assertEqual(self.enviar('trabajadores', self.datos_trabajador(), identificador).status_code, 201)

    def test_no_cambia_cuentas_claves_grupos_ni_permisos(self):
        self.entrar()
        antes = (list(User.objects.order_by('pk').values()), list(Group.permissions.through.objects.order_by('pk').values()), list(User.groups.through.objects.order_by('pk').values()))
        respuesta = self.enviar('trabajadores', self.datos_trabajador(rol_laboral='administrador'))
        self.assertEqual(respuesta.status_code, 201)
        despues = (list(User.objects.order_by('pk').values()), list(Group.permissions.through.objects.order_by('pk').values()), list(User.groups.through.objects.order_by('pk').values()))
        self.assertEqual(antes, despues)

    def test_rh_no_puede_asignar_rol_laboral(self):
        self.entrar(RECURSOS_HUMANOS)
        respuesta = self.enviar('trabajadores', self.datos_trabajador(rol_laboral='administrador'))
        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(Trabajador.objects.get(rut='6-K').rol_laboral, '')

    def test_no_puede_asignarse_rol_propio(self):
        self.entrar()
        respuesta = self.enviar('trabajadores', self.datos_trabajador(rut=self.usuarios[ADMINISTRADOR].username))
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(OperacionOffline.objects.count(), 0)

    def test_permisos_revocados_se_revalidan_al_sincronizar(self):
        self.entrar(PLANILLERO)
        self.client.get(reverse('descargar_offline'))
        asignar_rol(self.usuarios[PLANILLERO], COSECHERO, actor=self.raiz)
        self.assertEqual(self.enviar('cosechas', self.cosecha_datos()).status_code, 403)
        self.assertEqual(OperacionOffline.objects.count(), 0)

    def test_trabajador_no_puede_crear_por_api(self):
        self.entrar(COSECHERO)
        for modulo, datos in (('trabajadores', self.datos_trabajador()), ('asistencias', {'trabajador': self.trabajador.pk}), ('cosechas', self.cosecha_datos())):
            self.assertEqual(self.enviar(modulo, datos).status_code, 403)

    def test_referencias_de_trabajador_y_planilla_creados_sin_conexion(self):
        self.entrar()
        trabajador_id, planilla_id = uuid4(), uuid4()
        self.assertEqual(self.enviar('trabajadores', self.datos_trabajador(), trabajador_id).status_code, 201)
        self.assertEqual(self.enviar('planillas', {'fecha': timezone.localdate().isoformat(), 'cuartel': 'Sur'}, planilla_id).status_code, 201)
        respuesta = self.enviar('asistencias', {'trabajador': f'local:{trabajador_id}', 'fecha': timezone.localdate().isoformat(), 'estado': 'presente', 'entrada': '08:00'})
        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        respuesta = self.enviar('cosechas', self.cosecha_datos(trabajador=f'local:{trabajador_id}', planilla=f'local:{planilla_id}'))
        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        persona = Trabajador.objects.get(rut='6-K')
        self.assertEqual(persona.asistencias.count(), 1)
        self.assertEqual(persona.cosechas.get().planilla.cuartel, 'Sur')

    def test_referencia_de_otra_cuenta_o_aun_no_enviada_se_rechaza(self):
        self.entrar()
        identificador = uuid4()
        self.enviar('trabajadores', self.datos_trabajador(), identificador)
        self.client.force_login(self.raiz)
        for referencia in (identificador, uuid4(), 'malformada'):
            respuesta = self.enviar('cosechas', self.cosecha_datos(trabajador=f'local:{referencia}'))
            self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(OperacionOffline.objects.count(), 1)

    def test_planilla_cerrada_no_acepta_cosecha_pendiente(self):
        self.entrar(PLANILLERO)
        self.client.get(reverse('descargar_offline'))
        self.planilla.cerrada = True
        self.planilla.save()
        respuesta = self.enviar('cosechas', self.cosecha_datos())
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(Cosecha.objects.count(), 1)
        self.assertEqual(OperacionOffline.objects.count(), 0)

    def test_capachos_offline_revalida_trabajador_conserva_hora_y_es_idempotente(self):
        self.entrar(PLANILLERO)
        identificador = uuid4()
        registrada = timezone.now().replace(microsecond=0).isoformat()
        datos = {'trabajador': self.trabajador.pk, 'planilla': self.planilla.pk,
                 'cantidad': '3', 'kilos': '2.50', 'bins': '1', 'registrada_en': registrada}
        primera = self.enviar('capachos', datos, identificador)
        segunda = self.enviar('capachos', datos, identificador)
        self.assertEqual(primera.status_code, 201, primera.content)
        self.assertEqual(segunda.status_code, 200)
        self.assertEqual(primera.json(), segunda.json())
        entrega = self.trabajador.entregas_capachos.get()
        self.assertEqual(entrega.cantidad, 3)
        self.assertEqual(entrega.registrada_en.replace(microsecond=0), timezone.datetime.fromisoformat(registrada))
        self.assertEqual(self.trabajador.cosechas.order_by('-pk').first().kilos, 2.50)

    def test_capachos_offline_no_asocia_trabajador_no_autorizado(self):
        self.entrar(PLANILLERO)
        respuesta = self.enviar('capachos', {
            'trabajador': self.otro.pk, 'planilla': self.planilla.pk,
            'cantidad': '1', 'kilos': '0', 'bins': '0',
            'registrada_en': timezone.now().replace(microsecond=0).isoformat(),
        })
        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(OperacionOffline.objects.filter(modulo='capachos').exists())

    def test_asistencia_duplicada_no_se_sobrescribe(self):
        self.entrar()
        respuesta = self.enviar('asistencias', {'trabajador': self.trabajador.pk, 'fecha': timezone.localdate().isoformat(), 'estado': 'presente', 'entrada': '09:00'})
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(Asistencia.objects.count(), 1)
        self.assertEqual(OperacionOffline.objects.count(), 0)

    def test_formato_campos_no_permitidos_y_modulos_desconocidos(self):
        self.entrar()
        for modulo, datos in (('usuarios', {}), ('trabajadores', self.datos_trabajador(is_superuser=True)), ('trabajadores', {'rut': ['6-K']})):
            self.assertEqual(self.enviar(modulo, datos).status_code, 400)
        for cuerpo in ('[1, 2]', 'no-json', 'x' * 33000):
            self.assertEqual(self.client.post(reverse('sincronizar_offline'), cuerpo, content_type='application/json').status_code, 400)
        self.assertEqual(OperacionOffline.objects.count(), 0)

    def test_csrf_obligatorio_y_token_actual_permite_sincronizar(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.usuarios[ADMINISTRADOR])
        self.assertEqual(self.enviar('trabajadores', self.datos_trabajador(), cliente=cliente).status_code, 403)
        snapshot = cliente.get(reverse('descargar_offline')).json()
        respuesta = cliente.post(reverse('sincronizar_offline'),
            json.dumps({'id': str(uuid4()), 'modulo': 'trabajadores', 'datos': self.datos_trabajador()}),
            content_type='application/json', HTTP_X_CSRFTOKEN=snapshot['csrf'])
        self.assertEqual(respuesta.status_code, 201, respuesta.content)
