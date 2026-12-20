from collections import defaultdict
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.contrib.staticfiles import finders
from django.utils.formats import date_format, number_format
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Image, KeepTogether, LongTable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from pypdf import PdfReader, PdfWriter

from .models import ConfiguracaoIgreja, Lancamento
from .comprovantes import tipo_comprovante


def moeda(valor):
    return 'R$ ' + number_format(valor, decimal_pos=2, force_grouping=True)


def dados_cadastrais_igreja(igreja=None):
    igreja = igreja or ConfiguracaoIgreja.objects.order_by('pk').first()
    if not igreja:
        return []
    endereco = ' '.join(parte for parte in (igreja.endereco, igreja.numero) if parte)
    cidade = ' · '.join(parte for parte in (igreja.cep, igreja.cidade) if parte)
    linhas = (
        ('Endereço', endereco),
        ('CEP / Cidade', cidade),
        ('CNPJ', igreja.cnpj),
        ('E-mail', igreja.email),
    )
    return [f'<b>{rotulo}:</b> {escape(valor)}' for rotulo, valor in linhas if valor]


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
    igreja = ConfiguracaoIgreja.objects.order_by('pk').first()
    nome_igreja = igreja.nome if igreja else 'Igreja Yerushalaim'
    arquivo = BytesIO()
    documento = SimpleDocTemplate(
        arquivo, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=32, bottomMargin=42,
        title=f'DRE | {referencia:%m/%Y}', author=nome_igreja,
    )
    marrom = colors.HexColor('#604925')
    bege = colors.HexColor('#F3EBDD')
    linha = colors.HexColor('#E2D7C5')
    corpo = ParagraphStyle('Corpo', fontName='Helvetica', fontSize=9, leading=12)
    dados_igreja_style = ParagraphStyle(
        'DadosIgrejaDRE', parent=corpo, fontSize=8, leading=10, textColor=colors.HexColor('#625542'),
    )
    titulo = ParagraphStyle('Título', parent=corpo, fontName='Helvetica-Bold', fontSize=19, leading=24)
    subtitulo = ParagraphStyle('Subtítulo', parent=corpo, textColor=marrom, fontSize=11, leading=16)
    titulo_centralizado = ParagraphStyle('TituloRelatorioCentralizado', parent=titulo, alignment=TA_CENTER)
    subtitulo_centralizado = ParagraphStyle('SubtituloRelatorioCentralizado', parent=subtitulo, alignment=TA_CENTER)

    logo = finders.find('gestao/logo-recibo.jpg')
    largura, altura = ImageReader(logo).getSize()
    escala = 42 / max(largura, altura)
    identificacao = [Paragraph(escape(nome_igreja), subtitulo)]
    identificacao.extend(Paragraph(linha, dados_igreja_style) for linha in dados_cadastrais_igreja(igreja))
    cabecalho_igreja = Table([[
        Image(logo, width=largura * escala, height=altura * escala), identificacao,
    ]], colWidths=[76, documento.width - 76], style=[('VALIGN', (0, 0), (-1, -1), 'MIDDLE')])
    relatorio = [
        Paragraph('Demonstra\u00e7\u00e3o do Resultado (DRE)', titulo_centralizado),
        Paragraph('M\u00eas de refer\u00eancia: ' + date_format(referencia, r'F \d\e Y').capitalize(), subtitulo_centralizado),
        Paragraph('Situa\u00e7\u00e3o: ' + (fechamento.get_situacao_display() if fechamento else 'Aberto'), subtitulo_centralizado),
    ]
    if aprovacao:
        nome = aprovacao.usuario.get_full_name() or aprovacao.usuario.get_username() if aprovacao.usuario else 'Conta removida'
        data = timezone.localtime(aprovacao.data).strftime('%d/%m/%Y')
        relatorio.append(Paragraph(f'Aprovado por {escape(nome)} em {data}', subtitulo_centralizado))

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
        cabecalho_igreja, Spacer(1, 8), *relatorio, Spacer(1, 8),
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


