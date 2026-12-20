import csv
import re
import base64
from datetime import date
from io import BytesIO
from urllib.parse import urlencode
from django.conf import settings
from django.core import signing
from django.core.paginator import Paginator
from django.db.models.functions import ExtractDay, TruncMonth
from django.urls import reverse
from django.views.decorators.http import require_POST
import qrcode
import qrcode.image.svg
from decimal import Decimal
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.db.models.deletion import ProtectedError
from django.http import FileResponse, Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from .forms import MembroForm, LancamentoForm, ConfiguracaoCarteirinhaForm, LiderancaForm, ReciboDespesaForm, FornecedorForm, PatrimonioForm
from .models import Membro, Lancamento, ConfiguracaoCarteirinha, ConfiguracaoIgreja, Lideranca, Fornecedor, Patrimonio, FechamentoFinanceiro, ExportacaoRegistrada
from .relatorios import gerar_pdf_financeiro, gerar_pdf_despesas_comprovantes
from .acesso import acesso_requerido, acessos, exigir_acesso
from .comprovantes import tipo_comprovante
from .fechamento import alterar_fechamento, conferir_mes_aberto, dados_lancamento, registrar_lancamento, trancar_meses


AREAS_POR_CADASTRO = {
    'membro': 'membros', 'lideranca': 'lideranca',
    'lancamento': 'financeiro', 'fornecedor': 'financeiro', 'patrimonio': 'patrimonio',
}


@acesso_requerido('geral', 'membros', 'financeiro', 'relatorio_financeiro', 'patrimonio')
def dashboard(request):
    acesso = acessos(request)
    if not acesso['geral']:
        for area, destino in (
            ('membros', 'members'), ('financeiro', 'finance'), ('relatorio_financeiro', 'reports'),
            ('patrimonio', 'patrimonio'),
        ):
            if acesso[area]:
                return redirect(destino)
    today = timezone.localdate()
    month_records = Lancamento.objects.filter(data__year=today.year, data__month=today.month)
    income = month_records.filter(tipo='Receita').aggregate(v=Sum('valor'))['v'] or Decimal('0')
    expense = month_records.filter(tipo='Despesa').aggregate(v=Sum('valor'))['v'] or Decimal('0')

    first_month = today.replace(day=1)
    start_index = first_month.year * 12 + first_month.month - 1 - 5
    start_year, start_month = divmod(start_index, 12)
    movements = {}
    grouped = (Lancamento.objects.filter(data__gte=date(start_year, start_month + 1, 1))
               .annotate(month=TruncMonth('data'))
               .values('month', 'tipo')
               .annotate(total=Sum('valor')))
    for row in grouped:
        key = (row['month'].year, row['month'].month)
        slot = movements.setdefault(key, {'receitas': Decimal('0'), 'despesas': Decimal('0')})
        slot['receitas' if row['tipo'] == 'Receita' else 'despesas'] += row['total']

    month_abbr = ('jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez')
    series = []
    for offset in range(5, -1, -1):
        index = first_month.year * 12 + first_month.month - 1 - offset
        year, month_zero = divmod(index, 12)
        month = month_zero + 1
        slot = movements.get((year, month), {})
        income_value = slot.get('receitas', Decimal('0'))
        expense_value = slot.get('despesas', Decimal('0'))
        series.append({
            'rotulo': f'{month_abbr[month - 1]}/{year % 100:02d}',
            'receitas': income_value,
            'despesas': expense_value,
            'saldo': income_value - expense_value,
        })

    max_value = max([max(item['receitas'], item['despesas']) for item in series] or [Decimal('1')]) or Decimal('1')
    for item in series:
        item['receita_pct'] = int(item['receitas'] * 100 / max_value)
        item['despesa_pct'] = int(item['despesas'] * 100 / max_value)

    month_names = ('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro')
    return render(request, 'gestao/dashboard.html', {
        'title': 'Painel',
        'page': 'dashboard',
        'mes_atual': today,
        'mes_nome': month_names[today.month - 1],
        'ano_atual': today.year,
        'membros_total': Membro.objects.count(),
        'membros_ativos': Membro.objects.filter(situacao='Ativo').count(),
        'novos_membros': Membro.objects.filter(ingresso__year=today.year, ingresso__month=today.month).count(),
        'batizados': Membro.objects.filter(batizado=True).count(),
        'lancamentos_mes': month_records.count(),
        'receitas_mes': income,
        'despesas_mes': expense,
        'saldo_mes': income - expense,
        'ultimos_membros': Membro.objects.order_by('-pk')[:5],
        'aniversariantes': Membro.objects.filter(
            situacao='Ativo', data_nascimento__month=today.month,
        ).order_by(ExtractDay('data_nascimento'), 'nome', 'pk'),
        'ultimos_lancamentos': Lancamento.objects.all()[:5],
        'serie_financeira': series,
        'diretores_ativos': Lideranca.objects.filter(tipo='Diretor', situacao='Ativo').count(),
        'pastores_ativos': Lideranca.objects.filter(tipo='Pastor', situacao='Ativo').count(),
    })


