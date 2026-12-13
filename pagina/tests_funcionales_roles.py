from decimal import Decimal
import uuid
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import DatabaseError
from django.db.models import Sum
from django.test import TestCase, override_settings
from django.urls import reverse

from .cuentas_prueba import crear_cuentas, eliminar_cuentas
from .models import Asistencia, AuditoriaAccion, Cosecha, RecepcionBodega, Trabajador
from .pruebas_funcionales import probar_funciones


@override_settings(DEBUG=True, CUENTAS_PRUEBA_PERMITIDAS=True, ATLAS_DESHABILITADO=True,
                   ALLOWED_HOSTS=['testserver'], SINCRONIZAR_ASISTENCIAS_ATLAS=False)
class FuncionesRolesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_cuentas()

    def test_los_diez_perfiles_completan_funciones_y_pruebas_no_dejan_datos(self):
        antes = {modelo: modelo.objects.count() for modelo in (User, Trabajador, Cosecha, Asistencia, RecepcionBodega)}
        with patch('pagina.cuentas_prueba.es_base_demo', return_value=True):
            resultado = probar_funciones()
        self.assertTrue(resultado['correcto'], resultado)
        self.assertEqual(len(resultado['roles']), 10)
        self.assertEqual({modelo: modelo.objects.count() for modelo in antes}, antes)

    def test_bodega_solo_cargo_autorizado_o_admin_y_reintento_no_duplica(self):
        datos = {'solicitud': str(uuid.uuid4()), 'producto': 'Manzanas', 'ubicacion': 'Norte',
                 'kilos': '120', 'cajas': '6', 'observaciones': ''}
        for rut in ('11111111-1', '22222222-2', '33333333-3', '44444444-4', '55555555-5', '66666666-6', '77777777-7', '99999999-9'):
            self.client.force_login(User.objects.get(username=rut))
            self.assertEqual(self.client.get(reverse('bodega')).status_code, 403)
            self.assertEqual(self.client.post(reverse('bodega'), datos).status_code, 403)
        self.client.force_login(User.objects.get(username='88888888-8'))
        self.assertEqual(self.client.post(reverse('bodega'), datos).status_code, 302)
        self.assertEqual(self.client.post(reverse('bodega'), datos).status_code, 302)
        self.assertEqual(RecepcionBodega.objects.get().kilos, Decimal('120'))
        datos['kilos'] = '121'
        self.assertContains(self.client.post(reverse('bodega'), datos), 'La solicitud ya corresponde')
        self.assertEqual(RecepcionBodega.objects.count(), 1)
        datos['solicitud'], datos['kilos'] = str(uuid.uuid4()), '-5'
        respuesta = self.client.post(reverse('bodega'), datos)
        self.assertTrue(respuesta.context['formulario'].errors)
        self.assertEqual(RecepcionBodega.objects.count(), 1)
        self.client.force_login(User.objects.get(username='10101010-4'))
        self.assertContains(self.client.get(reverse('bodega')), 'Manzanas')

    def test_bodega_audita_peso_decimal_exacto_y_reintento_no_duplica(self):
        responsable = User.objects.get(username='88888888-8')
        self.client.force_login(responsable)
        datos = {'solicitud': str(uuid.uuid4()), 'producto': 'Manzanas', 'ubicacion': 'Norte',
                 'kilos': '12345678.90', 'cajas': '6', 'observaciones': 'Entrega parcial'}
        url = reverse('bodega')

        self.assertRedirects(self.client.post(url, datos), url, fetch_redirect_response=False)
        self.assertRedirects(self.client.post(url, datos), url, fetch_redirect_response=False)

        recepcion = RecepcionBodega.objects.get()
        self.assertEqual(str(recepcion.pk), datos['solicitud'])
        self.assertEqual(recepcion.kilos, Decimal('12345678.90'))
        self.assertEqual(recepcion.cajas, 6)
        self.assertEqual(recepcion.responsable, responsable)
        auditoria = AuditoriaAccion.objects.get(modulo='bodega', accion='registrar_entrada')
        self.assertEqual(auditoria.usuario, responsable)
        self.assertEqual(auditoria.registro_id, datos['solicitud'])
        self.assertEqual(auditoria.valores_nuevos, {
            'producto': 'Manzanas', 'ubicacion': 'Norte', 'kilos': '12345678.90',
            'cajas': 6, 'observaciones': 'Entrega parcial',
        })

    def test_bodega_revierte_recepcion_si_falla_auditoria_y_permite_reintento(self):
        responsable = User.objects.get(username='88888888-8')
        self.client.force_login(responsable)
        RecepcionBodega.objects.create(producto='Anterior', ubicacion='Sur', responsable=responsable,
                                      kilos=Decimal('10.20'), cajas=2)
        registros = list(RecepcionBodega.objects.values())
        auditorias = AuditoriaAccion.objects.count()
        datos = {'solicitud': str(uuid.uuid4()), 'producto': 'Manzanas', 'ubicacion': 'Norte',
                 'kilos': '1.23', 'cajas': '1', 'observaciones': ''}
        url = reverse('bodega')

        def fallar_auditoria(**campos):
            self.assertEqual(campos['registro_id'], datos['solicitud'])
            self.assertTrue(RecepcionBodega.objects.filter(pk=datos['solicitud']).exists())
            raise DatabaseError('Fallo de auditoría simulado')

        with patch('pagina.auditoria.AuditoriaAccion.objects.create', side_effect=fallar_auditoria) as crear:
            with self.assertLogs('pagina.auditoria', level='ERROR'):
                respuesta = self.client.post(url, datos)

        crear.assert_called_once()
        self.assertContains(respuesta, 'No se pudo confirmar el registro')
        self.assertEqual(list(RecepcionBodega.objects.values()), registros)
        self.assertEqual(respuesta.context['totales'], {'kilos': Decimal('10.20'), 'cajas': 2})
        self.assertEqual(AuditoriaAccion.objects.count(), auditorias)

        self.assertRedirects(self.client.post(url, datos), url, fetch_redirect_response=False)
        self.assertRedirects(self.client.post(url, datos), url, fetch_redirect_response=False)
        self.assertEqual(RecepcionBodega.objects.count(), 2)
        self.assertEqual(RecepcionBodega.objects.aggregate(kilos=Sum('kilos'), cajas=Sum('cajas')),
                         {'kilos': Decimal('11.43'), 'cajas': 3})
        self.assertEqual(AuditoriaAccion.objects.filter(modulo='bodega', registro_id=datos['solicitud']).count(), 1)

    def test_bodega_rechaza_reintento_con_diferencia_de_una_centesima(self):
        self.client.force_login(User.objects.get(username='88888888-8'))
        datos = {'solicitud': str(uuid.uuid4()), 'producto': 'Manzanas', 'ubicacion': 'Sur',
                 'kilos': '12345678.90', 'cajas': '2', 'observaciones': ''}
        url = reverse('bodega')
        self.assertRedirects(self.client.post(url, datos), url, fetch_redirect_response=False)
        registros = list(RecepcionBodega.objects.values())
        auditorias = list(AuditoriaAccion.objects.filter(modulo='bodega').values())

        respuesta = self.client.post(url, {**datos, 'kilos': '12345678.91'})

        self.assertContains(respuesta, 'La solicitud ya corresponde')
        self.assertEqual(list(RecepcionBodega.objects.values()), registros)
        self.assertEqual(list(AuditoriaAccion.objects.filter(modulo='bodega').values()), auditorias)

    def test_bodega_rechaza_ficha_inactiva(self):
        self.client.force_login(User.objects.get(username='88888888-8'))
        Trabajador.objects.filter(rut='88888888-8').update(activo=False)
        self.assertEqual(self.client.get(reverse('bodega')).status_code, 403)

    def test_eliminacion_protegida_si_hay_recepciones_que_deben_conservarse(self):
        from django.core.management.base import CommandError
        cuenta = User.objects.get(username='88888888-8')
        RecepcionBodega.objects.create(producto='Manzanas', ubicacion='Norte', kilos=1, responsable=cuenta)
        with self.assertRaises(CommandError):
            eliminar_cuentas()
        self.assertEqual(User.objects.count(), 10)
        self.assertEqual(Trabajador.objects.count(), 10)
