from django.apps import AppConfig


class PaginaConfig(AppConfig):
    name = 'pagina'

    def ready(self):
        from django.db.models.signals import post_migrate
        from .roles import sincronizar_roles
        post_migrate.connect(sincronizar_roles, sender=self, dispatch_uid='pagina.roles', weak=False)
