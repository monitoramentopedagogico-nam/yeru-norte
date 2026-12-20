from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect
from .fechamento import conferir_mes_aberto, dados_lancamento, registrar_lancamento
from .forms import ConfiguracaoIgrejaForm, FornecedorForm, LancamentoForm, LiderancaForm, MembroForm, PatrimonioForm
from .models import CategoriaFinanceira, ConfiguracaoIgreja, ExportacaoRegistrada, Fornecedor, Lancamento, Lideranca, Membro, Patrimonio

admin.site.site_header = 'Igreja Yerushalaim'
admin.site.site_title = 'Yerushalaim'


@admin.register(Membro)
class MembroAdmin(admin.ModelAdmin):
    form = MembroForm


@admin.register(Lideranca)
class LiderancaAdmin(admin.ModelAdmin):
    form = LiderancaForm


@admin.register(ConfiguracaoIgreja)
class ConfiguracaoIgrejaAdmin(admin.ModelAdmin):
    form = ConfiguracaoIgrejaForm
    fields = ('nome', 'endereco', 'numero', 'cidade', 'cep', 'cnpj', 'email')
    list_display = ('nome', 'endereco', 'cnpj', 'email')

    def changelist_view(self, request, extra_context=None):
        configuracao = self.model.objects.order_by('pk').first()
        if configuracao:
            return redirect('admin:gestao_configuracaoigreja_change', configuracao.pk)
        return redirect('admin:gestao_configuracaoigreja_add')

    def has_add_permission(self, request):
        return not self.model.objects.exists() and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Patrimonio)
class PatrimonioAdmin(admin.ModelAdmin):
    form = PatrimonioForm
    list_display = ('codigo', 'nome', 'categoria', 'quantidade', 'localizacao', 'situacao')
    list_filter = ('situacao', 'categoria')
    search_fields = ('codigo', 'nome', 'categoria', 'localizacao', 'responsavel')


@admin.register(Fornecedor)
class FornecedorAdmin(admin.ModelAdmin):
    form = FornecedorForm
    list_display = ('nome', 'documento')
    search_fields = ('nome', 'documento')


@admin.register(CategoriaFinanceira)
class CategoriaFinanceiraAdmin(admin.ModelAdmin):
    list_display = ('nome', 'ativa')
    list_filter = ('ativa',)
    search_fields = ('nome',)


@admin.register(ExportacaoRegistrada)
class ExportacaoRegistradaAdmin(admin.ModelAdmin):
    list_display = ('data', 'usuario', 'tipo', 'mes', 'quantidade', 'filtrada')
    list_filter = ('tipo', 'data')
    list_select_related = ('usuario',)
    search_fields = ('usuario__username',)
    readonly_fields = list_display

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Lancamento)
class LancamentoAdmin(admin.ModelAdmin):
    class Formulario(LancamentoForm):
        def clean(self):
            dados = super().clean()
            if dados.get('data'):
                anterior = self.instance if self.instance.pk else None
                self.antes = dados_lancamento(anterior)
                self.fechamentos = conferir_mes_aberto(anterior.data if anterior else None, dados['data'])
            return dados

    form = Formulario
    list_display = ('descricao', 'data', 'tipo', 'categoria', 'valor', 'prestador_ou_fornecedor')
    list_filter = ('tipo', 'categoria')
    list_select_related = ('fornecedor',)
    search_fields = ('descricao', 'fornecedor__nome')

    def get_object(self, request, object_id, from_field=None):
        item = super().get_object(request, object_id, from_field)
        if item is not None and request.method == 'POST':
            return Lancamento.objects.select_for_update().filter(pk=item.pk).first()
        return item

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        registrar_lancamento(form.fechamentos, request.user, obj.pk, form.antes, dados_lancamento(obj))

    def delete_model(self, request, obj):
        fechamentos = conferir_mes_aberto(obj.data)
        pk, antes = obj.pk, dados_lancamento(obj)
        super().delete_model(request, obj)
        registrar_lancamento(fechamentos, request.user, pk, antes, {})

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        itens = list(queryset.order_by('pk').select_for_update(of=('self',)))
        fechamentos = conferir_mes_aberto(*(item.data for item in itens))
        queryset.filter(pk__in=[item.pk for item in itens]).delete()
        for item in itens:
            mes = item.data.replace(day=1)
            registrar_lancamento({mes: fechamentos[mes]}, request.user, item.pk, dados_lancamento(item), {})

    def delete_view(self, request, object_id, extra_context=None):
        try:
            return super().delete_view(request, object_id, extra_context)
        except ValidationError as erro:
            self.message_user(request, erro.messages[0], level='error')
            return redirect('admin:gestao_lancamento_changelist')

    def changelist_view(self, request, extra_context=None):
        try:
            return super().changelist_view(request, extra_context)
        except ValidationError as erro:
            self.message_user(request, erro.messages[0], level='error')
            return redirect('admin:gestao_lancamento_changelist')

    @admin.display(description='Prestador ou fornecedor', ordering='fornecedor__nome')
    def prestador_ou_fornecedor(self, lancamento):
        return lancamento.fornecedor.nome if lancamento.fornecedor else None
