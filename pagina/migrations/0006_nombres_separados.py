from django.db import migrations, models

from ._nombres import reunir_nombres


class Migration(migrations.Migration):
    dependencies = [('pagina', '0005_operacion_offline')]

    operations = [
        # Renombrar conserva el texto exacto y las claves de los trabajadores.
        # No adivinar cómo dividir nombres o apellidos compuestos anteriores.
        migrations.RenameField('trabajador', 'nombres', 'primer_nombre'),
        migrations.RenameField('trabajador', 'apellidos', 'primer_apellido'),
        migrations.AlterField('trabajador', 'primer_nombre', models.CharField('Primer nombre', max_length=100)),
        migrations.AlterField('trabajador', 'primer_apellido', models.CharField('Primer apellido', max_length=100)),
        migrations.AddField('trabajador', 'segundo_nombre', models.CharField('Segundo nombre', max_length=100, blank=True, default='')),
        migrations.AddField('trabajador', 'segundo_apellido', models.CharField('Segundo apellido', max_length=100, blank=True, default='')),
        migrations.RunPython(migrations.RunPython.noop, reunir_nombres),
        migrations.AlterModelOptions('trabajador', {
            'ordering': ('primer_apellido', 'segundo_apellido', 'primer_nombre', 'segundo_nombre'),
            'permissions': [('ver_historial_trabajador', 'Consultar historial de trabajadores')],
        }),
        migrations.AlterModelOptions('asistencia', {
            'ordering': ('-fecha', 'trabajador__primer_apellido', 'trabajador__segundo_apellido'),
            'permissions': [('validar_asistencia', 'Validar asistencia'), ('reporte_asistencia', 'Generar reportes de asistencia')],
        }),
    ]
