from django.db import migrations, models
from django.utils import timezone


class Migration(migrations.Migration):
    dependencies = [('pagina', '0021_auditoriaaccion')]
    operations = [
        migrations.AddField(
            model_name='planilla', name='jornada_iniciada_en',
            field=models.DateTimeField(default=timezone.now, editable=False),
        ),
    ]