@acesso_requerido('membros')
def member_detail(request, pk):
    member = get_object_or_404(Membro, pk=pk)
    nascimento = member.data_nascimento
    hoje = timezone.localdate()
    idade = None
    if nascimento and nascimento <= hoje:
        idade = hoje.year - nascimento.year - ((hoje.month, hoje.day) < (nascimento.month, nascimento.day))
    cep = re.fullmatch(r'([0-9]{5})-?([0-9]{3})', member.cep.strip())
    mapa_url = ''
    if cep:
        consulta = urlencode({'query': f'{cep[1]}-{cep[2]}, Brasil'})
        mapa_url = f'https://www.openstreetmap.org/search?{consulta}'
    return render(request, 'gestao/member_detail.html', {
        'member': member,
        'idade': idade,
        'mapa_url': mapa_url,
        'title': 'Perfil do membro',
        'page': 'members',
    })


@acesso_requerido('membros')
@require_POST
def toggle_member_status(request, pk):
    member = get_object_or_404(Membro, pk=pk)
    member.situacao = 'Inativo' if member.situacao == 'Ativo' else 'Ativo'
    member.save(update_fields=['situacao'])
    messages.success(request, f'Situação de {member.nome} alterada para {member.situacao.lower()}.')
    return redirect('member_detail', pk=member.pk)


@acesso_requerido('busca')
def search(request):
    query = request.GET.get('q', '').strip()
    context = {'title': 'Busca global', 'page': 'search', 'q': query}
    acesso = acessos(request)
    if query and acesso['membros']:
        member_filter = filtro_busca_membros(query)
        if query.isdigit() and len(query) <= 9:
            member_filter |= Q(pk=int(query))
        members = Membro.objects.filter(member_filter)
        context.update(membros=members[:20], membros_total=members.count())
    if query and acesso['lideranca']:
        leadership = Lideranca.objects.select_related('membro').filter(
            Q(nome__icontains=query) | Q(cargo__icontains=query) | Q(email__icontains=query) |
            Q(celular__icontains=query) | Q(membro__nome__icontains=query)
        )
        context.update(liderancas=leadership[:20], liderancas_total=leadership.count())
    if query and acesso['financeiro']:
        finance = Lancamento.objects.filter(Q(descricao__icontains=query) | Q(categoria__icontains=query))
        context.update(lancamentos=finance[:20], lancamentos_total=finance.count())
    if query and acesso['patrimonio']:
        patrimonio = Patrimonio.objects.filter(
            Q(codigo__icontains=query) | Q(nome__icontains=query) | Q(categoria__icontains=query)
            | Q(descricao__icontains=query) | Q(localizacao__icontains=query) | Q(responsavel__icontains=query)
        )
        context.update(patrimonios=patrimonio[:20], patrimonios_total=patrimonio.count())
    return render(request, 'gestao/search.html', context)


