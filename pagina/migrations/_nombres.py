def reunir_nombres(apps, schema_editor):
    """Reversión sin perder segundos nombres o apellidos registrados después."""
    Trabajador = apps.get_model('pagina', 'Trabajador')
    alias = schema_editor.connection.alias
    for trabajador in Trabajador.objects.using(alias).order_by('pk').iterator():
        cambios = []
        for primero, segundo in (('primer_nombre', 'segundo_nombre'), ('primer_apellido', 'segundo_apellido')):
            valor = getattr(trabajador, segundo)
            if valor:
                setattr(trabajador, primero, ' '.join(filter(None, (getattr(trabajador, primero), valor))))
                cambios.append(primero)
        if cambios:
            trabajador.save(using=alias, update_fields=cambios)