def gerar_pdf_despesas_comprovantes(referencia, lancamentos):
    """Gera um dossiê mensal com uma página de dados e o comprovante de cada despesa."""
    igreja = ConfiguracaoIgreja.objects.order_by('pk').first()
    nome_igreja = igreja.nome if igreja else 'Igreja Yerushalaim'
    saida = BytesIO()
    escritor = PdfWriter()
    marrom = colors.HexColor('#604925')
    corpo = ParagraphStyle('DespesaCorpo', fontName='Helvetica', fontSize=10, leading=14)
    dados_igreja_style = ParagraphStyle(
        'DadosIgrejaDespesas', parent=corpo, fontSize=8, leading=10, textColor=colors.HexColor('#625542'),
    )
    titulo = ParagraphStyle('DespesaTitulo', parent=corpo, fontName='Helvetica-Bold', fontSize=19, leading=24)
    titulo_centralizado = ParagraphStyle('TituloDespesasCentralizado', parent=titulo, alignment=TA_CENTER)
    legenda = ParagraphStyle('DespesaLegenda', parent=corpo, textColor=marrom, fontSize=11, leading=16)
    mes = date_format(referencia, r'F \d\e Y').capitalize()
    logo = finders.find('gestao/logo-recibo.jpg')
    largura_logo, altura_logo = ImageReader(logo).getSize()
    escala_logo = 42 / max(largura_logo, altura_logo)

    def cabecalho(documento):
        identificacao = [Paragraph(escape(nome_igreja), legenda)]
        identificacao.extend(Paragraph(linha, dados_igreja_style) for linha in dados_cadastrais_igreja(igreja))
        return Table([[
            Image(logo, width=largura_logo * escala_logo, height=altura_logo * escala_logo),
            identificacao,
        ]], colWidths=[76, documento.width - 76], style=[
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ])

    def titulo_relatorio():
        return [Spacer(1, 4), Paragraph(f'Despesas e comprovantes \u00b7 {escape(mes)}', titulo_centralizado)]

    if not lancamentos:
        pagina = BytesIO()
        documento = SimpleDocTemplate(pagina, pagesize=A4, leftMargin=42, rightMargin=42, topMargin=42, bottomMargin=42)
        documento.build([
            cabecalho(documento), *titulo_relatorio(), Spacer(1, 8), Paragraph('Nenhuma despesa registrada neste mês.', corpo),
        ])
        pagina.seek(0)
        escritor.append(PdfReader(pagina))

    for lancamento in lancamentos:
        pagina = BytesIO()
        documento = SimpleDocTemplate(
            pagina, pagesize=A4, leftMargin=42, rightMargin=42, topMargin=42, bottomMargin=42,
            title=f'Despesas e comprovantes | {mes}', author=nome_igreja,
        )
        dados = [
            [Paragraph(f'Despesa nº {lancamento.pk}', legenda)],
            [Paragraph(f'<b>Data:</b> {lancamento.data:%d/%m/%Y}', corpo)],
            [Paragraph(f'<b>Descrição:</b> {escape(lancamento.descricao)}', corpo)],
            [Paragraph(f'<b>Categoria:</b> {escape(lancamento.categoria)}', corpo)],
            [Paragraph(f'<b>Valor:</b> {moeda(lancamento.valor)}', corpo)],
        ]
        favorecido = lancamento.fornecedor.nome if lancamento.fornecedor_id else lancamento.favorecido
        documento_favorecido = lancamento.fornecedor.documento if lancamento.fornecedor_id else lancamento.documento_favorecido
        dados.extend([
            [Paragraph(f'<b>Favorecido:</b> {escape(favorecido or "—")}', corpo)],
            [Paragraph(f'<b>CPF/CNPJ:</b> {escape(documento_favorecido or "—")}', corpo)],
        ])
        conteudo = [cabecalho(documento), *titulo_relatorio(), Spacer(1, 8), Table(dados, colWidths=[documento.width], style=[
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
            ('LINEBELOW', (0, 2), (-1, 2), 0.6, marrom),
        ])]
        tipo = None
        bytes_comprovante = None
        if lancamento.comprovante:
            try:
                with lancamento.comprovante.open('rb') as arquivo:
                    bytes_comprovante = arquivo.read()
                tipo = tipo_comprovante(BytesIO(bytes_comprovante))
                if tipo in ('image/jpeg', 'image/png'):
                    imagem = Image(BytesIO(bytes_comprovante))
                    imagem._restrictSize(documento.width, A4[1] - 170)
                    conteudo.extend([Spacer(1, 14), Paragraph('Comprovante', legenda), Spacer(1, 8), imagem])
            except (FileNotFoundError, OSError):
                tipo = 'ausente'
        if not lancamento.comprovante:
            conteudo.extend([Spacer(1, 18), Paragraph('Sem comprovante anexado.', corpo)])
        elif tipo == 'ausente':
            conteudo.extend([Spacer(1, 18), Paragraph('Arquivo do comprovante não encontrado no armazenamento.', corpo)])
        elif tipo not in ('application/pdf', 'image/jpeg', 'image/png'):
            conteudo.extend([Spacer(1, 18), Paragraph('Formato do comprovante não reconhecido.', corpo)])

        documento.build(conteudo)
        pagina.seek(0)
        escritor.append(PdfReader(pagina))
        if tipo == 'application/pdf' and bytes_comprovante:
            try:
                escritor.append(PdfReader(BytesIO(bytes_comprovante)))
            except (OSError, ValueError):
                pass

    escritor.write(saida)
    saida.seek(0)
    return saida
