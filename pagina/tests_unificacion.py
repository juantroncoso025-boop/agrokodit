from copy import deepcopy
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from .unificacion import combinar_fixtures


class UnificacionTests(SimpleTestCase):
    def datos(self):
        def comunes(pk):
            return [
                {'model': 'contenttypes.contenttype', 'pk': pk, 'fields': {'app_label': 'auth', 'model': 'user'}},
                {'model': 'auth.permission', 'pk': pk, 'fields': {'content_type': pk, 'codename': 'view_user', 'name': 'Can view user'}},
                {'model': 'auth.group', 'pk': pk, 'fields': {'name': 'Supervisor', 'permissions': [pk]}},
            ]
        oficial = comunes(1) + [{'model': 'auth.user', 'pk': 1, 'fields': {'username': 'admin', 'password': 'hash_original', 'groups': [], 'user_permissions': []}}]
        pruebas = comunes(9) + [
            {'model': 'auth.user', 'pk': 1, 'fields': {'username': '22222222-2', 'password': 'hash_prueba', 'groups': [9], 'user_permissions': [9]}},
            {'model': 'pagina.trabajador', 'pk': 1, 'fields': {'rut': '22222222-2', 'primer_nombre': 'Prueba', 'primer_apellido': 'Supervisor', 'usuario': None, 'supervisor': 1}},
        ]
        return oficial, pruebas

    def test_preserva_oficial_y_remapea_relaciones_sin_cambiar_hashes_o_permisos(self):
        oficial, pruebas = self.datos()
        copias = deepcopy((oficial, pruebas))
        resultado = combinar_fixtures(oficial, pruebas)
        self.assertEqual((oficial, pruebas), copias)
        self.assertEqual(len([r for r in resultado if r['model'] == 'auth.group']), 1)
        usuarios = [r for r in resultado if r['model'] == 'auth.user']
        self.assertEqual(usuarios[0]['pk'], 1)
        self.assertEqual(usuarios[0]['fields']['password'], 'hash_original')
        self.assertEqual(usuarios[1]['pk'], 2)
        self.assertEqual(usuarios[1]['fields']['password'], 'hash_prueba')
        self.assertEqual(usuarios[1]['fields']['groups'], [1])
        self.assertEqual(usuarios[1]['fields']['user_permissions'], [1])
        trabajador = next(r for r in resultado if r['model'] == 'pagina.trabajador')
        self.assertEqual(trabajador['fields']['supervisor'], 2)

    def test_no_sobrescribe_usuarios_con_username_repetido(self):
        oficial, pruebas = self.datos()
        pruebas[3]['fields']['username'] = 'admin'
        with self.assertRaises(ValidationError):
            combinar_fixtures(oficial, pruebas)

    def test_no_mezcla_permisos_distintos_en_un_grupo_compartido(self):
        oficial, pruebas = self.datos()
        pruebas[2]['fields']['permissions'] = []
        with self.assertRaises(ValidationError):
            combinar_fixtures(oficial, pruebas)
