from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('pagina', '0022_planilla_jornada_iniciada_en'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.AddField(
            model_name='trabajador', name='planillera',
            field=models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, blank=True,
                                    verbose_name='Planillera de producción', on_delete=models.SET_NULL,
                                    related_name='cosecheros_de_produccion'),
        ),
    ]
