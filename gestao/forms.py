import re
from decimal import Decimal

from django import forms
from django.utils import timezone
from .comprovantes import tipo_comprovante

from .models import CategoriaFinanceira, Membro, Lancamento, ConfiguracaoCarteirinha, ConfiguracaoIgreja, Lideranca, Fornecedor, Patrimonio


class TipoLiderancaInput(forms.TextInput):
    template_name = 'gestao/widgets/tipo_lideranca.html'

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        widget = context['widget']
        widget['attrs']['list'] = f'{widget["attrs"].get("id", name)}_opcoes'
        widget['opcoes'] = self.opcoes
        return context


class LiderancaForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tipos = Lideranca.tipos_disponiveis()
        campo = self.fields['tipo']
        campo.widget.opcoes = self.tipos.items()
        campo.help_text = 'Escolha um tipo existente ou digite um novo. O novo tipo fica disponível ao salvar o cadastro.'

    def clean_tipo(self):
        tipo = self.cleaned_data['tipo']
        for valor, rotulo in self.tipos.items():
            if tipo.casefold() in (valor.casefold(), rotulo.casefold()):
                return valor
        return tipo

    class Meta:
        model = Lideranca
        fields = '__all__'
        widgets = {'tipo': TipoLiderancaInput, 'inicio': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}), 'observacoes': forms.Textarea(attrs={'rows': 3, 'style': 'width:100%'})}


class ImageUploadMixin:
    def clean(self):
        data = super().clean()
        for field in ['foto', 'assinatura']:
            image = self.files.get(field)
            if image and (image.size > 5 * 1024 * 1024 or getattr(image, 'image', None) and image.image.format not in ['JPEG', 'PNG', 'WEBP']):
                self.add_error(field, 'Envie uma imagem JPG, PNG ou WebP de até 5 MB.')
        return data


