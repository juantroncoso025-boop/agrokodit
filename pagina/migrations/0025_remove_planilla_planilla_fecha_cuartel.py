from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('pagina', '0024_planilla_jornada_finalizada_en')]
    operations = [migrations.RemoveConstraint(
        model_name='planilla', name='planilla_fecha_cuartel',
    )]
