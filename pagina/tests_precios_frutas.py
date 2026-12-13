"""Pruebas HTTP de precios de producción y permisos, sin usar datos oficiales."""
import json
import uuid
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .cosechas import guardar_con_historial
from .models import AuditoriaAccion, Cosecha, HistorialPrecioFruta, Planilla, PrecioFruta, Trabajador, VariedadManzana
from .precios import guardar_precio
from .qr_asistencia import codigo_trabajador
from .roles import ADMINISTRADOR, COSECHERO, PLANILLERO, RECURSOS_HUMANOS, SUPERVISOR, asignar_rol


class PreciosFrutasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.usuarios = {}
        for indice, rol in enumerate((ADMINISTRADOR, COSECHERO, PLANILLERO, RECURSOS_HUMANOS, SUPERVISOR)):
            usuario = User.objects.create_user(f'usuario{indice}')
            asignar_rol(usuario, rol, actor=cls.admin)
            cls.usuarios[rol] = usuario
        cls.produccion = cls.usuarios[SUPERVISOR]
        Trabajador.objects.create(rut=cls.produccion.username, primer_nombre='Encargado', primer_apellido='Producción',
                                  rol_laboral='encargado_produccion')
        cls.persona = Trabajador.objects.create(rut='11111111-1', primer_nombre='Juan', primer_apellido='Pérez',
                                               usuario=cls.usuarios[COSECHERO], rol_laboral='cosechador')
        cls.planilla = Planilla.objects.create(cuartel='Norte', creada_por=cls.admin)
        # MongoDB no usa las transacciones de TestCase y vacía su base aislada
        # entre pruebas; reponer solo el catálogo sin precios en ese entorno.
        for nombre in ('Manzana Gala', 'Manzana Fuji', 'Manzana Granny Smith', 'Manzana Pink Lady', 'Manzana Red Delicious'):
            VariedadManzana.objects.get_or_create(clave=nombre.casefold(), defaults={'nombre': nombre})
        cls.gala = VariedadManzana.objects.get(clave='manzana gala')
        cls.fuji = VariedadManzana.objects.get(clave='manzana fuji')

    def configurar(self, valor='350'):
        self.client.force_login(self.usuarios[ADMINISTRADOR])
        respuesta = self.client.post(reverse('precios_frutas'), {'variedad': str(self.gala.pk), 'precio': valor})
        self.assertEqual(respuesta.status_code, 302, respuesta.content)
        return PrecioFruta.objects.get(variedad=self.gala)

    def registrar_qr(self, kilos='100', variedad=None):
        self.client.force_login(self.produccion)
        codigo = codigo_trabajador(self.persona)
        respuesta = self.client.post(reverse('identificar_cosecha_qr'), json.dumps({'codigo': codigo}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        solicitud = {'codigo': codigo, 'confirmacion': respuesta.json()['confirmacion'],
                     'solicitud': str(uuid.uuid4()), 'identidad_confirmada': True,
                     'cosecha': {'fecha': timezone.localdate().isoformat(), 'predio': 'Fundo prueba', 'huerto': 'Manzanos',
                                 'cuartel': self.planilla.cuartel, 'variedad': str((variedad or self.gala).pk),
                                 'kilos': kilos, 'observaciones': ''}}
        respuesta = self.client.post(reverse('registrar_cosecha_qr'), json.dumps(solicitud), content_type='application/json')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        return respuesta.json(), Cosecha.objects.order_by('-registrada_en').first()

    def test_catalogo_inicial_sin_precios_predeterminados(self):
        self.assertEqual(VariedadManzana.objects.count(), 5)
        self.assertEqual(PrecioFruta.objects.count(), 0)
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('precios_frutas'))
        self.assertContains(respuesta, 'Precio pendiente de configuración', count=5)
        self.assertContains(respuesta, 'Manzana Granny Smith')
        self.assertContains(respuesta, 'Guardar precio')

    def test_admin_crea_precio_con_responsable_fecha_y_historial(self):
        precio = self.configurar()
        self.assertEqual(precio.precio, Decimal('350'))
        self.assertEqual(precio.unidad_pago, 'kilos')
        self.assertEqual(precio.actualizada_por, self.usuarios[ADMINISTRADOR])
        self.assertIsNotNone(precio.actualizada_en)
        historial = precio.historial.get()
        self.assertIsNone(historial.precio_anterior)
        self.assertEqual(historial.precio_nuevo, Decimal('350'))
        self.assertEqual(historial.responsable, self.usuarios[ADMINISTRADOR])
        self.assertEqual(historial.accion, 'crear')
        self.assertContains(self.client.get(reverse('precios_frutas')), 'Editar precio')

    def test_precio_exitoso_genera_auditoria(self):
        self.configurar()
        self.assertTrue(AuditoriaAccion.objects.filter(
            accion='crear_precio', modulo='precios', registro_id=str(PrecioFruta.objects.get().pk),
        ).exists())

    def test_fallo_de_auditoria_revierte_precio_e_historial(self):
        with patch('pagina.auditoria.registrar_accion', side_effect=RuntimeError('detalle no debe exponerse')):
            with self.assertRaises(RuntimeError):
                guardar_precio(self.fuji, Decimal('400'), self.admin)
        self.assertFalse(PrecioFruta.objects.filter(variedad=self.fuji).exists())
        self.assertFalse(HistorialPrecioFruta.objects.filter(fruta=self.fuji.nombre).exists())
        self.assertFalse(AuditoriaAccion.objects.filter(modulo='precios').exists())

    def test_fallo_no_critico_se_registra_en_log_sin_detalle_sensible(self):
        from .auditoria import registrar_accion_segura
        with patch('pagina.auditoria.registrar_accion', side_effect=RuntimeError('secreto')):
            with self.assertLogs('pagina.auditoria', level='ERROR') as registros:
                self.assertIsNone(registrar_accion_segura(
                    self.admin, 'diagnostico', 'no_critico', obligatoria=False,
                ))
        self.assertIn('Fallo de auditoría', registros.output[0])
        self.assertNotIn('secreto', registros.output[0])

    def test_admin_edita_y_preserva_historial_completo(self):
        precio = self.configurar()
        respuesta = self.client.post(reverse('editar_precio_fruta', args=[precio.pk]),
                                     {'variedad': str(self.fuji.pk), 'precio': '400'})
        self.assertEqual(respuesta.status_code, 302, respuesta.content)
        precio.refresh_from_db()
        self.assertEqual(precio.variedad, self.gala)
        self.assertEqual(precio.precio, Decimal('400'))
        self.assertEqual(precio.historial.count(), 2)
        movimiento = precio.historial.first()
        self.assertEqual(movimiento.precio_anterior, Decimal('350'))
        self.assertEqual(movimiento.precio_nuevo, Decimal('400'))
        self.assertEqual(movimiento.accion, 'editar')
        self.assertContains(self.client.get(reverse('precios_frutas'), {'historial': str(precio.pk)}), 'Cambio de precio')

    def test_validacion_no_permite_negativos_vacios_ni_valores_invalidos(self):
        self.client.force_login(self.admin)
        for valor in ('-1', '', 'texto', 'NaN', 'Infinity', '1.001', '9999999999999'):
            self.assertEqual(self.client.post(reverse('precios_frutas'),
                             {'variedad': str(self.gala.pk), 'precio': valor}).status_code, 400)
        self.assertEqual(self.client.post(reverse('precios_frutas'), {'precio': '350'}).status_code, 400)
        self.assertFalse(PrecioFruta.objects.exists())
        self.assertFalse(HistorialPrecioFruta.objects.exists())
        # Un cero ingresado expresamente es distinto de un precio pendiente.
        precio = self.configurar('0')
        self.assertEqual(precio.precio, Decimal('0'))

    def test_agregar_variedad_sin_asignarle_precio_y_rechazar_duplicados(self):
        self.client.force_login(self.admin)
        url = reverse('agregar_variedad_manzana')
        self.assertEqual(self.client.post(url, {'nombre': 'Manzana Ambrosia'}).status_code, 302)
        variedad = VariedadManzana.objects.get(clave='manzana ambrosia')
        self.assertEqual(variedad.creada_por, self.admin)
        self.assertFalse(PrecioFruta.objects.filter(variedad=variedad).exists())
        self.assertEqual(self.client.post(url, {'nombre': '  MANZANA  AMBROSIA '}).status_code, 400)
        self.assertEqual(self.client.post(url, {'nombre': ''}).status_code, 400)

    def test_encargado_consulta_precio_actualizado_pero_no_puede_modificar(self):
        precio = self.configurar()
        guardar_precio(self.gala, Decimal('400'), self.admin)
        self.client.force_login(self.produccion)
        respuesta = self.client.get(reverse('precios_frutas'))
        self.assertContains(respuesta, '$ 400')
        self.assertNotContains(respuesta, 'Guardar precio')
        self.assertNotContains(respuesta, 'Editar precio')
        self.assertNotContains(respuesta, 'Historial de modificaciones')
        consulta = self.client.get(reverse('consultar_precio_fruta'), {'variedad': str(self.gala.pk), 'kilos': '100'})
        self.assertEqual(consulta.status_code, 200)
        self.assertEqual(Decimal(consulta.json()['valor_produccion']), Decimal('40000'))
        self.assertIn('no-store', consulta['Cache-Control'])
        self.assertEqual(self.client.post(reverse('precios_frutas'),
                         {'variedad': str(self.gala.pk), 'precio': '1'}).status_code, 403)
        self.assertEqual(self.client.post(reverse('editar_precio_fruta', args=[precio.pk]), {'precio': '1'}).status_code, 403)
        self.assertEqual(self.client.post(reverse('agregar_variedad_manzana'), {'nombre': 'Otra'}).status_code, 403)
        precio.refresh_from_db()
        self.assertEqual(precio.precio, Decimal('400'))

    def test_flujo_web_qr_350_por_100_kg_es_produccion_no_sueldo(self):
        self.configurar()
        resultado, cosecha = self.registrar_qr()
        self.assertEqual(cosecha.precio_kilo_produccion, Decimal('350'))
        self.assertEqual(cosecha.valor_produccion, Decimal('35000'))
        self.assertEqual(cosecha.variedad, self.gala)
        self.assertEqual(cosecha.fruta, self.gala.nombre)
        self.assertIsNone(cosecha.tarifa)
        self.assertIsNone(cosecha.ganancia)
        self.assertIsNotNone(cosecha.version_precio_id)
        self.assertEqual(Decimal(resultado['valor_produccion']), Decimal('35000'))
        self.assertEqual(resultado['valor_texto'], '$ 35.000')
        self.assertContains(self.client.get(reverse('ficha_cosecha', args=[cosecha.pk])), '$ 35.000')
        historial = self.client.get(reverse('historial_cosechas'))
        self.assertEqual(historial.context['total_valor_produccion'], Decimal('35000'))
        self.assertEqual(self.client.get(reverse('ganancias')).context['total_ganancias'], Decimal('0'))

    def test_nuevos_registros_precio_actual_historicos_precio_original(self):
        precio = self.configurar()
        _, anterior = self.registrar_qr()
        version_original = anterior.version_precio_id
        guardar_precio(self.gala, Decimal('400'), self.admin)
        _, nueva = self.registrar_qr()
        anterior.refresh_from_db()
        self.assertEqual(anterior.precio_kilo_produccion, Decimal('350'))
        self.assertEqual(anterior.valor_produccion, Decimal('35000'))
        self.assertEqual(anterior.version_precio_id, version_original)
        self.assertEqual(nueva.precio_kilo_produccion, Decimal('400'))
        self.assertEqual(nueva.valor_produccion, Decimal('40000'))
        self.assertNotEqual(nueva.version_precio_id, version_original)
        self.assertEqual(precio.historial.count(), 2)
        self.assertEqual(self.client.get(reverse('historial_cosechas')).context['total_valor_produccion'], Decimal('75000'))

    def test_sin_precio_muestra_pendiente_y_no_inventa_valor(self):
        self.client.force_login(self.produccion)
        consulta = self.client.get(reverse('consultar_precio_fruta'), {'variedad': str(self.fuji.pk), 'kilos': '100'})
        self.assertIsNone(consulta.json()['precio_kilo'])
        self.assertEqual(consulta.json()['valor_texto'], 'Precio pendiente de configuración')
        resultado, cosecha = self.registrar_qr(variedad=self.fuji)
        self.assertIsNone(cosecha.precio_kilo_produccion)
        self.assertIsNone(cosecha.valor_produccion)
        self.assertIsNone(cosecha.tarifa)
        self.assertEqual(resultado['valor_texto'], 'Precio pendiente de configuración')
        guardar_precio(self.fuji, Decimal('500'), self.admin)
        cosecha.refresh_from_db()
        self.assertIsNone(cosecha.valor_produccion)
        self.assertContains(self.client.get(reverse('ficha_cosecha', args=[cosecha.pk])), 'Precio pendiente de configuración')

    def test_usuarios_sin_autorizacion_no_cambian_ni_consultan_precios(self):
        precio = self.configurar()
        for rol in (COSECHERO, PLANILLERO, RECURSOS_HUMANOS):
            self.client.force_login(self.usuarios[rol])
            for nombre in ('precios_frutas', 'consultar_precio_fruta', 'agregar_variedad_manzana'):
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 403)
                self.assertEqual(self.client.post(reverse(nombre), {'precio': '1'}).status_code, 403 if nombre != 'consultar_precio_fruta' else 405)
        comun = User.objects.create_user('supervisor_comun')
        asignar_rol(comun, SUPERVISOR, actor=self.admin)
        self.client.force_login(comun)
        self.assertEqual(self.client.get(reverse('precios_frutas')).status_code, 403)
        precio.refresh_from_db()
        self.assertEqual(precio.precio, Decimal('350'))

    def test_cosechador_ve_sus_kilos_sin_datos_de_precio_restringidos(self):
        self.configurar()
        _, cosecha = self.registrar_qr()
        self.client.force_login(self.usuarios[COSECHERO])
        ficha = self.client.get(reverse('ficha_cosecha', args=[cosecha.pk]))
        self.assertContains(ficha, 'Manzana Gala')
        self.assertNotContains(ficha, 'precio_kilo_produccion')
        self.assertNotContains(ficha, '$ 35.000')
        self.assertEqual(self.client.get(reverse('panel_cosechero')).context['produccion_personal']['total'], Decimal('100'))

    def test_correccion_de_kilos_conserva_precio_y_registro_legacy_no_se_revaloriza(self):
        self.configurar()
        _, cosecha = self.registrar_qr()
        guardar_precio(self.gala, Decimal('400'), self.admin)
        self.client.force_login(self.admin)
        respuesta = self.client.patch(reverse('api_detalle', args=['cosechas', cosecha.pk]),
                                       json.dumps({'kilos': '110', 'variedad': str(self.fuji.pk)}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        cosecha.refresh_from_db()
        self.assertEqual(cosecha.variedad, self.gala)
        self.assertEqual(cosecha.valor_produccion, Decimal('38500'))
        antigua = Cosecha.objects.create(trabajador=self.persona, planilla=self.planilla, fruta='Manzanas', kilos=10,
                                         tarifa=Decimal('100'), registrada_por=self.admin, actualizada_por=self.admin)
        copia = Cosecha.objects.get(pk=antigua.pk)
        antigua.kilos = Decimal('12')
        guardar_con_historial(antigua, self.admin, copia)
        self.assertEqual(antigua.tarifa, Decimal('100'))
        self.assertEqual(antigua.ganancia, Decimal('1200'))
        self.assertIsNone(antigua.valor_produccion)

    def test_csrf_y_campos_de_precio_no_se_aceptan_en_cosecha_qr(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.admin)
        self.assertEqual(cliente.post(reverse('precios_frutas'), {'variedad': str(self.gala.pk), 'precio': '350'}).status_code, 403)
        self.client.force_login(self.produccion)
        for kilos in ('-1', 'NaN', '9999999999999'):
            self.assertEqual(self.client.get(reverse('consultar_precio_fruta'),
                             {'variedad': str(self.gala.pk), 'kilos': kilos}).status_code, 400)
