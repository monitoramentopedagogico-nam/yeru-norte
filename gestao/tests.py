from datetime import date
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from decimal import Decimal
from .models import CategoriaFinanceira, ExportacaoRegistrada, FechamentoFinanceiro, HistoricoFinanceiro, JanelaDeLogin, Membro, Lancamento, Fornecedor, Lideranca


class GestaoTests(TestCase):
    def test_limite_de_login_compartilhado_com_o_admin(self):
        dados = {'username': self.user.username, 'password': 'senha incorreta'}
        for _ in range(8):
            self.assertEqual(self.client.post('/contas/login/', dados).status_code, 200)
        resposta = self.client.post('/admin/login/', {**dados, 'username': self.user.username.upper()})
        self.assertEqual(resposta.status_code, 429)
        self.assertGreater(int(resposta['Retry-After']), 0)
        self.assertIn('no-store', resposta['Cache-Control'])
        self.assertEqual(self.client.post('/contas/login/', {**dados, 'username': 'outra-conta'}).status_code, 200)
        JanelaDeLogin.objects.update(expira_em=timezone.now())
        self.assertRedirects(
            self.client.post('/contas/login/', {**dados, 'password': 'test-password'}), '/painel/',
        )

    @override_settings(SECURE_HSTS_SECONDS=300, SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'))
    def test_hsts_e_enviado_apenas_em_https(self):
        http = self.client.get('/contas/login/')
        https = self.client.get('/contas/login/', HTTP_X_FORWARDED_PROTO='https')
        self.assertNotIn('Strict-Transport-Security', http)
        self.assertEqual(https['Strict-Transport-Security'], 'max-age=300')

    def test_exportacao_registra_autor_tipo_e_quantidade_sem_termo_de_busca(self):
        Membro.objects.create(nome='Membro de teste', email='privado@example.com')
        self.client.force_login(self.user)
        resposta = self.client.get('/exportar/membro/', {'q': 'privado@example.com'})
        self.assertEqual(resposta.status_code, 200)
        self.assertIn('no-store', resposta['Cache-Control'])
        evento = ExportacaoRegistrada.objects.get()
        self.assertEqual(evento.usuario, self.user)
        self.assertEqual(evento.tipo, ExportacaoRegistrada.Tipo.MEMBROS)
        self.assertEqual(evento.quantidade, 1)
        self.assertTrue(evento.filtrada)
        self.assertEqual(self.client.get('/admin/gestao/exportacaoregistrada/').status_code, 403)
        self.client.force_login(get_user_model().objects.create_superuser(username='admin-auditoria'))
        self.assertContains(self.client.get('/admin/gestao/exportacaoregistrada/'), 'Membros')
        self.assertEqual(
            self.client.post(f'/admin/gestao/exportacaoregistrada/{evento.pk}/delete/', {'post': 'yes'}).status_code, 403,
        )

    def test_comprovante_financeiro_exige_acesso_ao_relatorio(self):
        dados = {'descricao': 'Despesa teste', 'data': '2026-11-27', 'tipo': 'Despesa', 'categoria': 'Outros', 'valor': '20'}
        storage = Lancamento._meta.get_field('comprovante').storage
        with TemporaryDirectory() as pasta, patch.object(storage, 'location', pasta):
            self.client.force_login(self.user)
            formulario = self.client.get('/lancamento/novo/')
            self.assertContains(formulario, 'Fotografar comprovante')
            self.assertContains(formulario, 'data-camera-input="id_comprovante"')
            self.assertContains(formulario, 'capture="environment"')
            self.assertContains(self.client.get('/membro/novo/'), 'capture="user"')
            arquivo = b'%PDF-1.4\nDocumento ficticio'
            dados['comprovante'] = SimpleUploadedFile('comprovante.pdf', arquivo)
            self.assertRedirects(self.client.post('/lancamento/novo/', dados), '/financeiro/')
            url = f'/financeiro/{Lancamento.objects.get().pk}/comprovante/'
            resposta = self.client.get(url)
            self.assertTrue(resposta['Content-Disposition'].startswith('attachment'))
            self.assertEqual(b''.join(resposta.streaming_content), arquivo)
            resposta.close()
            fechamento = self.client.get('/relatorios/financeiro/fechamento/', {'mes': '2026-11'})
            self.assertContains(fechamento, f'{url}?visualizar=1')
            resposta = self.client.get(url, {'visualizar': '1'})
            self.assertEqual(resposta['Content-Type'], 'application/pdf')
            self.assertTrue(resposta['Content-Disposition'].startswith('inline'))
            self.assertEqual(resposta['X-Content-Type-Options'], 'nosniff')
            self.assertEqual(b''.join(resposta.streaming_content), arquivo)
            resposta.close()
            secretaria = get_user_model().objects.create_user(username='secretaria')
            secretaria.groups.add(Group.objects.get(name='Secretaria'))
            self.client.force_login(secretaria)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.get(url, {'visualizar': '1'}).status_code, 403)

    def test_avisa_duplicidade_e_busca_por_apelido_e_celular(self):
        self.client.force_login(self.user)
        Membro.objects.create(nome='Cadastro anterior', email='membro@example.com')
        dados = {
            'nome': 'Cadastro novo', 'apelido': 'Nina', 'email': 'membro@example.com',
            'celular': '11912345678', 'situacao': 'Ativo', 'ingresso': '2026-11-27',
        }
        self.assertContains(self.client.post('/membro/novo/', dados), 'Salvar mesmo assim')
        self.assertEqual(Membro.objects.count(), 1)
        self.assertRedirects(self.client.post('/membro/novo/', {**dados, 'confirmar_duplicidade': 'sim'}), '/')
        self.assertContains(self.client.get('/', {'q': 'Nina'}), 'Cadastro novo')
        self.assertContains(self.client.get('/', {'q': '11912345678'}), 'Cadastro novo')

    def test_fechamento_bloqueia_lancamentos_e_registra_transicoes(self):
        tesoureiro = get_user_model().objects.create_user(username='tesoureiro')
        tesoureiro.groups.add(Group.objects.get(name='Tesouraria'))
        diretor = get_user_model().objects.create_user(username='diretor')
        diretor.groups.add(Group.objects.get(name='Diretoria'))
        url = '/relatorios/financeiro/fechamento/?mes=2026-11'
        dados = {'descricao': 'Oferta', 'data': '2026-11-27', 'tipo': 'Receita', 'categoria': 'Ofertas', 'valor': '100'}

        self.client.force_login(tesoureiro)
        self.assertRedirects(self.client.post('/lancamento/novo/', dados), '/financeiro/')
        lancamento = Lancamento.objects.get()
        edicao = f'/lancamento/{lancamento.pk}/editar/'
        self.assertRedirects(self.client.post(url, {'acao': 'enviar', 'conciliado': 'on'}), url)
        self.assertContains(self.client.get(url), 'Em revisão')
        self.assertContains(self.client.post(edicao, {**dados, 'data': '2026-12-01'}), 'lançamentos estão bloqueados')
        self.assertEqual(self.client.post(url, {'acao': 'aprovar'}).status_code, 403)

        self.client.force_login(diretor)
        self.assertRedirects(self.client.post(url, {'acao': 'aprovar'}), url)
        self.assertEqual(FechamentoFinanceiro.objects.get(mes=date(2026, 11, 1)).situacao, 'fechado')
        self.assertRedirects(self.client.post(url, {'acao': 'reabrir'}), url)
        self.assertEqual(FechamentoFinanceiro.objects.get(mes=date(2026, 11, 1)).situacao, 'fechado')

        self.client.force_login(get_user_model().objects.create_superuser(username='admin-fechamento'))
        admin_edicao = f'/admin/gestao/lancamento/{lancamento.pk}/change/'
        self.assertContains(self.client.post(admin_edicao, dados), 'lançamentos estão bloqueados')
        self.assertRedirects(
            self.client.post(f'/admin/gestao/lancamento/{lancamento.pk}/delete/', {'post': 'yes'}),
            '/admin/gestao/lancamento/',
        )
        self.assertTrue(Lancamento.objects.filter(pk=lancamento.pk).exists())

        self.client.force_login(diretor)
        self.assertRedirects(self.client.post(url, {'acao': 'reabrir', 'justificativa': 'Ajuste de conferência'}), url)
        self.client.force_login(tesoureiro)
        self.assertRedirects(self.client.post(edicao, {**dados, 'valor': '130'}), '/financeiro/')
        evento = HistoricoFinanceiro.objects.get(acao='Lançamento editado')
        self.assertEqual(Decimal(evento.antes['valor']), Decimal('100'))
        self.assertEqual(Decimal(evento.depois['valor']), Decimal('130'))
        self.assertContains(self.client.get(url), 'Ajuste de conferência')

    def test_cadastrar_novo_tipo_de_lideranca_no_admin(self):
        self.client.force_login(get_user_model().objects.create_superuser(username='admin-lideranca'))
        url = '/admin/gestao/lideranca/add/'
        self.assertContains(self.client.get(url), 'value="Diretor"')
        resposta = self.client.post(url, {
            'nome': 'Liderança Teste', 'tipo': 'Diácono', 'cargo': 'Diaconia',
            'inicio': '2026-11-27', 'situacao': 'Ativo',
        })
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(Lideranca.objects.get().tipo, 'Diácono')
        self.assertContains(self.client.get(url), 'value="Diácono"')
        self.assertContains(self.client.get('/lideranca/', {'tipo': 'Diácono'}), 'Liderança Teste')
        self.assertNotContains(self.client.get('/lideranca/', {'tipo': 'Pastor'}), 'Liderança Teste')
        self.assertContains(self.client.get('/exportar/lideranca/', {'tipo': 'Diácono'}), 'Liderança Teste')

    def test_baixar_relatorio_financeiro_mensal_em_pdf(self):
        url = '/relatorios/financeiro/pdf/'
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.user)
        self.assertContains(self.client.get('/relatorios/'), 'Mês de referência')
        self.assertEqual(self.client.get(url, {'mes': '2026-13'}).status_code, 400)
        Lancamento.objects.create(
            descricao='Dízimos e ofertas do culto', data=date(2026, 11, 10), tipo='Receita',
            categoria=Lancamento.CATEGORIA_DIZIMOS_E_OFERTAS, valor=Decimal('150.00'),
            valor_dizimo=Decimal('100.00'), valor_oferta=Decimal('50.00'),
        )
        resposta = self.client.get(url, {'mes': '2026-11'})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta['Content-Type'], 'application/pdf')
        self.assertIn('relatorio-financeiro-2026-11.pdf', resposta['Content-Disposition'])
        self.assertTrue(b''.join(resposta.streaming_content).startswith(b'%PDF-'))

    def test_registrar_e_editar_dizimos_e_ofertas_juntos(self):
        self.client.force_login(self.user)
        dados = {
            'descricao': 'Culto',
            'data': '2026-11-03',
            'tipo': 'Receita',
            'categoria': Lancamento.CATEGORIA_DIZIMOS_E_OFERTAS,
            'valor_dizimo': '1182.00',
            'valor_oferta': '35.25',
            'valor': '1.00',
        }
        url = '/lancamento/novo/'
        self.assertEqual(self.client.post(url, {**dados, 'tipo': 'Despesa'}).status_code, 200)
        self.assertEqual(self.client.post(url, {**dados, 'valor_oferta': '-1.00'}).status_code, 200)
        self.assertEqual(self.client.post(url, {**dados, 'valor_dizimo': '0', 'valor_oferta': '0'}).status_code, 200)
        self.assertFalse(Lancamento.objects.exists())

        self.assertRedirects(self.client.post(url, dados), '/financeiro/')
        lancamento = Lancamento.objects.get()
        self.assertEqual(lancamento.valor_dizimo, Decimal('1182.00'))
        self.assertEqual(lancamento.valor_oferta, Decimal('35.25'))
        self.assertEqual(lancamento.valor, Decimal('1217.25'))
        self.assertContains(self.client.get('/financeiro/?mes=2026-11'), 'Oferta R$ 35,25')

        url_editar = f'/lancamento/{lancamento.pk}/editar/'
        self.assertRedirects(self.client.post(url_editar, {**dados, 'valor_oferta': '40.00'}), '/financeiro/')
        lancamento.refresh_from_db()
        self.assertEqual(lancamento.valor, Decimal('1222.00'))
        self.assertEqual(lancamento.valor_oferta, Decimal('40.00'))

    def test_leadership_crud_filters_and_permissions(self):
        from .models import Lideranca
        self.assertEqual(self.client.get('/lideranca/').status_code, 302)
        self.client.force_login(self.user)
        payload = {'nome': 'Maria Teste', 'tipo': 'Diretor', 'cargo': 'Tesoureira', 'inicio': '2026-11-14', 'situacao': 'Ativo'}
        self.assertEqual(self.client.post('/lideranca/novo/', payload).status_code, 302)
        item = Lideranca.objects.get()
        self.assertContains(self.client.get('/lideranca/?tipo=Diretor&q=Maria'), 'Maria Teste')
        self.assertNotContains(self.client.get('/lideranca/?tipo=Pastor'), 'Maria Teste')
        payload.update(tipo='Pastor', cargo='Pastora auxiliar')
        self.assertEqual(self.client.post(f'/lideranca/{item.pk}/editar/', payload).status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.tipo, 'Pastor')
        self.assertContains(self.client.get('/exportar/lideranca/'), 'Maria Teste')
        self.assertIn('Maria Teste', self.client.get('/exportar/lideranca/?tipo=Pastor').content.decode('utf-8-sig'))
        self.assertNotIn('Maria Teste', self.client.get('/exportar/lideranca/?tipo=Diretor').content.decode('utf-8-sig'))
        self.client.get(f'/lideranca/{item.pk}/excluir/')
        self.assertTrue(Lideranca.objects.exists())
        self.client.post(f'/lideranca/{item.pk}/excluir/')
        self.assertFalse(Lideranca.objects.exists())

    def test_photo_signature_upload_and_access(self):
        import tempfile
        from io import BytesIO
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .models import ConfiguracaoCarteirinha
        def image(name):
            output = BytesIO()
            Image.new('RGB', (40, 40), 'white').save(output, format='PNG')
            return SimpleUploadedFile(name, output.getvalue(), content_type='image/png')
        with tempfile.TemporaryDirectory() as directory, self.settings(MEDIA_ROOT=directory):
            self.client.force_login(self.user)
            response = self.client.post('/membro/novo/', {'nome': 'Com foto', 'situacao': 'Ativo', 'ingresso': '2026-11-14', 'foto': image('foto.png')})
            self.assertEqual(response.status_code, 302)
            member = Membro.objects.get()
            self.assertTrue(member.foto)
            response = self.client.post('/carteirinha/configuracao/', {'nome_pastor': 'Pastor Teste', 'assinatura': image('assinatura.png')})
            self.assertEqual(response.status_code, 302)
            self.assertTrue(ConfiguracaoCarteirinha.objects.get(pk=1).assinatura)
            card = self.client.get(f'/membro/{member.pk}/carteirinha/')
            self.assertContains(card, 'Pastor Teste')
            self.assertNotContains(card, 'alt="Assinatura do pastor presidente"')
            self.assertContains(card, f'/carteirinha/imagem/foto/{member.pk}/')
            response = self.client.get(f'/carteirinha/imagem/foto/{member.pk}/')
            self.assertEqual(response.status_code, 200)
            self.assertTrue(b''.join(response.streaming_content))
            self.client.logout()
            self.assertEqual(self.client.get(f'/carteirinha/imagem/foto/{member.pk}/').status_code, 302)

    def test_carteirinha_reflete_edicao_do_pastor_na_lideranca(self):
        from .models import ConfiguracaoCarteirinha

        self.client.force_login(self.user)
        ConfiguracaoCarteirinha.objects.create(pk=1, nome_pastor='Nome anterior')
        membro = Membro.objects.create(nome='Membro Teste')
        pastor = Lideranca.objects.create(nome='Pastor Teste', tipo='Pastor', cargo='Pastor')
        url = f'/membro/{membro.pk}/carteirinha/'
        self.assertContains(self.client.get(url), 'Pastor Teste')
        pastor.nome = 'Pastor Atualizado'
        pastor.save(update_fields=['nome'])
        self.assertContains(self.client.get(url), 'Pastor Atualizado')
        Lideranca.objects.create(nome='Outro Pastor', tipo='Pastor', cargo='Pastor')
        self.assertContains(self.client.get(url), 'Nome anterior')
        pastor.cargo = 'Pastor presidente'
        pastor.save(update_fields=['cargo'])
        self.assertContains(self.client.get(url), 'Pastor Atualizado')

    def test_membership_card_and_public_verification(self):
        from django.core import signing
        from django.urls import reverse
        member = Membro.objects.create(
            nome='Membro Teste', cpf='12345678900', email='privado@example.com',
            data_nascimento=date(1990, 1, 1), estado_civil='Casado(a)',
            cep='12345-678', endereco='Rua Privada',
            numero='99', bairro='Centro', cidade='São Paulo', estado='SP',
        )
        card_url = reverse('membership_card', args=[member.pk])
        self.assertEqual(self.client.get(card_url).status_code, 302)
        self.client.force_login(self.user)
        card = self.client.get(card_url)
        self.assertContains(card, 'data:image/svg+xml;base64,')
        self.assertContains(card, 'gestao/logo-recibo.jpg')
        self.assertContains(self.client.get('/'), card_url)
        self.client.logout()
        token = signing.dumps(str(member.verificacao), salt='membership-card')
        url = reverse('verify_card', args=[token])
        response = self.client.get(url)
        self.assertContains(response, 'Membro ativo')
        self.assertContains(response, 'Membro T.')
        self.assertNotContains(response, member.nome)
        self.assertNotContains(response, str(member.pk).zfill(6))
        self.assertNotContains(response, member.cpf)
        self.assertNotContains(response, member.email)
        self.assertNotContains(response, '12345-678')
        self.assertNotContains(response, 'Rua Privada')
        self.assertNotContains(response, '01/01/1990')
        self.assertNotContains(response, 'Casado(a)')
        member.situacao = 'Inativo'
        member.save()
        self.assertContains(self.client.get(url), 'Carteirinha inativa')
        self.assertEqual(self.client.get(url.replace(token, token+'x')).status_code, 404)
        member.delete()
        self.assertEqual(self.client.get(url).status_code, 404)

    def setUp(self):
        self.user = get_user_model().objects.create_user(username='equipe', password='test-password', is_staff=True)
        self.user.groups.add(Group.objects.get(name='Equipe existente'))

    def test_perfis_isolam_busca_edicao_exportacao_e_admin(self):
        membro = Membro.objects.create(nome='Registro privado membro')
        Lancamento.objects.create(
            descricao='Registro privado financeiro', data=date(2026, 11, 27),
            tipo='Receita', categoria='Outros', valor=Decimal('15'),
        )
        casos = (
            ('Secretaria', '/membro/novo/', '/lancamento/novo/', '/exportar/lancamento/',
             'Registro privado membro', 'Registro privado financeiro'),
            ('Tesouraria', '/lancamento/novo/', f'/membro/{membro.pk}/', '/exportar/membro/',
             'Registro privado financeiro', 'Registro privado membro'),
        )
        for perfil, permitido, bloqueado, exportacao, visivel, oculto in casos:
            with self.subTest(perfil=perfil):
                usuario = get_user_model().objects.create_user(username=perfil, is_staff=True)
                usuario.groups.add(Group.objects.get(name=perfil))
                usuario.user_permissions.add(Permission.objects.get(codename='view_membro'))
                self.client.force_login(usuario)
                self.assertEqual(self.client.get(permitido).status_code, 200)
                self.assertEqual(self.client.get(bloqueado).status_code, 403)
                self.assertEqual(self.client.get(exportacao).status_code, 403)
                self.assertEqual(self.client.get('/admin/gestao/membro/').status_code, 302)
                busca = self.client.get('/busca/', {'q': 'Registro privado'})
                self.assertContains(busca, visivel)
                self.assertNotContains(busca, oculto)

        diretoria = get_user_model().objects.create_user(username='diretoria')
        diretoria.groups.add(Group.objects.get(name='Diretoria'))
        self.client.force_login(diretoria)
        self.assertRedirects(self.client.get('/painel/'), '/relatorios/')
        self.assertContains(self.client.get('/relatorios/'), 'Baixar DRE em PDF')
        self.assertEqual(self.client.get('/relatorios/financeiro/pdf/').status_code, 200)
        self.assertEqual(self.client.post('/lancamento/novo/').status_code, 403)

    def test_access_requires_login_and_staff(self):
        self.assertRedirects(self.client.get('/'), '/contas/login/?next=/')
        visitor = get_user_model().objects.create_user(username='visitante', password='test-password')
        self.client.force_login(visitor)
        for path in ['/', '/financeiro/', '/exportar/membro/', '/membro/novo/']:
            self.assertEqual(self.client.get(path).status_code, 403)

    def test_mapa_do_membro_por_cep(self):
        member = Membro.objects.create(nome='Membro Teste')
        path = f'/membro/{member.pk}/'
        self.assertEqual(self.client.get(path).status_code, 302)
        self.client.force_login(get_user_model().objects.create_user(username='visitante'))
        self.assertEqual(self.client.get(path).status_code, 403)
        self.client.force_login(self.user)

        for cep in ('01234-567', '01234567', '', 'inválido'):
            with self.subTest(cep=cep):
                member.cep = cep
                member.save(update_fields=['cep'])
                response = self.client.get(path)
                if cep in ('01234-567', '01234567'):
                    self.assertContains(
                        response,
                        'https://www.openstreetmap.org/search?query=01234-567%2C+Brasil',
                    )
                else:
                    self.assertNotContains(response, 'Ver CEP no mapa')

    def test_emitir_recibo_de_despesa(self):
        despesa = Lancamento.objects.create(
            descricao='Manutenção de teste', tipo='Despesa', categoria='Manutenção',
            valor=Decimal('1234.50'), data=date(2026, 11, 15),
        )
        receita = Lancamento.objects.create(
            descricao='Receita de teste', tipo='Receita', categoria='Ofertas', valor=Decimal('10'),
        )
        url = f'/financeiro/{despesa.pk}/recibo/'
        url_receita = f'/financeiro/{receita.pk}/recibo/'
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(get_user_model().objects.create_user(username='visitante'))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.user)

        financeiro = self.client.get('/financeiro/')
        self.assertContains(financeiro, url)
        self.assertNotContains(financeiro, url_receita)
        self.assertEqual(self.client.get(url_receita).status_code, 404)
        self.assertContains(self.client.get(url), 'Gerar recibo')

        for documento, esperado in (
            ('12345678909', '123.456.789-09'),
            ('12.345.678/0001-95', '12.345.678/0001-95'),
        ):
            with self.subTest(documento=documento):
                recibo = self.client.post(url, {
                    'favorecido': 'Recebedor Teste', 'documento': documento, 'cidade': 'Cidade Teste',
                })
                self.assertContains(recibo, 'Recebedor Teste')
                tipo = 'CNPJ' if '/' in esperado else 'CPF'
                self.assertContains(recibo, f'{tipo} {esperado}')
                self.assertContains(recibo, f'Recibo nº {despesa.pk}')
                self.assertContains(recibo, 'gestao/logo-recibo.jpg')
                self.assertContains(recibo, 'Cidade Teste, 15 de novembro de 2026')
                self.assertContains(recibo, 'R$ 1.234,50')
                self.assertContains(recibo, 'Assinatura do recebedor ou representante')
                self.assertIn('no-store', recibo['Cache-Control'])

        invalido = self.client.post(url, {'favorecido': 'Recebedor Teste', 'documento': '123'})
        self.assertContains(invalido, 'Informe um CPF ou CNPJ no formato correto.')
        self.assertNotContains(invalido, 'Imprimir / Salvar PDF')

    def test_reutilizar_fornecedor_no_lancamento_e_no_recibo(self):
        self.client.force_login(self.user)
        cadastro = {'nome': 'Fornecedor Teste', 'documento': '12345678000195'}
        self.assertRedirects(self.client.post('/fornecedor/novo/', cadastro), '/financeiro/fornecedores/')
        self.assertIn('documento', self.client.post('/fornecedor/novo/', cadastro).context['form'].errors)
        fornecedor = Fornecedor.objects.get()
        self.assertEqual(fornecedor.documento, '12.345.678/0001-95')
        self.assertContains(self.client.get('/financeiro/fornecedores/'), fornecedor.nome)
        despesa = Lancamento.objects.create(
            descricao='Serviço de teste', tipo='Despesa', categoria='Manutenção',
            valor=Decimal('150.00'),
        )
        url = f'/lancamento/{despesa.pk}/editar/'
        dados = {
            'descricao': despesa.descricao, 'tipo': despesa.tipo, 'categoria': despesa.categoria,
            'data': '2026-11-15', 'valor': '150.00', 'fornecedor': fornecedor.pk,
        }
        self.assertContains(self.client.get(url), 'Prestador de serviço ou fornecedor')
        self.assertRedirects(self.client.post(url, dados), '/financeiro/')
        despesa.refresh_from_db()
        self.assertEqual(despesa.fornecedor, fornecedor)
        url_recibo = f'/financeiro/{despesa.pk}/recibo/'
        previa = self.client.get(url_recibo)
        self.assertContains(previa, fornecedor.nome)
        self.assertNotContains(previa, 'name="favorecido"')
        recibo = self.client.post(url_recibo, {'favorecido': 'Nome manual'})
        self.assertContains(recibo, fornecedor.nome)
        self.assertContains(recibo, fornecedor.documento)
        self.assertNotContains(recibo, 'Nome manual')
        exportacao = self.client.get('/exportar/lancamento/')
        self.assertNotContains(exportacao, fornecedor.documento)

    def test_admin_cadastra_categoria_disponivel_em_lancamentos(self):
        self.client.force_login(get_user_model().objects.create_superuser(username='admin-teste'))
        url_admin = '/admin/gestao/categoriafinanceira/'
        self.assertContains(self.client.get(url_admin), 'Prebenda pastoral')
        self.assertRedirects(self.client.post(f'{url_admin}add/', {
            'nome': 'Material de escritório', 'ativa': 'on', '_save': 'Salvar',
        }), url_admin)
        url_novo = '/lancamento/novo/'
        categoria = CategoriaFinanceira.objects.get(nome='Material de escritório')
        self.assertContains(self.client.get(url_novo), categoria.nome)
        self.assertContains(self.client.get('/admin/gestao/lancamento/add/'), categoria.nome)
        dados = {
            'descricao': 'Despesa de teste', 'tipo': 'Despesa', 'categoria': categoria.nome,
            'data': '2026-11-27', 'valor': '10.00',
        }
        self.assertRedirects(self.client.post(url_novo, dados), '/financeiro/')
        lancamento = Lancamento.objects.get()
        categoria.ativa = False
        categoria.save(update_fields=['ativa'])
        self.assertNotContains(self.client.get(url_novo), categoria.nome)
        self.assertIn('categoria', self.client.post(url_novo, dados).context['form'].errors)
        self.assertRedirects(self.client.post(f'/lancamento/{lancamento.pk}/editar/', dados), '/financeiro/')

    def test_admin_gerencia_fornecedores_e_exibe_vinculo(self):
        self.client.force_login(get_user_model().objects.create_superuser(username='admin-teste'))
        inicio = self.client.get('/admin/')
        self.assertContains(inicio, '/admin/gestao/fornecedor/')
        secoes = {secao['app_label']: secao['models'] for secao in inicio.context['app_list']}
        self.assertEqual([modelo['model'] for modelo in secoes['membros']], [Membro, Lideranca])
        self.assertFalse({Membro, Lideranca} & {modelo['model'] for modelo in secoes['gestao']})
        self.assertEqual(self.client.get('/admin/gestao/membro/').status_code, 200)
        resposta = self.client.post('/admin/gestao/fornecedor/add/', {
            'nome': 'Prestador Teste', 'documento': '12345678000195', '_save': 'Salvar',
        })
        self.assertRedirects(resposta, '/admin/gestao/fornecedor/')
        fornecedor = Fornecedor.objects.get()
        self.assertEqual(fornecedor.documento, '12.345.678/0001-95')
        lancamento = Lancamento.objects.create(
            descricao='Serviço de teste', tipo='Despesa', categoria='Manutenção',
            valor=Decimal('150.00'), fornecedor=fornecedor,
        )
        self.assertContains(self.client.get('/admin/gestao/lancamento/'), fornecedor.nome)
        edicao = self.client.get(f'/admin/gestao/lancamento/{lancamento.pk}/change/')
        self.assertEqual(edicao.context['adminform'].form['fornecedor'].value(), fornecedor.pk)
        self.assertNotContains(edicao, 'name="documento_favorecido"')

    def test_member_crud_and_search(self):
        self.client.force_login(self.user)
        payload = {
            'nome': 'Ana Silva', 'situacao': 'Ativo', 'ingresso': '2026-11-14',
            'data_nascimento': '1990-05-20', 'estado_civil': 'Casado(a)',
            'apelido': 'Aninha', 'sexo': 'Feminino',
            'nacionalidade_1': 'Brasileira', 'nacionalidade_2': 'Portuguesa',
            'status_conversao': 'convertido', 'data_conversao': '1992-12-26',
            'data_batismo_aguas': '1992-05-12', 'data_batismo_espirito': '1993-03-14',
            'cep': '12345678', 'endereco': 'Rua das Flores',
            'numero': '123', 'complemento': 'Casa 2', 'bairro': 'Centro',
            'cidade': 'São Paulo', 'estado': 'sp',
        }
        self.assertEqual(self.client.post('/membro/novo/', payload).status_code, 302)
        member = Membro.objects.get()
        self.assertEqual(member.data_nascimento, date(1990, 5, 20))
        self.assertEqual(member.estado_civil, 'Casado(a)')
        self.assertEqual(member.apelido, 'Aninha')
        self.assertEqual(member.sexo, 'Feminino')
        self.assertEqual(member.nacionalidade_1, 'Brasileira')
        self.assertEqual(member.nacionalidade_2, 'Portuguesa')
        self.assertEqual(member.status_conversao, 'convertido')
        self.assertEqual(member.data_conversao, date(1992, 12, 26))
        self.assertEqual(member.data_batismo_aguas, date(1992, 5, 12))
        self.assertEqual(member.data_batismo_espirito, date(1993, 3, 14))
        self.assertTrue(member.batizado)
        self.assertContains(self.client.get(f'/membro/{member.pk}/'), '14/03/1993')
        self.assertContains(self.client.get(f'/membro/{member.pk}/editar/'), 'value="1992-12-26"')
        self.assertEqual(member.cep, '12345-678')
        self.assertEqual(member.estado, 'SP')
        self.assertContains(self.client.get('/?q=Ana'), 'Ana Silva')
        self.assertNotContains(self.client.get('/?q=Outro'), 'Ana Silva')
        payload.update(nome='Ana Souza', situacao='Inativo')
        self.client.post(f'/membro/{member.pk}/editar/', payload)
        member.refresh_from_db()
        self.assertEqual(member.nome, 'Ana Souza')
        self.client.get(f'/membro/{member.pk}/excluir/')
        self.assertTrue(Membro.objects.exists())
        self.client.post(f'/membro/{member.pk}/excluir/')
        self.assertFalse(Membro.objects.exists())

    def test_member_birth_date_and_cep_validation(self):
        self.client.force_login(self.user)
        base = {'nome': 'Validação', 'situacao': 'Ativo', 'ingresso': '2026-11-14'}
        response = self.client.post('/membro/novo/', {**base, 'data_nascimento': '2999-01-01'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data de nascimento não pode estar no futuro')
        self.assertFalse(Membro.objects.filter(nome='Validação').exists())
        response = self.client.post('/membro/novo/', {**base, 'cep': '123'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'CEP com 8 dígitos')
        self.assertFalse(Membro.objects.filter(nome='Validação').exists())

    def test_finance_decimal_totals_month_and_export(self):
        self.client.force_login(self.user)
        for kind, value, date in [('Receita', '100.15', '2026-11-01'), ('Despesa', '30.05', '2026-11-02'), ('Receita', '999.00', '2026-10-01')]:
            response = self.client.post('/lancamento/novo/', {'descricao': 'Registro', 'tipo': kind, 'categoria': 'Outros', 'valor': value, 'data': date})
            self.assertEqual(response.status_code, 302)
        response = self.client.get('/financeiro/?mes=2026-11')
        self.assertEqual(response.context['saldo'], Decimal('70.10'))
        self.assertEqual(response.context['total'], 2)
        for tipo in ('Receita', 'Despesa'):
            with self.subTest(tipo=tipo):
                filtros = f'mes=2026-11&q=Registro&tipo={tipo}'
                resposta = self.client.get(f'/financeiro/?{filtros}')
                self.assertContains(resposta, f'value="{tipo}" selected')
                self.assertEqual([item.tipo for item in resposta.context['records']], [tipo])
                self.assertEqual(resposta.context['saldo'], Decimal('70.10'))
                csv = self.client.get(f'/exportar/lancamento/?{filtros}').content.decode('utf-8-sig')
                self.assertIn('100.15' if tipo == 'Receita' else '30.05', csv)
                self.assertNotIn('30.05' if tipo == 'Receita' else '100.15', csv)
                self.assertNotIn('999.00', csv)
        self.assertEqual(self.client.get('/financeiro/?mes=2026-99').status_code, 200)
        exported = self.client.get('/exportar/lancamento/?mes=2026-11').content.decode('utf-8-sig')
        self.assertIn('100.15', exported)
        self.assertNotIn('999.00', exported)
        filtered = self.client.get('/exportar/lancamento/?mes=2026-11&q=inexistente').content.decode('utf-8-sig')
        self.assertNotIn('Registro', filtered)
        self.client.post('/lancamento/novo/', {'descricao': 'Inválido', 'tipo': 'Receita', 'categoria': 'Outros', 'valor': '-1', 'data': '2026-11-01'})
        self.assertEqual(Lancamento.objects.count(), 3)

    def test_pages_and_csrf(self):
        from django.test import Client
        self.assertContains(self.client.get('/contas/login/'), 'Entrar')
        self.assertRedirects(self.client.post('/contas/login/', {'username': 'equipe', 'password': 'test-password'}), '/painel/')
        self.client.force_login(self.user)
        for path in ['/painel/', '/relatorios/', '/membro/novo/', '/lancamento/novo/']:
            self.assertEqual(self.client.get(path).status_code, 200)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post('/membro/novo/', {'nome': 'Sem token'}).status_code, 403)

    def test_aniversariantes_do_mes(self):
        from unittest.mock import patch

        self.client.force_login(self.user)
        primeiro = Membro.objects.create(nome='Primeiro', data_nascimento=date(2000, 11, 1))
        segundo = Membro.objects.create(nome='Segundo', data_nascimento=date(1980, 11, 20))
        Membro.objects.create(nome='Outro mês', data_nascimento=date(1990, 10, 1))
        Membro.objects.create(nome='Inativo', situacao='Inativo', data_nascimento=date(1990, 11, 1))
        Membro.objects.create(nome='Sem data')
        with patch('gestao.views.timezone.localdate', return_value=date(2026, 11, 27)):
            resposta = self.client.get('/painel/')
        self.assertContains(resposta, 'Aniversariantes do mês')
        self.assertEqual(list(resposta.context['aniversariantes']), [primeiro, segundo])

    def test_dashboard_and_member_profile(self):
        member = Membro.objects.create(
            nome='Perfil Teste', email='perfil@example.com', ministerio='Louvor',
            data_nascimento=date(1990, 5, 20), estado_civil='Casado(a)',
            cep='12345-678', endereco='Rua das Flores',
            numero='123', complemento='Casa 2', bairro='Centro', cidade='São Paulo', estado='SP',
        )
        self.assertEqual(self.client.get('/painel/').status_code, 302)
        self.client.force_login(self.user)
        dashboard = self.client.get('/painel/')
        self.assertContains(dashboard, 'gestao/logo-recibo.jpg')
        self.assertContains(dashboard, 'Painel')
        self.assertContains(dashboard, 'Perfil Teste')
        self.assertContains(dashboard, 'Balanço dos últimos seis meses')
        self.assertEqual(len(dashboard.context['serie_financeira']), 6)
        profile = self.client.get(f'/membro/{member.pk}/')
        self.assertContains(profile, 'Informações do membro')
        self.assertContains(profile, 'perfil@example.com')
        self.assertContains(profile, 'Louvor')
        self.assertContains(profile, 'Dados pessoais')
        self.assertContains(profile, '20/05/1990')
        self.assertContains(profile, 'Casado(a)')
        self.assertContains(profile, '12345-678')
        self.assertContains(profile, 'Rua das Flores, 123')
        self.assertContains(profile, 'Casa 2')
        self.assertContains(profile, f'/membro/{member.pk}/carteirinha/')
        self.assertEqual(self.client.get('/membro/999999/').status_code, 404)

    def test_global_search_and_member_status_toggle(self):
        from .models import Lideranca
        member = Membro.objects.create(nome='Busca Membro', email='busca@example.com')
        Lideranca.objects.create(nome='Busca Pastor', tipo='Pastor', cargo='Pastor auxiliar')
        Lancamento.objects.create(descricao='Oferta Busca', tipo='Receita', categoria='Ofertas', valor=Decimal('50.00'))
        self.client.force_login(self.user)

        response = self.client.get('/busca/?q=Busca')
        self.assertContains(response, 'Busca Membro')
        self.assertContains(response, 'Busca Pastor')
        self.assertContains(response, 'Oferta Busca')
        self.assertContains(self.client.get(f'/busca/?q={member.pk}'), 'Busca Membro')

        Membro.objects.create(nome='Outro Cadastro')
        exported = self.client.get('/exportar/membro/?q=Busca').content.decode('utf-8-sig')
        self.assertIn('Busca Membro', exported)
        self.assertNotIn('Outro Cadastro', exported)

        toggle_url = f'/membro/{member.pk}/situacao/'
        self.assertEqual(self.client.get(toggle_url).status_code, 405)
        self.assertRedirects(self.client.post(toggle_url), f'/membro/{member.pk}/')
        member.refresh_from_db()
        self.assertEqual(member.situacao, 'Inativo')
        self.client.post(toggle_url)
        member.refresh_from_db()
        self.assertEqual(member.situacao, 'Ativo')

    def test_member_list_pagination(self):
        Membro.objects.bulk_create([Membro(nome=f'Membro {index:02d}') for index in range(21)])
        self.client.force_login(self.user)
        first_page = self.client.get('/')
        self.assertContains(first_page, 'Página 1 de 2')
        self.assertNotContains(first_page, 'Membro 20')
        second_page = self.client.get('/?page=2')
        self.assertContains(second_page, 'Página 2 de 2')
        self.assertContains(second_page, 'Membro 20')