@acesso_requerido('membros')
def membership_card(request, pk):
    member = get_object_or_404(Membro, pk=pk)
    token = signing.dumps(str(member.verificacao), salt='membership-card')
    path = reverse('verify_card', args=[token])
    url = settings.PUBLIC_BASE_URL + path if settings.PUBLIC_BASE_URL else request.build_absolute_uri(path)
    image = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=4)
    output = BytesIO()
    image.save(output)
    pastores = Lideranca.objects.filter(tipo='Pastor', situacao='Ativo')
    presidentes = list(pastores.filter(cargo__iexact='Pastor presidente').values_list('nome', flat=True)[:2])
    candidatos = presidentes or list(pastores.values_list('nome', flat=True)[:2])
    config = ConfiguracaoCarteirinha.objects.filter(pk=1).first()
    nome_pastor = candidatos[0] if len(candidatos) == 1 else (config.nome_pastor if config else '')
    response = render(request, 'gestao/card.html', {
        'member': member, 'verification_url': url,
        'qr': base64.b64encode(output.getvalue()).decode('ascii'),
        'local_url': url.startswith(('http://127.0.0.1', 'http://localhost')),
        'nome_pastor': nome_pastor,
        'igreja': ConfiguracaoIgreja.objects.order_by('pk').first(),
    })
    response['Cache-Control'] = 'no-store'
    return response


@acesso_requerido('geral')
def card_settings(request):
    config, _ = ConfiguracaoCarteirinha.objects.get_or_create(pk=1)
    form = ConfiguracaoCarteirinhaForm(request.POST if request.method == 'POST' else None, request.FILES if request.method == 'POST' else None, instance=config)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Assinatura e nome do pastor atualizados.')
        return redirect('card_settings')
    return render(request, 'gestao/form.html', {'form': form, 'title': 'Pastor presidente · Carteirinha', 'target': 'members', 'page': 'members'})


@acesso_requerido('membros')
def card_image(request, kind, pk):
    if kind == 'foto':
        image = get_object_or_404(Membro, pk=pk).foto
    elif kind == 'assinatura':
        image = get_object_or_404(ConfiguracaoCarteirinha, pk=1).assinatura
    else:
        raise Http404
    if not image:
        raise Http404
    try:
        response = FileResponse(image.open('rb'))
    except FileNotFoundError:
        raise Http404
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


def verify_card(request, token):
    cartao = None
    try:
        identifier = signing.loads(token, salt='membership-card')
        member = Membro.objects.only('nome', 'situacao').filter(verificacao=identifier).first()
        if member:
            partes = member.nome.split()
            iniciais = [parte[0].upper() + '.' for parte in partes[1:]]
            cartao = {'nome_abreviado': ' '.join(partes[:1] + iniciais), 'situacao': member.situacao}
    except (signing.BadSignature, ValidationError, ValueError, TypeError):
        pass
    response = render(request, 'gestao/verify.html', {'cartao': cartao}, status=200 if cartao else 404)
    response['Cache-Control'] = 'no-store'
    response['X-Robots-Tag'] = 'noindex, nofollow'
    response['Referrer-Policy'] = 'no-referrer'
    return response


def mes_referencia(valor):
    if re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])', valor) and int(valor[:4]) > 0:
        ano, mes = map(int, valor.split('-'))
        return date(ano, mes, 1)


def lancamentos_do_mes(referencia):
    records = Lancamento.objects.all()
    if referencia:
        records = records.filter(data__year=referencia.year, data__month=referencia.month)
    return records


def financial_data(request):
    month = request.GET.get('mes', '')
    referencia = mes_referencia(month)
    records = lancamentos_do_mes(referencia)
    if referencia is None:
        month = ''
    income = records.filter(tipo='Receita').aggregate(v=Sum('valor'))['v'] or Decimal('0')
    expense = records.filter(tipo='Despesa').aggregate(v=Sum('valor'))['v'] or Decimal('0')
    total = records.count()
    tipo = request.GET.get('tipo', '')
    if tipo in ('Receita', 'Despesa'):
        records = records.filter(tipo=tipo)
    else:
        tipo = ''
    q = request.GET.get('q', '').strip()
    if q:
        records = records.filter(Q(descricao__icontains=q) | Q(categoria__icontains=q))
    return records, {
        'receitas': income, 'despesas': expense, 'saldo': income - expense,
        'mes': month, 'total': total, 'tipo': tipo, 'q': q,
    }


