import django.core.validators
from django.db import migrations, models
from mongo_migrations.pagina._cosechas import AgregarCampoSinSobrescribir


class Migration(migrations.Migration):
    dependencies = [('pagina', '0005_cosecha_qr')]
    operations = [
        AgregarCampoSinSobrescribir(
            model_name='cosecha', name='fruta',
            field=models.CharField(blank=True, default='', max_length=100, verbose_name='Fruta'),
        ),
        AgregarCampoSinSobrescribir(
            model_name='cosecha', name='tarifa',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True,
                                      validators=[django.core.validators.MinValueValidator(0)],
                                      verbose_name='Tarifa de pago (CLP por unidad)'),
        ),
        AgregarCampoSinSobrescribir(
            model_name='cosecha', name='unidad_pago',
            field=models.CharField(blank=True, choices=[('kilos', 'Kilo'), ('cajas', 'Caja'), ('bins', 'Bin')],
                                   default='kilos', max_length=5, verbose_name='Pagar por'),
        ),
    ]

