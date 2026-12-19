from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.utils.cache import add_never_cache_headers


PERFIS = {
    'Secretaria': {'membros', 'lideranca'},
    'Tesouraria': {'financeiro', 'relatorio_financeiro', 'patrimonio'},
    'Diretoria': {'relatorio_financeiro', 'aprovar_fechamento', 'patrimonio'},
    'Administração': {'geral'},
    'Equipe existente': {'geral'},
}


def acessos(request):
    if hasattr(request, '_acessos_gestao'):
        return request._acessos_gestao

    usuario = request.user
    grupos = set()
    permissoes = set()
    if usuario.is_authenticated and usuario.is_active:
        grupos = set(usuario.groups.filter(name__in=PERFIS).values_list('name', flat=True))
        for grupo in grupos:
            permissoes.update(PERFIS[grupo])
        if usuario.is_superuser:
            permissoes.add('geral')
        if 'geral' in permissoes:
            permissoes.update({'membros', 'lideranca', 'financeiro', 'relatorio_financeiro', 'patrimonio'})

    request._acessos_gestao = {
        'geral': 'geral' in permissoes,
        'membros': 'membros' in permissoes,
        'lideranca': 'lideranca' in permissoes,
        'financeiro': 'financeiro' in permissoes,
        'patrimonio': 'patrimonio' in permissoes,
        'relatorio_financeiro': 'relatorio_financeiro' in permissoes,
        'aprovar_fechamento': bool(permissoes & {'geral', 'aprovar_fechamento'}),
        'busca': bool(permissoes & {'membros', 'lideranca', 'financeiro', 'patrimonio'}),
        'perfil': ' · '.join(sorted(grupos)),
    }
    return request._acessos_gestao


def contexto_acesso(request):
    return {'acesso': acessos(request)}


def exigir_acesso(request, *areas):
    acesso = acessos(request)
    if not any(acesso[area] for area in areas):
        raise PermissionDenied


def acesso_requerido(*areas):
    def decorar(view):
        @login_required
        @wraps(view)
        def protegida(request, *args, **kwargs):
            exigir_acesso(request, *areas)
            resposta = view(request, *args, **kwargs)
            add_never_cache_headers(resposta)
            return resposta
        return protegida
    return decorar