def filtro_busca_membros(termo):
    return (
        Q(nome__icontains=termo) | Q(apelido__icontains=termo) | Q(cpf__icontains=termo)
        | Q(email__icontains=termo) | Q(celular__icontains=termo)
    )


@acesso_requerido('membros', 'financeiro', 'relatorio_financeiro')
def members(request):
    if not acessos(request)['membros']:
        return redirect('dashboard')
    records = Membro.objects.all()
    q = request.GET.get('q', '').strip()
    status = request.GET.get('situacao', '')
    if q:
        records = records.filter(filtro_busca_membros(q))
    if status in ['Ativo', 'Inativo']:
        records = records.filter(situacao=status)
    today = timezone.localdate()
    page_obj = Paginator(records, 20).get_page(request.GET.get('page'))
    return render(request, 'gestao/members.html', {'page': 'members', 'title': 'Membros', 'records': page_obj, 'page_obj': page_obj, 'q': q, 'situacao': status, 'ativos': Membro.objects.filter(situacao='Ativo').count(), 'novos': Membro.objects.filter(ingresso__year=today.year, ingresso__month=today.month).count(), 'batizados': Membro.objects.filter(batizado=True).count(), 'total': Membro.objects.count()})


@acesso_requerido('financeiro')
def recibo_despesa(request, pk):
    lancamento = get_object_or_404(Lancamento.objects.select_related('fornecedor'), pk=pk, tipo='Despesa')
    fornecedor = lancamento.fornecedor
    form = ReciboDespesaForm(
        request.POST if request.method == 'POST' else None,
        initial={'favorecido': lancamento.favorecido, 'documento': lancamento.documento_favorecido},
    )
    if fornecedor:
        del form.fields['favorecido']
        del form.fields['documento']
    recibo = None
    if form.is_valid():
        recibo = form.cleaned_data
        if fornecedor:
            recibo.update(favorecido=fornecedor.nome, documento=fornecedor.documento)
    response = render(request, 'gestao/recibo_despesa.html', {
        'lancamento': lancamento,
        'form': form,
        'recibo': recibo,
        'igreja': ConfiguracaoIgreja.objects.order_by('pk').first(),
    })
    response['Cache-Control'] = 'private, no-store'
    return response


@acesso_requerido('financeiro')
def finance(request):
    today = timezone.localdate()
    if not request.GET.get('mes') and request.GET.get('periodo') != 'todos':
        request.GET = request.GET.copy()
        request.GET['mes'] = f'{today.year}-{today.month:02d}'
    records, context = financial_data(request)
    itens_por_pagina = max(records.count(), 1) if context['mes'] else 20
    page_obj = Paginator(records, itens_por_pagina).get_page(request.GET.get('page'))
    previous_year, previous_month = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    context.update({
        'mes_atual': f'{today.year}-{today.month:02d}',
        'mes_anterior': f'{previous_year}-{previous_month:02d}',
        'periodo_todos': request.GET.get('periodo') == 'todos' and not context['mes'],
    })
    return render(request, 'gestao/finance.html', {**context, 'records': page_obj, 'page_obj': page_obj, 'page': 'finance', 'title': 'Financeiro'})


def definition(kind):
    if kind == 'patrimonio':
        return Patrimonio, PatrimonioForm, 'patrimonio'
    if kind == 'fornecedor':
        return Fornecedor, FornecedorForm, 'fornecedores'
    if kind == 'lideranca':
        return Lideranca, LiderancaForm, 'leadership'
    if kind == 'membro':
        return Membro, MembroForm, 'members'
    if kind == 'lancamento':
        return Lancamento, LancamentoForm, 'finance'
    raise Http404


def membro_possivelmente_duplicado(form, instance):
    dados = form.cleaned_data
    campos = {'nome', 'data_nascimento', 'cpf', 'email'}
    if instance and not campos.intersection(form.changed_data):
        return False
    criterios = Q()
    if dados.get('cpf'):
        criterios |= Q(cpf=dados['cpf'])
    if dados.get('email'):
        criterios |= Q(email__iexact=dados['email'])
    if dados.get('data_nascimento'):
        criterios |= Q(nome__iexact=dados['nome'], data_nascimento=dados['data_nascimento'])
    return bool(criterios) and Membro.objects.filter(criterios).exclude(pk=form.instance.pk).exists()


