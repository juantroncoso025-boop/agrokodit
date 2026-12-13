from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


def backfill_structured_huertos(apps, schema_editor):
    Huerto = apps.get_model('pagina', 'Huerto')
    Trabajador = apps.get_model('pagina', 'Trabajador')
    for valor in Trabajador.objects.exclude(huerto_asignado='').values_list('huerto_asignado', flat=True).distinct():
        nombre = (valor or '').strip()
        if not nombre:
            continue
        codigo = ''.join(caracter if caracter.isalnum() else '-' for caracter in nombre.upper()).strip('-')[:40]
        if not codigo:
            continue
        huerto, _ = Huerto.objects.get_or_create(codigo=codigo, defaults={'nombre': nombre})
        Trabajador.objects.filter(huerto_asignado=valor, huerto__isnull=True).update(huerto_id=huerto.pk)


def preserve_structured_huertos(apps, schema_editor):
    return None


class Migration(migrations.Migration):
    dependencies = [
        ('pagina', '0025_remove_planilla_planilla_fecha_cuartel'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name='Huerto',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('codigo', models.CharField(max_length=40, unique=True)), ('nombre', models.CharField(max_length=120)),
                ('ubicacion', models.CharField(blank=True, default='', max_length=240)), ('descripcion', models.TextField(blank=True, default='', max_length=2000)),
                ('activo', models.BooleanField(default=True)), ('creado_en', models.DateTimeField(default=django.utils.timezone.now, editable=False)), ('actualizado_en', models.DateTimeField(default=django.utils.timezone.now)),
                ('planilleras', models.ManyToManyField(blank=True, related_name='huertos_asignados', to=settings.AUTH_USER_MODEL)),
            ], options={'ordering': ('nombre', 'codigo'), 'permissions': [('gestionar_asignaciones', 'Gestionar asignaciones laborales')]},
        ),
        migrations.CreateModel(
            name='Cuadrilla',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')), ('codigo', models.CharField(max_length=40, unique=True)), ('nombre', models.CharField(max_length=120)), ('activo', models.BooleanField(default=True)), ('creado_en', models.DateTimeField(default=django.utils.timezone.now, editable=False)), ('actualizado_en', models.DateTimeField(default=django.utils.timezone.now)),
                ('huerto', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='cuadrillas', to='pagina.huerto')), ('responsable', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='cuadrillas_responsables', to=settings.AUTH_USER_MODEL)),
            ], options={'ordering': ('nombre', 'codigo')},
        ),
        migrations.AddField(model_name='trabajador', name='huerto', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='trabajadores', to='pagina.huerto')),
        migrations.AddField(model_name='trabajador', name='cuadrilla', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='trabajadores', to='pagina.cuadrilla')),
        migrations.CreateModel(
            name='HistorialAsignacion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')), ('fecha', models.DateTimeField(default=django.utils.timezone.now)), ('fecha_vigencia', models.DateField(blank=True, null=True)), ('motivo', models.CharField(max_length=500)), ('asignacion_anterior', models.JSONField(default=dict)), ('asignacion_nueva', models.JSONField(default=dict)),
                ('responsable_afectado', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)), ('trabajador', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='historial_asignaciones', to='pagina.trabajador')), ('usuario_responsable', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
            ], options={'ordering': ('-fecha', '-pk')},
        ),
        migrations.RunPython(backfill_structured_huertos, preserve_structured_huertos),
    ]
