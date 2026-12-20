from decimal import Decimal
import uuid
from django.conf import settings
from django.core.validators import MinValueValidator
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.utils import timezone


def armazenamento_comprovantes():
    return FileSystemStorage(location=settings.BASE_DIR / 'private_media')


class Membro(models.Model):
    foto = models.ImageField(upload_to='membros/', blank=True)
    verificacao = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nome = models.CharField(max_length=180)
    apelido = models.CharField(max_length=100, blank=True)
    sexo = models.CharField(
        max_length=9, blank=True,
        choices=[('', 'Não informado'), ('Masculino', 'Masculino'), ('Feminino', 'Feminino')],
    )
    data_nascimento = models.DateField('data de nascimento', null=True, blank=True)
    estado_civil = models.CharField('estado civil', max_length=20, blank=True, choices=[
        ('Solteiro(a)', 'Solteiro(a)'),
        ('Casado(a)', 'Casado(a)'),
        ('União estável', 'União estável'),
        ('Divorciado(a)', 'Divorciado(a)'),
        ('Separado(a)', 'Separado(a)'),
        ('Viúvo(a)', 'Viúvo(a)'),
    ])
    nacionalidade_1 = models.CharField('nacionalidade 1', max_length=100, blank=True)
    nacionalidade_2 = models.CharField('nacionalidade 2', max_length=100, blank=True)
    email = models.EmailField(blank=True)
    celular = models.CharField(max_length=25, blank=True)
    cep = models.CharField('CEP', max_length=9, blank=True)
    endereco = models.CharField('endereço', max_length=180, blank=True)
    numero = models.CharField('número', max_length=20, blank=True)
    complemento = models.CharField('complemento', max_length=100, blank=True)
    bairro = models.CharField('bairro', max_length=100, blank=True)
    cidade = models.CharField('cidade', max_length=100, blank=True)
    estado = models.CharField('UF', max_length=2, blank=True)
    cpf = models.CharField('CPF', max_length=14, blank=True)
    ministerio = models.CharField('ministério', max_length=100, blank=True)
    situacao = models.CharField('situação', max_length=10, choices=[('Ativo', 'Ativo'), ('Inativo', 'Inativo')], default='Ativo')
    batizado = models.BooleanField(default=False)
    status_conversao = models.CharField(
        'status de conversão', max_length=20, blank=True,
        choices=[('', 'Não informado'), ('convertido', 'Convertido(a)'), ('nao_convertido', 'Não convertido(a)')],
    )
    data_conversao = models.DateField('data de conversão', null=True, blank=True)
    data_batismo_aguas = models.DateField('data de batismo nas águas', null=True, blank=True)
    data_batismo_espirito = models.DateField('data de batismo no Espírito Santo', null=True, blank=True)
    ingresso = models.DateField('data de ingresso', default=timezone.localdate)

    class Meta:
        ordering = ['nome']

    def __str__(self):
        return self.nome


class Fornecedor(models.Model):
    nome = models.CharField('nome ou razão social', max_length=180)
    documento = models.CharField('CPF ou CNPJ', max_length=18, unique=True)

    class Meta:
        ordering = ['nome', 'pk']
        verbose_name = 'prestador ou fornecedor'
        verbose_name_plural = 'prestadores e fornecedores'

    def __str__(self):
        return f'{self.nome} ({self.documento})'


class Patrimonio(models.Model):
    class Situacao(models.TextChoices):
        EM_USO = 'Em uso', 'Em uso'
        MANUTENCAO = 'Em manutenção', 'Em manutenção'
        BAIXADO = 'Baixado', 'Baixado'

    codigo = models.CharField('código patrimonial', max_length=50, blank=True, null=True, unique=True, default=None)
    nome = models.CharField('nome do bem', max_length=180)
    foto = models.ImageField('foto do bem', upload_to='patrimonio/', blank=True)
    categoria = models.CharField('categoria', max_length=80, blank=True)
    descricao = models.TextField('descrição', blank=True)
    quantidade = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    data_aquisicao = models.DateField('data de aquisição', null=True, blank=True)
    valor_aquisicao = models.DecimalField(
        'valor de aquisição', max_digits=12, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal('0'))],
    )
    localizacao = models.CharField('localização', max_length=150, blank=True)
    responsavel = models.CharField('responsável', max_length=180, blank=True)
    situacao = models.CharField(max_length=20, choices=Situacao.choices, default=Situacao.EM_USO)
    observacoes = models.TextField('observações', blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['nome', 'pk']
        verbose_name = 'bem patrimonial'
        verbose_name_plural = 'patrimônio da igreja'

    def save(self, *args, **kwargs):
        novo = self._state.adding
        if novo:
            self.codigo = None
            super().save(*args, **kwargs)
        if not self.codigo:
            base = f'PAT-{self.pk:06d}'
            codigo = base
            sufixo = 1
            while type(self).objects.filter(codigo=codigo).exclude(pk=self.pk).exists():
                codigo = f'{base}-{sufixo}'
                sufixo += 1
            self.codigo = codigo
            super().save(update_fields=['codigo'])
        elif not novo:
            super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.codigo} · {self.nome}' if self.codigo else self.nome


class CategoriaFinanceira(models.Model):
    nome = models.CharField(max_length=80, unique=True)
    ativa = models.BooleanField(default=True)

    class Meta:
        ordering = ['nome']
        verbose_name = 'categoria financeira'
        verbose_name_plural = 'categorias financeiras'

    def __str__(self):
        return self.nome