@acesso_requerido('membros', 'lideranca', 'financeiro', 'patrimonio')
@transaction.atomic
def edit(request, kind, pk=None):
    model, form_class, target = definition(kind)
    exigir_acesso(request, AREAS_POR_CADASTRO[kind])
    registros = model.objects.all()
    if kind == 'lancamento' and request.method == 'POST':
        registros = registros.select_for_update()
    instance = get_object_or_404(registros, pk=pk) if pk else None
    antes = dados_lancamento(instance) if kind == 'lancamento' else {}
    form = form_class(request.POST if request.method == 'POST' else None, request.FILES if request.method == 'POST' else None, instance=instance)
    valido = request.method == 'POST' and form.is_valid()
    confirmar_duplicidade = (
        valido and kind == 'membro' and request.POST.get('confirmar_duplicidade') != 'sim'
        and membro_possivelmente_duplicado(form, instance)
    )
    if confirmar_duplicidade:
        form.add_error(None, 'Encontramos um cadastro com CPF, e-mail ou nome e data de nascimento iguais. Confira antes de continuar.')
    if valido and not confirmar_duplicidade:
        try:
            if kind == 'lancamento':
                data_anterior = date.fromisoformat(antes['data']) if antes else None
                fechamentos = conferir_mes_aberto(data_anterior, form.cleaned_data['data'])
        except ValidationError as erro:
            form.add_error(None, erro)
        else:
            item = form.save()
            if kind == 'lancamento':
                registrar_lancamento(fechamentos, request.user, item.pk, antes, dados_lancamento(item))
            messages.success(request, 'Registro salvo com sucesso.')
            if kind == 'patrimonio':
                return redirect('etiqueta_patrimonio', pk=item.pk)
            return redirect(target)
    label = {
        'membro': 'membro', 'lancamento': 'lançamento', 'lideranca': 'cadastro de liderança',
        'fornecedor': 'cadastro de prestador ou fornecedor', 'patrimonio': 'bem patrimonial',
    }[kind]
    return render(request, 'gestao/form.html', {
        'form': form, 'title': ('Editar ' if pk else 'Novo ') + label, 'page': target, 'target': target,
        'kind': kind, 'record': instance, 'confirmar_duplicidade': confirmar_duplicidade,
    })


@acesso_requerido('lideranca')
def leadership(request):
    records = Lideranca.objects.select_related('membro')
    q = request.GET.get('q', '').strip()
    tipo = request.GET.get('tipo', '')
    tipos = Lideranca.tipos_disponiveis()
    situacao = request.GET.get('situacao', '')
    if q:
        records = records.filter(Q(nome__icontains=q) | Q(cargo__icontains=q) | Q(email__icontains=q))
    if tipo in tipos:
        records = records.filter(tipo=tipo)
    if situacao in ['Ativo', 'Inativo']:
        records = records.filter(situacao=situacao)
    page_obj = Paginator(records, 20).get_page(request.GET.get('page'))
    return render(request, 'gestao/leadership.html', {'title': 'Liderança', 'page': 'leadership', 'records': page_obj, 'page_obj': page_obj, 'q': q, 'tipo': tipo, 'tipos': tipos.items(), 'situacao': situacao, 'diretores': Lideranca.objects.filter(tipo='Diretor', situacao='Ativo').count(), 'pastores': Lideranca.objects.filter(tipo='Pastor', situacao='Ativo').count()})


