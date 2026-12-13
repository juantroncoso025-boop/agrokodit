from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('pagina', '0004_tabla_asistencia')]
    operations = [migrations.AlterModelOptions(
        name='cosecha', options={
            'ordering': ('-planilla__fecha', '-pk'),
            'permissions': [('reporte_produccion', 'Consultar reportes de producción'),
                            ('registrar_cosecha_qr', 'Registrar cosechas mediante QR')],
        },
    )]
