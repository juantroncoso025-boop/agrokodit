from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [('pagina', '0019_entregacapacho')]

    operations = [
        migrations.AddField(
            model_name='trabajador', name='huerto_asignado',
            field=models.CharField(blank=True, default='', max_length=120, verbose_name='Huerto asignado'),
        ),
        migrations.AddField(
            model_name='planilla', name='huerto',
            field=models.CharField(blank=True, default='', max_length=120, verbose_name='Huerto asignado'),
        ),
        migrations.AddConstraint(
            model_name='planilla',
            constraint=models.UniqueConstraint(fields=('fecha', 'creada_por', 'huerto'), condition=Q(huerto__gt=''), name='planilla_fecha_responsable_huerto'),
        ),
    ]
