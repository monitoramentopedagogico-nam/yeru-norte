from django.urls import path
from . import views

urlpatterns = [
    path('painel/', views.dashboard, name='dashboard'),
    path('busca/', views.search, name='search'),
    path('lideranca/', views.leadership, name='leadership'),
    path('carteirinha/configuracao/', views.card_settings, name='card_settings'),
    path('carteirinha/imagem/<str:kind>/<int:pk>/', views.card_image, name='card_image'),
    path('membro/<int:pk>/', views.member_detail, name='member_detail'),
    path('membro/<int:pk>/situacao/', views.toggle_member_status, name='toggle_member_status'),
    path('membro/<int:pk>/carteirinha/', views.membership_card, name='membership_card'),
    path('verificar/<str:token>/', views.verify_card, name='verify_card'),
    path('', views.members, name='members'),
    path('financeiro/', views.finance, name='finance'),
    path('financeiro/fornecedores/', views.fornecedores, name='fornecedores'),
    path('financeiro/<int:pk>/recibo/', views.recibo_despesa, name='recibo_despesa'),
    path('financeiro/<int:pk>/comprovante/', views.comprovante_lancamento, name='comprovante_lancamento'),
    path('relatorios/', views.reports, name='reports'),
    path('relatorios/financeiro/fechamento/', views.fechamento_financeiro, name='fechamento_financeiro'),
    path('relatorios/financeiro/pdf/', views.relatorio_financeiro_pdf, name='relatorio_financeiro_pdf'),
    path('relatorios/financeiro/despesas-comprovantes-pdf/', views.relatorio_despesas_comprovantes_pdf, name='relatorio_despesas_comprovantes_pdf'),
    path('exportar/<str:kind>/', views.export_csv, name='export'),
    path('<str:kind>/novo/', views.edit, name='create'),
    path('<str:kind>/<int:pk>/editar/', views.edit, name='edit'),
    path('<str:kind>/<int:pk>/excluir/', views.delete, name='delete'),
]
