from django.db import migrations


def preparar_catalogo(apps, schema_editor):
    alias = schema_editor.connection.alias
    Variedad = apps.get_model('pagina', 'VariedadManzana')
    for nombre in ('Manzana Gala', 'Manzana Fuji', 'Manzana Granny Smith', 'Manzana Pink Lady', 'Manzana Red Delicious'):
        Variedad.objects.using(alias).get_or_create(clave=nombre.casefold(), defaults={'nombre': nombre})
    # Conservar los precios preexistentes tal como fueron ingresados, sin usarlos
    # como valores predeterminados para las nuevas variedades.
    Precio = apps.get_model('pagina', 'PrecioFruta')
    Historial = apps.get_model('pagina', 'HistorialPrecioFruta')
    for precio in Precio.objects.using(alias).all():
        if not Historial.objects.using(alias).filter(precio_id=precio.pk).exists():
            Historial.objects.using(alias).create(precio_id=precio.pk, fruta=precio.fruta,
                precio_anterior=None, precio_nuevo=precio.precio, responsable_id=precio.actualizada_por_id,
                fecha=precio.actualizada_en, accion='anterior')


class Migration(migrations.Migration):
    dependencies = [('pagina', '0014_cosecha_precio_kilo_produccion_and_more')]
    operations = [migrations.RunPython(preparar_catalogo, migrations.RunPython.noop)]