@acesso_requerido('patrimonio')
def patrimonio(request):
    registros = Patrimonio.objects.all()
    q = request.GET.get('q', '').strip()
    situacao = request.GET.get('situacao', '')
    if q:
        registros = registros.filter(
            Q(codigo__icontains=q) | Q(nome__icontains=q) | Q(categoria__icontains=q)
            | Q(descricao__icontains=q) | Q(localizacao__icontains=q) | Q(responsavel__icontains=q)
        )
    if situacao in Patrimonio.Situacao.values:
        registros = registros.filter(situacao=situacao)
    page_obj = Paginator(registros, 20).get_page(request.GET.get('page'))
    return render(request, 'gestao/patrimonio.html', {
        'title': 'Patrimônio da igreja', 'page': 'patrimonio', 'page_obj': page_obj,
        'q': q, 'situacao': situacao, 'situacoes': Patrimonio.Situacao.choices,
        'total': Patrimonio.objects.count(),
        'em_uso': Patrimonio.objects.filter(situacao=Patrimonio.Situacao.EM_USO).count(),
        'manutencao': Patrimonio.objects.filter(situacao=Patrimonio.Situacao.MANUTENCAO).count(),
        'igreja': ConfiguracaoIgreja.objects.order_by('pk').first(),
    })


@acesso_requerido('patrimonio')
def etiqueta_patrimonio(request, pk):
    item = get_object_or_404(Patrimonio, pk=pk)
    token = signing.dumps(item.pk, salt='church-asset')
    path = reverse('verificar_patrimonio', args=[token])
    url = settings.PUBLIC_BASE_URL + path if settings.PUBLIC_BASE_URL else request.build_absolute_uri(path)
    qr_code = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=4)
    saida = BytesIO()
    qr_code.save(saida)
    response = render(request, 'gestao/etiqueta_patrimonio.html', {
        'item': item, 'qr': base64.b64encode(saida.getvalue()).decode('ascii'), 'url_validacao': url,
        'igreja': ConfiguracaoIgreja.objects.order_by('pk').first(),
    })
    response['Cache-Control'] = 'private, no-store'
    return response


def verificar_patrimonio(request, token):
    item = None
    try:
        identificador = signing.loads(token, salt='church-asset')
        item = Patrimonio.objects.only('codigo', 'nome', 'categoria', 'situacao').filter(pk=identificador).first()
    except (signing.BadSignature, ValidationError, ValueError, TypeError):
        pass
    response = render(
        request, 'gestao/verificar_patrimonio.html', {
            'item': item, 'igreja': ConfiguracaoIgreja.objects.order_by('pk').first(),
        }, status=200 if item else 404,
    )
    response['Cache-Control'] = 'no-store'
    response['X-Robots-Tag'] = 'noindex, nofollow'
    response['Referrer-Policy'] = 'no-referrer'
    return response


@acesso_requerido('financeiro')
def fornecedores(request):
    page_obj = Paginator(Fornecedor.objects.all(), 20).get_page(request.GET.get('page'))
    return render(request, 'gestao/fornecedores.html', {
        'title': 'Prestadores e fornecedores', 'page': 'finance', 'page_obj': page_obj,
    })


@acesso_requerido('membros', 'lideranca', 'financeiro', 'patrimonio')
@transaction.atomic
def delete(request, kind, pk):
    model, _, target = definition(kind)
    exigir_acesso(request, AREAS_POR_CADASTRO[kind])
    registros = model.objects.all()
    if kind == 'lancamento' and request.method == 'POST':
        registros = registros.select_for_update()
    record = get_object_or_404(registros, pk=pk)
    if request.method == 'POST':
        try:
            if kind == 'lancamento':
                fechamentos = conferir_mes_aberto(record.data)
                antes = dados_lancamento(record)
            record.delete()
        except ValidationError as erro:
            messages.error(request, erro.messages[0])
            return redirect(target)
        except ProtectedError:
            messages.error(request, 'Este cadastro está vinculado a um lançamento e não pode ser excluído.')
            return redirect(target)
        if kind == 'lancamento':
            registrar_lancamento(fechamentos, request.user, pk, antes, {})
        messages.success(request, 'Registro excluído.')
        return redirect(target)
    return render(request, 'gestao/delete.html', {'record': record, 'target': target, 'title': 'Excluir registro', 'page': target})