class Lancamento(models.Model):
    CATEGORIA_DIZIMOS_E_OFERTAS = 'Dízimos e ofertas'

    descricao = models.CharField('descrição', max_length=180)
    data = models.DateField(default=timezone.localdate)
    tipo = models.CharField(max_length=7, choices=[('Receita', 'Receita'), ('Despesa', 'Despesa')])
    categoria = models.CharField(max_length=80)
    valor = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    valor_dizimo = models.DecimalField(
        'valor do dízimo', max_digits=12, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal('0'))],
    )
    valor_oferta = models.DecimalField(
        'valor da oferta', max_digits=12, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal('0'))],
    )
    favorecido = models.CharField('prestador de serviço ou fornecedor', max_length=180, blank=True)
    documento_favorecido = models.CharField('CPF ou CNPJ do prestador ou fornecedor', max_length=18, blank=True)
    fornecedor = models.ForeignKey(
        Fornecedor, verbose_name='prestador de serviço ou fornecedor',
        null=True, blank=True, on_delete=models.PROTECT,
    )
    comprovante = models.FileField(
        upload_to='comprovantes/%Y/%m/', storage=armazenamento_comprovantes, blank=True,
    )

    class Meta:
        ordering = ['-data', '-pk']
        constraints = [models.CheckConstraint(condition=models.Q(valor__gt=0), name='valor_positivo')]

    def __str__(self):
        return self.descricao


class FechamentoFinanceiro(models.Model):
    class Situacao(models.TextChoices):
        ABERTO = 'aberto', 'Aberto'
        REVISAO = 'revisao', 'Em revisão'
        FECHADO = 'fechado', 'Fechado'

    mes = models.DateField(unique=True)
    situacao = models.CharField(max_length=8, choices=Situacao.choices, default=Situacao.ABERTO)
    conciliado = models.BooleanField(default=False)


class HistoricoFinanceiro(models.Model):
    fechamento = models.ForeignKey(FechamentoFinanceiro, on_delete=models.PROTECT, related_name='historico')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    data = models.DateTimeField(auto_now_add=True)
    acao = models.CharField(max_length=100)
    justificativa = models.TextField(blank=True)
    lancamento_id = models.PositiveBigIntegerField(null=True, blank=True)
    antes = models.JSONField(default=dict, blank=True)
    depois = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['-data', '-pk']


class JanelaDeLogin(models.Model):
    chave = models.CharField(max_length=64, primary_key=True)
    expira_em = models.DateTimeField(db_index=True)
    tentativas = models.PositiveSmallIntegerField(default=0)


class ExportacaoRegistrada(models.Model):
    class Tipo(models.TextChoices):
        MEMBROS = 'membros', 'Membros · CSV'
        LIDERANCA = 'lideranca', 'Liderança · CSV'
        FINANCEIRO = 'financeiro', 'Financeiro · CSV'
        DRE = 'dre', 'DRE · PDF'
        DESPESAS_PDF = 'despesas_pdf', 'Despesas e comprovantes · PDF'
        PATRIMONIO = 'patrimonio', 'Patrimônio · CSV'

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    data = models.DateTimeField('data e hora', auto_now_add=True)
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    mes = models.DateField('mês de referência', null=True, blank=True)
    quantidade = models.PositiveIntegerField('quantidade de registros')
    filtrada = models.BooleanField('exportação filtrada', default=False)

    class Meta:
        ordering = ['-data', '-pk']
        verbose_name = 'exportação registrada'
        verbose_name_plural = 'exportações registradas'

    def __str__(self):
        return self.get_tipo_display()


class ConfiguracaoCarteirinha(models.Model):
    nome_pastor = models.CharField('nome do pastor presidente', max_length=180, blank=True)
    assinatura = models.ImageField('assinatura do pastor presidente', upload_to='assinaturas/', blank=True)

    def __str__(self):
        return 'Configuração da carteirinha'


class ConfiguracaoIgreja(models.Model):
    nome = models.CharField('nome da igreja', max_length=180, default='Igreja Yerushalaim')
    endereco = models.CharField('endereço', max_length=250, blank=True)
    numero = models.CharField('número', max_length=20, blank=True)
    cidade = models.CharField('cidade', max_length=100, blank=True)
    cep = models.CharField('CEP', max_length=9, blank=True)
    cnpj = models.CharField('CNPJ', max_length=18, blank=True)
    email = models.EmailField('e-mail', blank=True)

    class Meta:
        verbose_name = 'dados da igreja'
        verbose_name_plural = 'dados da igreja'

    def __str__(self):
        return self.nome


class Lideranca(models.Model):
    TIPOS_PADRAO = {'Diretor': 'Diretor(a)', 'Pastor': 'Pastor(a)'}

    nome = models.CharField(max_length=180)
    tipo = models.CharField(max_length=80)
    cargo = models.CharField('cargo / função', max_length=120)
    membro = models.ForeignKey(Membro, verbose_name='membro vinculado (opcional)', null=True, blank=True, on_delete=models.SET_NULL)
    email = models.EmailField(blank=True)
    celular = models.CharField(max_length=25, blank=True)
    inicio = models.DateField('início do exercício', default=timezone.localdate)
    situacao = models.CharField('situação', max_length=10, choices=[('Ativo', 'Ativo'), ('Inativo', 'Inativo')], default='Ativo')
    observacoes = models.TextField('observações', blank=True)

    class Meta:
        ordering = ['tipo', 'nome']
        verbose_name = 'liderança'
        verbose_name_plural = 'lideranças'

    def __str__(self):
        return f'{self.nome} — {self.cargo}'

    def get_tipo_display(self):
        return self.TIPOS_PADRAO.get(self.tipo, self.tipo)

    @classmethod
    def tipos_disponiveis(cls):
        tipos = cls.TIPOS_PADRAO.copy()
        for tipo in cls.objects.order_by('tipo').values_list('tipo', flat=True).distinct():
            tipos.setdefault(tipo, tipo)
        return tipos
