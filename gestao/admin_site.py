from django.contrib.admin import AdminSite
from django.contrib.admin.apps import AdminConfig

from .acesso import acessos


class IgrejaAdminSite(AdminSite):
    def has_permission(self, request):
        return super().has_permission(request) and acessos(request)['geral']

    def get_app_list(self, request, app_label=None):
        from .models import Lideranca, Membro

        secoes = super().get_app_list(request, app_label)
        if app_label is not None:
            return secoes

        for secao in secoes:
            if secao['app_label'] != Membro._meta.app_label:
                continue
            por_modelo = {item['model']: item for item in secao['models']}
            modelos = [por_modelo[modelo] for modelo in (Membro, Lideranca) if modelo in por_modelo]
            if not modelos:
                break
            secao['models'] = [item for item in secao['models'] if item not in modelos]
            primeiro = modelos[0]
            membros = {
                'name': 'Membros',
                'app_label': 'membros',
                'app_url': primeiro['admin_url'] or primeiro['add_url'],
                'has_module_perms': secao['has_module_perms'],
                'models': modelos,
            }
            return [grupo for grupo in secoes if grupo['models']] + [membros]
        return secoes


class IgrejaAdminConfig(AdminConfig):
    default_site = 'gestao.admin_site.IgrejaAdminSite'