@acesso_requerido('relatorio_financeiro')
def fechamento_financeiro(request):
    mes = request.GET.get('mes', timezone.localdate().isoformat()[:7])
    referencia = mes_referencia(mes)
    if referencia is None:
        return HttpResponseBadRequest('Informe um mês de referência válido.')
    if request.method == 'POST':
        acao = request.POST.get('acao')
        if acao not in ('enviar', 'aprovar', 'devolver', 'reabrir'):
            return HttpResponseBadRequest('Ação de fechamento inválida.')
        exigir_acesso(request, 'financeiro' if acao == 'enviar' else 'aprovar_fechamento')
        justificativa = request.POST.get('justificativa', '').strip()
        if len(justificativa) > 500:
            return HttpResponseBadRequest('A justificativa pode ter até 500 caracteres.')
        try:
            with transaction.atomic():
                fechamento = trancar_meses(referencia)[referencia]
                alterar_fechamento(fechamento, acao, request.user, justificativa, request.POST.get('conciliado') == 'on')
        except ValidationError as erro:
            messages.error(request, erro.messages[0])
        else:
            messages.success(request, 'Situação do mês atualizada.')
        return redirect(f'{reverse("fechamento_financeiro")}?{urlencode({"mes": mes})}')

    fechamento = FechamentoFinanceiro.objects.filter(mes=referencia).first()
    registros = lancamentos_do_mes(referencia)
    totais = dict(registros.order_by().values('tipo').annotate(total=Sum('valor')).values_list('tipo', 'total'))
    receitas = totais.get('Receita', Decimal('0'))
    despesas = totais.get('Despesa', Decimal('0'))
    return render(request, 'gestao/fechamento.html', {
        'title': 'Fechamento financeiro', 'page': 'reports', 'mes': mes, 'referencia': referencia,
        'situacao': fechamento.situacao if fechamento else FechamentoFinanceiro.Situacao.ABERTO,
        'situacao_rotulo': fechamento.get_situacao_display() if fechamento else 'Aberto',
        'historico': fechamento.historico.select_related('usuario')[:100] if fechamento else (),
        'page_obj': Paginator(registros.order_by('data', 'pk'), 25).get_page(request.GET.get('page')),
        'receitas': receitas, 'despesas': despesas, 'saldo': receitas - despesas,
    })


@acesso_requerido('relatorio_financeiro')
def comprovante_lancamento(request, pk):
    item = get_object_or_404(Lancamento, pk=pk)
    if not item.comprovante:
        raise Http404
    try:
        arquivo = item.comprovante.open('rb')
    except FileNotFoundError:
        raise Http404
    visualizar = request.GET.get('visualizar') == '1'
    tipo = tipo_comprovante(arquivo) if visualizar else None
    if visualizar and tipo is None:
        arquivo.close()
        return HttpResponse('Formato indisponível para visualização. Use a opção Baixar.', status=415)
    resposta = FileResponse(arquivo, as_attachment=not visualizar, content_type=tipo)
    resposta['Cache-Control'] = 'private, no-store'
    resposta['X-Content-Type-Options'] = 'nosniff'
    return resposta


@acesso_requerido('membros', 'lideranca', 'relatorio_financeiro', 'patrimonio')
def reports(request):
    return render(request, 'gestao/reports.html', {
        'title': 'Relatórios', 'page': 'reports', 'mes_atual': timezone.localdate().isoformat()[:7],
        'igreja': ConfiguracaoIgreja.objects.order_by('pk').first(),
    })


@acesso_requerido('relatorio_financeiro')
def relatorio_financeiro_pdf(request):
    mes = request.GET.get('mes', timezone.localdate().isoformat()[:7])
    referencia = mes_referencia(mes)
    if referencia is None:
        return HttpResponseBadRequest('Informe um mês de referência válido.')
    lancamentos = list(lancamentos_do_mes(referencia).order_by('data', 'pk'))
    fechamento = FechamentoFinanceiro.objects.filter(mes=referencia).first()
    aprovacao = None
    if fechamento and fechamento.situacao == FechamentoFinanceiro.Situacao.FECHADO:
        aprovacao = fechamento.historico.select_related('usuario').filter(acao='Fechamento aprovado').first()
    response = FileResponse(
        gerar_pdf_financeiro(referencia, lancamentos, fechamento, aprovacao),
        as_attachment=True, filename=f'relatorio-financeiro-{mes}.pdf', content_type='application/pdf',
    )
    response['Cache-Control'] = 'private, no-store'
    ExportacaoRegistrada.objects.create(
        usuario=request.user, tipo=ExportacaoRegistrada.Tipo.DRE, mes=referencia,
        quantidade=len(lancamentos), filtrada=True,
    )
    return response