class MembroForm(ImageUploadMixin, forms.ModelForm):
    class Meta:
        model = Membro
        fields = '__all__'
        widgets = {
            'ingresso': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'data_nascimento': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'data_conversao': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'data_batismo_aguas': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'data_batismo_espirito': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'cep': forms.TextInput(attrs={'inputmode': 'numeric', 'maxlength': '9', 'placeholder': '00000-000'}),
            'estado': forms.TextInput(attrs={'maxlength': '2', 'placeholder': 'UF'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['estado_civil'].choices = [('', 'Não informado')] + [
            (value, label) for value, label in self.fields['estado_civil'].choices if value
        ]

    def clean_cep(self):
        cep = self.cleaned_data.get('cep', '').strip()
        digits = re.sub(r'\D', '', cep)
        if not digits:
            return ''
        if len(digits) != 8:
            raise forms.ValidationError('Informe um CEP com 8 dígitos.')
        return f'{digits[:5]}-{digits[5:]}'

    def clean(self):
        dados = super().clean()
        if dados.get('data_batismo_aguas'):
            dados['batizado'] = True
        return dados

    def clean_estado(self):
        return self.cleaned_data.get('estado', '').strip().upper()

    def clean_data_nascimento(self):
        data = self.cleaned_data.get('data_nascimento')
        if data and data > timezone.localdate():
            raise forms.ValidationError('A data de nascimento não pode estar no futuro.')
        return data


class ConfiguracaoCarteirinhaForm(ImageUploadMixin, forms.ModelForm):
    class Meta:
        model = ConfiguracaoCarteirinha
        fields = ['nome_pastor', 'assinatura']


class DocumentoFiscalField(forms.CharField):
    def clean(self, value):
        documento = super().clean(value).upper()
        if not documento:
            return documento
        cpf = re.fullmatch(r'([0-9]{3})\.?([0-9]{3})\.?([0-9]{3})-?([0-9]{2})', documento)
        if cpf:
            return f'{cpf[1]}.{cpf[2]}.{cpf[3]}-{cpf[4]}'
        cnpj = re.fullmatch(r'([A-Z0-9]{2})\.?([A-Z0-9]{3})\.?([A-Z0-9]{3})/?([A-Z0-9]{4})-?([0-9]{2})', documento)
        if cnpj:
            return f'{cnpj[1]}.{cnpj[2]}.{cnpj[3]}/{cnpj[4]}-{cnpj[5]}'
        raise forms.ValidationError('Informe um CPF ou CNPJ no formato correto.')


class ReciboDespesaForm(forms.Form):
    favorecido = forms.CharField(label='Nome ou razão social', max_length=180)
    documento = DocumentoFiscalField(label='CPF ou CNPJ', max_length=18)
    cidade = forms.CharField(label='Cidade da assinatura', max_length=100, required=False)


class FornecedorForm(forms.ModelForm):
    documento = DocumentoFiscalField(label='CPF ou CNPJ', max_length=18)

    class Meta:
        model = Fornecedor
        fields = ['nome', 'documento']


class ConfiguracaoIgrejaForm(forms.ModelForm):
    cnpj = DocumentoFiscalField(label='CNPJ', max_length=18, required=False)

    class Meta:
        model = ConfiguracaoIgreja
        fields = ['nome', 'endereco', 'numero', 'cidade', 'cep', 'cnpj', 'email']
        widgets = {'cep': forms.TextInput(attrs={'inputmode': 'numeric', 'maxlength': '9', 'placeholder': '00000-000'})}

    def clean_cep(self):
        cep = self.cleaned_data.get('cep', '').strip()
        digits = re.sub(r'\D', '', cep)
        if not digits:
            return ''
        if len(digits) != 8:
            raise forms.ValidationError('Informe um CEP com 8 dígitos.')
        return f'{digits[:5]}-{digits[5:]}'

    def clean_cnpj(self):
        cnpj = self.cleaned_data['cnpj']
        if cnpj and '/' not in cnpj:
            raise forms.ValidationError('Informe um CNPJ válido.')
        return cnpj


class PatrimonioForm(ImageUploadMixin, forms.ModelForm):
    class Meta:
        model = Patrimonio
        fields = [
            'nome', 'foto', 'categoria', 'descricao', 'quantidade', 'data_aquisicao',
            'valor_aquisicao', 'localizacao', 'responsavel', 'situacao', 'observacoes',
        ]
        widgets = {
            'data_aquisicao': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'foto': forms.ClearableFileInput(attrs={'accept': 'image/jpeg,image/png,image/webp'}),
            'descricao': forms.Textarea(attrs={'rows': 3, 'style': 'width:100%'}),
            'observacoes': forms.Textarea(attrs={'rows': 3, 'style': 'width:100%'}),
            'quantidade': forms.NumberInput(attrs={'min': '1', 'step': '1'}),
            'valor_aquisicao': forms.NumberInput(attrs={'min': '0', 'step': '0.01'}),
        }


class LancamentoForm(forms.ModelForm):
    categoria = forms.ChoiceField(label='Categoria')

    class Media:
        js = ['gestao/lancamento.js']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        nomes = list(CategoriaFinanceira.objects.filter(ativa=True).values_list('nome', flat=True))
        atual = self.instance.categoria
        conjunta = Lancamento.CATEGORIA_DIZIMOS_E_OFERTAS
        nomes = list(dict.fromkeys([conjunta, *nomes, *([atual] if atual else [])]))
        self.fields['categoria'].choices = [('', 'Selecione uma categoria'), *((nome, nome) for nome in nomes)]
        self.fields['categoria'].widget.attrs['data-categoria-conjunta'] = conjunta
        self.fields['valor'].required = False
        self.fields['valor'].help_text = 'Para dízimos e ofertas juntos, o sistema soma os dois valores.'

    def clean(self):
        dados = super().clean()
        if dados.get('categoria') == Lancamento.CATEGORIA_DIZIMOS_E_OFERTAS:
            if dados.get('tipo') != 'Receita':
                self.add_error('categoria', 'Selecione essa categoria apenas para receitas.')
            if not self.has_error('valor_dizimo') and not self.has_error('valor_oferta'):
                dizimo = dados.get('valor_dizimo') or Decimal('0.00')
                oferta = dados.get('valor_oferta') or Decimal('0.00')
                total = dizimo + oferta
                if total <= 0:
                    self.add_error('valor_dizimo', 'Informe um valor positivo para o dízimo ou para a oferta.')
                elif total >= Decimal('10000000000'):
                    self.add_error('valor_dizimo', 'O total pode ser de até R$ 9.999.999.999,99.')
                else:
                    dados.update(valor=total, valor_dizimo=dizimo, valor_oferta=oferta)
        else:
            if dados.get('valor') is None and not self.has_error('valor'):
                self.add_error('valor', 'Informe o valor do lançamento.')
            dados.update(valor_dizimo=None, valor_oferta=None)
        return dados

    class Meta:
        model = Lancamento
        fields = ['descricao', 'data', 'tipo', 'categoria', 'valor', 'valor_dizimo', 'valor_oferta', 'fornecedor', 'comprovante']
        widgets = {
            'data': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'valor': forms.NumberInput(attrs={'step': '0.01', 'min': '0.01'}),
            'valor_dizimo': forms.NumberInput(attrs={'step': '0.01', 'min': '0'}),
            'valor_oferta': forms.NumberInput(attrs={'step': '0.01', 'min': '0'}),
            'comprovante': forms.FileInput(attrs={'accept': '.pdf,.jpg,.jpeg,.png'}),
        }

    def clean_comprovante(self):
        arquivo = self.files.get(self.add_prefix('comprovante'))
        if arquivo:
            if arquivo.size > 5 * 1024 * 1024 or not tipo_comprovante(arquivo):
                raise forms.ValidationError('Envie um comprovante em PDF, JPG ou PNG de até 5 MB.')
        return self.cleaned_data.get('comprovante')
