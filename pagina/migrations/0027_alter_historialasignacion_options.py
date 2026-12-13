from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('pagina', '0026_asignaciones_estructuradas')]
    operations = [migrations.AlterModelOptions(name='historialasignacion', options={'default_permissions': (), 'ordering': ('-fecha', '-pk')})]
