from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('pagina', '0007_asistencia_qr_atlas')]
    operations = [migrations.AlterModelTable('asistencia', 'pagina_asistencia')]
