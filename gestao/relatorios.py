from collections import defaultdict
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.contrib.staticfiles import finders
from django.utils.formats import date_format, number_format
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Image, KeepTogether, LongTable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import Lancamento


def moeda(valor):
    return 'R$ ' + number_format(valor, decimal_pos=2, force_grouping=True)


def apurar_resultado(lancamentos):
    receitas = defaultdict(Decimal)
    despesas = defaultdict(Decimal)
    for lancamento in lancamentos:
        if lancamento.tipo == 'Despesa':
            despesas[lancamento.categoria] += lancamento.valor
        elif (
            lancamento.categoria == Lancamento.CATEGORIA_DIZIMOS_E_OFERTAS
            and lancamento.valor_dizimo is not None
            and lancamento.valor_oferta is not None
        ):
            receitas['Dízimos'] += lancamento.valor_dizimo
            receitas['Ofertas'] += lancamento.valor_oferta
        else:
            receitas[lancamento.categoria] += lancamento.valor
    return receitas, despesas


def gerar_pdf_financeiro(referencia, lancamentos, fechamento=None, aprovacao=None):
    arquivo = BytesIO()
    documento = SimpleDocTemplate(
        arquivo, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=32, bottomMargin=42,
        title=f'DRE | {referencia:%m/%Y}', author='Igreja Yerushalaim',
    )
    marrom = colors.HexColor('#604925')
    bege = colors.HexColor('#F3EBDD')
    linha = colors.HexColor('#E2D7C5')
    corpo = ParagraphStyle('Corpo', fontName='Helvetica', fontSize=9, leading=12)
    titulo = ParagraphStyle('Título', parent=corpo, fontName='Helvetica-Bold', fontSize=19, leading=24)
    subtitulo = ParagraphStyle('Subtítulo', parent=corpo, textColor=marrom, fontSize=11, leading=16)

    logo = finders.find('gestao/logo-recibo.jpg')
    largura, altura = ImageReader(logo).getSize()
    escala = 58 / max(largura, altura)
    identificacao = [
        Paragraph('Igreja Yerushalaim', subtitulo),
        Paragraph('Demonstração do Resultado (DRE)', titulo),
        Paragraph('Mês de referência: ' + date_format(referencia, r'F \d\e Y').capitalize(), subtitulo),
        Paragraph('Situação: ' + (fechamento.get_situacao_display() if fechamento else 'Aberto'), subtitulo),
    ]
    if aprovacao:
        nome = aprovacao.usuario.get_full_name() or aprovacao.usuario.get_username() if aprovacao.usuario else 'Conta removida'
        data = timezone.localtime(aprovacao.data).strftime('%d/%m/%Y')
        identificacao.append(Paragraph(f'Aprovado por {escape(nome)} em {data}', subtitulo))
    cabecalho = Table([[
        Image(logo, width=largura * escala, height=altura * escala), identificacao,
    ]], colWidths=[76, documento.width - 76], style=[('VALIGN', (0, 0), (-1, -1), 'MIDDLE')])

    receitas, despesas = apurar_resultado(lancamentos)
    total_receitas = sum(receitas.values(), Decimal('0'))
    total_despesas = sum(despesas.values(), Decimal('0'))
    resultado = total_receitas - total_despesas
    if resultado > 0:
        rotulo_resultado = 'Superávit do mês'
    elif resultado < 0:
        rotulo_resultado = 'Déficit do mês'
    else:
        rotulo_resultado = 'Resultado do mês'

    linhas = [['Descrição', 'Valor']]
    estilo = [
        ('BACKGROUND', (0, 0), (-1, 0), marrom),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ALIGN', (-1, 0), (-1, -1), 'RIGHT'),
        ('TOPPADDING', (0, 0), (-1, -1), 7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ('LINEBELOW', (0, 1), (-1, -1), 0.4, linha),
    ]
    for secao, categorias, total in (
        ('Receitas', receitas, total_receitas),
        ('Despesas', despesas, total_despesas),
    ):
        inicio = len(linhas)
        linhas.append([secao, ''])
        linhas.extend(
            [Paragraph(escape(categoria), corpo), moeda(valor)]
            for categoria, valor in sorted(categorias.items(), key=lambda item: item[0].casefold())
        )
        fim = len(linhas)
        linhas.append([f'Total de {secao.lower()}', moeda(total)])
        estilo.extend([
            ('BACKGROUND', (0, inicio), (-1, inicio), bege),
            ('FONTNAME', (0, inicio), (-1, inicio), 'Helvetica-Bold'),
            ('FONTNAME', (0, fim), (-1, fim), 'Helvetica-Bold'),
            ('NOSPLIT', (0, inicio), (-1, inicio + 1)),
            ('NOSPLIT', (0, fim - 1), (-1, fim)),
        ])

    linhas.append([rotulo_resultado, moeda(resultado)])
    estilo.extend([
        ('BACKGROUND', (0, -1), (-1, -1), marrom),
        ('TEXTCOLOR', (0, -1), (-1, -1), colors.white),
        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
        ('NOSPLIT', (0, len(linhas) - 2), (-1, len(linhas) - 1)),
    ])
    conteudo = [
        cabecalho, Spacer(1, 18),
        LongTable(linhas, colWidths=[documento.width - 132, 132], repeatRows=1, style=TableStyle(estilo)),
    ]
    if not receitas and not despesas:
        conteudo.extend([Spacer(1, 10), Paragraph('Nenhum lançamento no mês de referência.', corpo)])

    assinaturas = Table(
        [['Pastor presidente', '', 'Diretor financeiro']],
        colWidths=[170, 48, 170],
        style=[
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('LINEABOVE', (0, 0), (0, 0), 0.6, marrom),
            ('LINEABOVE', (2, 0), (2, 0), 0.6, marrom),
        ],
    )
    conteudo.append(KeepTogether([Spacer(1, 56), assinaturas]))

    def numerar_pagina(canvas, doc):
        canvas.setFont('Helvetica', 8)
        canvas.setFillColor(marrom)
        canvas.drawRightString(A4[0] - doc.rightMargin, 24, f'Página {doc.page}')

    documento.build(conteudo, onFirstPage=numerar_pagina, onLaterPages=numerar_pagina)
    arquivo.seek(0)
    return arquivo
