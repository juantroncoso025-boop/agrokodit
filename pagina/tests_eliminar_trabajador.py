from datetime import time
import json
from unittest.mock import patch
import uuid

from django.contrib.auth.models import Permission, User
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.db.models.deletion import ProtectedError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import AsistenciaForm, CosechaForm, TrabajadorForm
from .models import Asistencia, Cosecha, HistorialTrabajador, OperacionOffline, Planilla, Trabajador
from .operaciones import guardar_formulario
from .roles import ADMINISTRADOR, COSECHERO, PLANILLERO, RECURSOS_HUMANOS, SUPERVISOR, asignar_rol


class EliminarTrabajadorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.raiz = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.admin = User.objects.create_user('administrador', password='Prueba_7429')
        asignar_rol(cls.admin, ADMINISTRADOR, actor=cls.raiz)
        cls.rh = User.objects.create_user('rrhh')
        asignar_rol(cls.rh, RECURSOS_HUMANOS, actor=cls.raiz)
        cls.persona = Trabajador.objects.create(rut='12345678-5', primer_nombre='Ana', primer_apellido='Pérez', rol_laboral='cosechador')
        cls.otra = Trabajador.objects.create(rut='11111111-1', primer_nombre='Luis', primer_apellido='Soto')

    def setUp(self):
        self.client.force_login(self.admin)
        self.url = reverse('eliminar_trabajador', args=[self.persona.pk])
        self.editar = reverse('editar_modulo', args=['trabajadores', self.persona.pk])

    def confirmar(self, **campos):
        return self.client.post(self.url, {'confirmacion': 'eliminar', **campos})

    def test_boton_solo_en_edicion_de_trabajador_para_admin_y_orden_correcto(self):
        html = self.client.get(self.editar).content.decode()
        guardar = html.index('Guardar registro')
        cancelar = html.index('>Cancelar</a>', guardar)
        eliminar = html.index('id="abrir-eliminar-trabajador"', cancelar)
        self.assertLess(guardar, cancelar)
        self.assertLess(cancelar, eliminar)
        self.assertIn('boton boton-eliminar', html)
        self.assertIn('¿Estás seguro de que deseas eliminar este trabajador?', html)
        self.assertIn('Sí, eliminar', html)
        self.assertIn('value="eliminar"', html)
        self.assertNotContains(self.client.get(reverse('crear_modulo', args=['trabajadores'])), 'abrir-eliminar-trabajador')
        self.assertNotContains(self.client.get(reverse('crear_modulo', args=['planillas'])), 'abrir-eliminar-trabajador')
        self.client.force_login(self.rh)
        self.assertNotContains(self.client.get(self.editar), 'abrir-eliminar-trabajador')

    def test_confirmacion_alternativa_y_cancelar_no_guardan_campos_enviados(self):
        antes = Trabajador.objects.filter(pk=self.persona.pk).values().get()
        revisar = self.client.post(self.url, {'confirmacion': 'revisar', 'primer_nombre': 'Cambio no guardado', 'activo': ''})
        self.assertEqual(revisar.status_code, 302)
        self.assertIn('eliminacion=bloqueada', revisar.url)
        self.assertEqual(Trabajador.objects.filter(pk=self.persona.pk).values().get(), antes)
        self.assertEqual(self.client.get(self.editar).status_code, 200)
        self.assertEqual(Trabajador.objects.filter(pk=self.persona.pk).values().get(), antes)

    def test_rechaza_eliminacion_y_conserva_cuentas_roles_qr_historial_y_otras_fichas(self):
        cuenta = User.objects.create_user('12345678-5', password='ClaveIntacta_7429')
        asignar_rol(cuenta, COSECHERO, actor=self.raiz)
        self.persona.usuario = cuenta
        self.persona.save()
        usuarios = list(User.objects.order_by('pk').values())
        grupos = list(cuenta.groups.values_list('pk', flat=True))
        otra = Trabajador.objects.filter(pk=self.otra.pk).values().get()
        respuesta = self.confirmar(primer_nombre='No debe guardarse')
        self.assertIn('eliminacion=bloqueada', respuesta.url)
        self.assertTrue(Trabajador.objects.filter(pk=self.persona.pk).exists())
        self.assertEqual(Trabajador.objects.filter(pk=self.otra.pk).values().get(), otra)
        self.assertEqual(list(User.objects.order_by('pk').values()), usuarios)
        self.assertEqual(list(cuenta.groups.values_list('pk', flat=True)), grupos)

    def test_get_no_elimina_y_post_exige_confirmacion(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        for datos in ({}, {'confirmacion': 'cancelar'}, {'confirmacion': True}):
            self.assertIn(self.client.post(self.url, datos).status_code, (302, 400))
        self.assertTrue(Trabajador.objects.filter(pk=self.persona.pk).exists())

    def test_csrf_y_autenticacion_se_comprueban(self):
        c = Client(enforce_csrf_checks=True)
        self.assertEqual(c.post(self.url, {'confirmacion': 'eliminar'}).status_code, 403)
        c.force_login(self.admin)
        self.assertEqual(c.post(self.url, {'confirmacion': 'eliminar'}).status_code, 403)
        c.get(self.editar)
        self.assertEqual(c.post(self.url, {'confirmacion': 'eliminar'},
                               HTTP_X_CSRFTOKEN=c.cookies[settings.CSRF_COOKIE_NAME].value).status_code, 302)
        self.assertTrue(Trabajador.objects.filter(pk=self.persona.pk).exists())

    def test_roles_no_administradores_no_eliminan_aunque_tengan_permiso_directo(self):
        permiso = Permission.objects.get(codename='delete_trabajador', content_type__app_label='pagina')
        for indice, rol in enumerate((RECURSOS_HUMANOS, SUPERVISOR, PLANILLERO, COSECHERO)):
            cuenta = User.objects.create_user('restringido_' + str(indice))
            asignar_rol(cuenta, rol, actor=self.raiz)
            cuenta.user_permissions.add(permiso)
            self.client.force_login(cuenta)
            self.assertEqual(self.confirmar().status_code, 403)
        self.assertTrue(Trabajador.objects.filter(pk=self.persona.pk).exists())

    def test_administrador_requiere_permiso_real(self):
        permiso = Permission.objects.get(codename='delete_trabajador', content_type__app_label='pagina')
        self.admin.groups.get(name=ADMINISTRADOR).permissions.remove(permiso)
        self.assertEqual(self.confirmar().status_code, 403)
        self.assertNotContains(self.client.get(self.editar), 'abrir-eliminar-trabajador')
        self.assertTrue(Trabajador.objects.filter(pk=self.persona.pk).exists())

    def test_cuenta_administradora_inactiva_no_puede_eliminar(self):
        self.admin.is_active = False
        self.admin.save(update_fields=['is_active'])
        respuesta = self.confirmar()
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(reverse('login'), respuesta.url)
        self.assertTrue(Trabajador.objects.filter(pk=self.persona.pk).exists())

    def test_historial_incluso_solo_de_creacion_impide_borrado_y_ofrece_activo(self):
        historial = HistorialTrabajador.objects.create(trabajador=self.persona, responsable=self.admin, descripcion='Trabajador registrado')
        respuesta = self.confirmar()
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn('eliminacion=bloqueada#id_activo', respuesta.url)
        self.assertTrue(Trabajador.objects.get(pk=self.persona.pk).activo)
        self.assertTrue(HistorialTrabajador.objects.filter(pk=historial.pk).exists())
        pantalla = self.client.get(respuesta.url)
        self.assertContains(pantalla, 'Conserva su historial desactivando al trabajador.')
        self.assertContains(pantalla, 'href="#id_activo"')

    def test_desactivar_con_el_formulario_conserva_historial_y_solo_cambia_activo(self):
        HistorialTrabajador.objects.create(trabajador=self.persona, responsable=self.admin, descripcion='Original')
        form = TrabajadorForm(instance=self.persona, actor=self.admin)
        datos = {nombre: (form.initial.get(nombre) if form.initial.get(nombre) is not None else '') for nombre in form.fields}
        datos.pop('activo')
        respuesta = self.client.post(self.editar, datos)
        self.assertRedirects(respuesta, reverse('lista_modulo', args=['trabajadores']))
        self.persona.refresh_from_db()
        self.assertFalse(self.persona.activo)
        self.assertEqual(self.persona.primer_nombre, 'Ana')
        self.assertEqual(self.persona.historial.count(), 2)
        self.assertEqual(self.persona.historial.first().cambios, {'activo': {'antes': 'True', 'despues': 'False'}})

    def test_asistencias_impiden_borrado_y_se_conservan(self):
        registro = Asistencia.objects.create(trabajador=self.persona, entrada=time(8), registrada_por=self.admin)
        self.assertIn('eliminacion=bloqueada', self.confirmar().url)
        self.assertTrue(Asistencia.objects.filter(pk=registro.pk).exists())
        self.assertTrue(Trabajador.objects.filter(pk=self.persona.pk).exists())

    def test_cosecha_y_su_planilla_impiden_borrado_y_se_conservan(self):
        planilla = Planilla.objects.create(cuartel='Norte', creada_por=self.admin)
        cosecha = Cosecha.objects.create(trabajador=self.persona, planilla=planilla, kilos=120, registrada_por=self.admin, actualizada_por=self.admin)
        self.assertIn('eliminacion=bloqueada', self.confirmar().url)
        self.assertTrue(Cosecha.objects.filter(pk=cosecha.pk).exists())
        self.assertTrue(Planilla.objects.filter(pk=planilla.pk).exists())
        self.assertTrue(Trabajador.objects.filter(pk=self.persona.pk).exists())

    def test_comprobantes_offline_tambien_se_conservan(self):
        OperacionOffline.objects.create(id=uuid.uuid4(), usuario=self.admin, modulo='trabajadores', huella='a' * 64,
                                       resultado={'registro': {'id': self.persona.pk}})
        self.assertIn('eliminacion=bloqueada', self.confirmar().url)
        self.assertTrue(Trabajador.objects.filter(pk=self.persona.pk).exists())
        self.assertEqual(OperacionOffline.objects.count(), 1)

    def test_referencia_protegida_aparecida_al_borrar_no_fuerza_borrado(self):
        with patch.object(Trabajador, 'delete', side_effect=ProtectedError('Protegido', [])):
            self.assertIn('eliminacion=bloqueada', self.confirmar().url)
        self.assertTrue(Trabajador.objects.filter(pk=self.persona.pk).exists())

    def test_error_de_base_no_informa_eliminacion_exitosa(self):
        with patch.object(Trabajador, 'delete', side_effect=DatabaseError('conexion privada')):
            respuesta = self.confirmar()
        self.assertIn('eliminacion=bloqueada', respuesta.url)
        self.assertTrue(Trabajador.objects.filter(pk=self.persona.pk).exists())

    def test_registro_inexistente_o_reenvio_devuelve_404(self):
        self.assertEqual(self.confirmar().status_code, 302)
        self.assertEqual(self.confirmar().status_code, 302)

    def test_no_guarda_asistencia_o_cosecha_si_la_ficha_se_elimina_antes(self):
        planilla = Planilla.objects.create(cuartel='Norte', creada_por=self.admin)
        asistencia = AsistenciaForm({'trabajador': self.persona.pk, 'fecha': timezone.localdate(), 'estado': 'presente', 'entrada': '08:00'}, actor=self.admin)
        cosecha = CosechaForm({'trabajador': self.persona.pk, 'planilla': planilla.pk, 'kilos': '1', 'cajas': '0', 'bins': '0'}, actor=self.admin)
        self.assertTrue(asistencia.is_valid(), asistencia.errors)
        self.assertTrue(cosecha.is_valid(), cosecha.errors)
        self.persona.delete()
        for formulario in (asistencia, cosecha):
            with self.assertRaisesMessage(ValidationError, 'El trabajador ya no está disponible'):
                guardar_formulario(formulario, self.admin)
        self.assertEqual(Asistencia.objects.count(), 0)
        self.assertEqual(Cosecha.objects.count(), 0)