@acesso_requerido('relatorio_financeiro')
def relatorio_despesas_comprovantes_pdf(request):
    mes = request.GET.get('mes', timezone.localdate().isoformat()[:7])
    referencia = mes_referencia(mes)
    if referencia is None:
        return HttpResponseBadRequest('Informe um mês de referência válido.')
    despesas = list(
        lancamentos_do_mes(referencia).filter(tipo='Despesa').select_related('fornecedor').order_by('data', 'pk')
    )
    response = FileResponse(
        gerar_pdf_despesas_comprovantes(referencia, despesas),
        as_attachment=True, filename=f'despesas-comprovantes-{mes}.pdf', content_type='application/pdf',
    )
    response['Cache-Control'] = 'private, no-store'
    ExportacaoRegistrada.objects.create(
        usuario=request.user, tipo=ExportacaoRegistrada.Tipo.DESPESAS_PDF, mes=referencia,
        quantidade=len(despesas), filtrada=True,
    )
    return response


@acesso_requerido('membros', 'lideranca', 'relatorio_financeiro', 'patrimonio')
def export_csv(request, kind):
    if kind == 'fornecedor':
        raise Http404
    model, _, _ = definition(kind)
    exigir_acesso(request, 'relatorio_financeiro' if kind == 'lancamento' else AREAS_POR_CADASTRO[kind])
    fields = [
        f for f in model._meta.fields
        if f.name not in {'id', 'foto', 'verificacao', 'favorecido', 'documento_favorecido', 'fornecedor', 'comprovante'}
    ]
    q = request.GET.get('q', '').strip()
    situacao = request.GET.get('situacao', '')
    referencia = None
    filtrada = bool(q)
    if kind == 'lancamento':
        records, filtros = financial_data(request)
        referencia = mes_referencia(filtros['mes'])
        filtrada = filtrada or bool(referencia or filtros['tipo'])
    elif kind == 'membro':
        records = Membro.objects.all()
        if q:
            records = records.filter(filtro_busca_membros(q))
        if situacao in ['Ativo', 'Inativo']:
            records = records.filter(situacao=situacao)
            filtrada = True
    elif kind == 'lideranca':
        records = Lideranca.objects.all()
        tipo = request.GET.get('tipo', '')
        if q:
            records = records.filter(Q(nome__icontains=q) | Q(cargo__icontains=q) | Q(email__icontains=q))
        if tipo:
            records = records.filter(tipo=tipo)
            filtrada = True
        if situacao in ['Ativo', 'Inativo']:
            records = records.filter(situacao=situacao)
            filtrada = True
    elif kind == 'patrimonio':
        records = Patrimonio.objects.all()
        if q:
            records = records.filter(
                Q(codigo__icontains=q) | Q(nome__icontains=q) | Q(categoria__icontains=q)
                | Q(descricao__icontains=q) | Q(localizacao__icontains=q) | Q(responsavel__icontains=q)
            )
        if situacao in Patrimonio.Situacao.values:
            records = records.filter(situacao=situacao)
            filtrada = True
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    nome_arquivo = 'patrimonio.csv' if kind == 'patrimonio' else f'{kind}s.csv'
    response['Content-Disposition'] = f'attachment; filename="{nome_arquivo}"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow([f.verbose_name for f in fields])
    quantidade = 0
    for quantidade, record in enumerate(records.iterator(), start=1):
        row = []
        for field in fields:
            value = str(getattr(record, field.name))
            row.append("'" + value if value.startswith(('=', '+', '-', '@', '\t', '\r', '\n')) else value)
        writer.writerow(row)
    tipos = ExportacaoRegistrada.Tipo
    ExportacaoRegistrada.objects.create(
        usuario=request.user, tipo={
            'membro': tipos.MEMBROS, 'lideranca': tipos.LIDERANCA,
            'lancamento': tipos.FINANCEIRO, 'patrimonio': tipos.PATRIMONIO,
        }[kind],
        mes=referencia, quantidade=quantidade, filtrada=filtrada,
    )
    return response
