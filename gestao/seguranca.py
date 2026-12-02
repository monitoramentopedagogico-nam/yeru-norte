import math
import secrets
import unicodedata
from datetime import timedelta

from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from django.utils.crypto import salted_hmac

from .models import JanelaDeLogin


LIMITE_TENTATIVAS = 8
JANELA = timedelta(minutes=10)
ROTAS_LOGIN = {'login', 'admin:login'}


class LimiteLoginMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.method != 'POST' or request.resolver_match.view_name not in ROTAS_LOGIN:
            return None

        nome = unicodedata.normalize('NFKC', request.POST.get('username', '')).strip().casefold()
        chave = salted_hmac('gestao.limite-login', nome, algorithm='sha256').hexdigest()
        agora = timezone.now()
        with transaction.atomic():
            janela, _ = JanelaDeLogin.objects.select_for_update().get_or_create(
                chave=chave, defaults={'expira_em': agora + JANELA},
            )
            if janela.expira_em <= agora:
                janela.expira_em = agora + JANELA
                janela.tentativas = 0
            if janela.tentativas >= LIMITE_TENTATIVAS:
                espera = max(1, math.ceil((janela.expira_em - agora).total_seconds()))
                resposta = HttpResponse(
                    'Muitas tentativas de login. Aguarde alguns minutos e tente novamente.',
                    status=429,
                    content_type='text/plain; charset=utf-8',
                    headers={'Retry-After': str(espera)},
                )
                add_never_cache_headers(resposta)
                return resposta
            janela.tentativas += 1
            janela.save(update_fields=['tentativas', 'expira_em'])

        if secrets.randbelow(100) == 0:
            JanelaDeLogin.objects.filter(expira_em__lte=agora).delete()
        return None
