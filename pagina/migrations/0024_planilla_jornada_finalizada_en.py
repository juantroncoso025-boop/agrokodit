from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('pagina', '0023_trabajador_planillera')]
    operations = [migrations.AddField(
        model_name='planilla', name='jornada_finalizada_en',
        field=models.DateTimeField(blank=True, editable=False, null=True),
    )]
