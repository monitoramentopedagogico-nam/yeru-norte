from django.core.exceptions import ValidationError

from .models import FechamentoFinanceiro, HistoricoFinanceiro, Lancamento


def trancar_meses(*datas):
    meses = sorted({data.replace(day=1) for data in datas if data})
    return {
        mes: FechamentoFinanceiro.objects.select_for_update().get_or_create(mes=mes)[0]
        for mes in meses
    }


def conferir_mes_aberto(*datas):
    fechamentos = trancar_meses(*datas)
    if any(mes.situacao != FechamentoFinanceiro.Situacao.ABERTO for mes in fechamentos.values()):
        raise ValidationError('O mês está em revisão ou fechado e os lançamentos estão bloqueados.')
    return fechamentos


def dados_lancamento(item):
    if item is None:
        return {}
    campos = (
        'descricao', 'data', 'tipo', 'categoria', 'valor',
        'valor_dizimo', 'valor_oferta', 'fornecedor_id', 'comprovante',
    )
    return {campo: str(valor) if (valor := getattr(item, campo)) is not None else '' for campo in campos}


def registrar_lancamento(fechamentos, usuario, pk, antes, depois):
    if antes == depois:
        return
    acao = 'Lançamento editado' if antes and depois else 'Lançamento criado' if depois else 'Lançamento excluído'
    HistoricoFinanceiro.objects.bulk_create([
        HistoricoFinanceiro(
            fechamento=fechamento, usuario=usuario, lancamento_id=pk, acao=acao,
            antes=antes, depois=depois,
        )
        for fechamento in fechamentos.values()
    ])


def alterar_fechamento(fechamento, acao, usuario, justificativa, conciliado):
    situacao = FechamentoFinanceiro.Situacao
    transicoes = {
        'enviar': (situacao.ABERTO, situacao.REVISAO, 'Enviado para revisão'),
        'aprovar': (situacao.REVISAO, situacao.FECHADO, 'Fechamento aprovado'),
        'devolver': (situacao.REVISAO, situacao.ABERTO, 'Devolvido para ajustes'),
        'reabrir': (situacao.FECHADO, situacao.ABERTO, 'Mês reaberto'),
    }
    origem, destino, rotulo = transicoes[acao]
    if fechamento.situacao != origem:
        raise ValidationError('O status do mês mudou. Confira a situação atual antes de tentar novamente.')
    if acao == 'enviar':
        if not conciliado:
            raise ValidationError('Confirme a conferência de caixa e banco antes de enviar para revisão.')
        if not Lancamento.objects.filter(data__year=fechamento.mes.year, data__month=fechamento.mes.month).exists():
            raise ValidationError('Registre pelo menos um lançamento antes de enviar o mês para revisão.')
    if acao in ('devolver', 'reabrir') and not justificativa:
        raise ValidationError('Informe o motivo da devolução ou reabertura.')
    fechamento.situacao = destino
    fechamento.conciliado = destino != situacao.ABERTO
    fechamento.save(update_fields=['situacao', 'conciliado'])
    HistoricoFinanceiro.objects.create(fechamento=fechamento, usuario=usuario, acao=rotulo, justificativa=justificativa)
