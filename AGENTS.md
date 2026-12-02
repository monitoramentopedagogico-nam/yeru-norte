# AGENTS.md — Igreja Yerushalaim

Instruções para agentes de código que trabalham neste repositório. Leia este arquivo e o `README.md` antes de alterar o projeto. Comunique-se, escreva comentários, textos de interface e documentação em **português (pt-BR)**, salvo pedido explícito em contrário.

## 1. Visão geral

Sistema web de gestão da Igreja Yerushalaim, construído em Django com um único app de negócio (`gestao`).

- Gerencia membros, liderança (diretores e pastores) e lançamentos financeiros.
- Oferece busca, filtros, resumo financeiro, relatórios e exportação CSV.
- Emite carteirinhas com QR Code e verificação pública do cadastro.
- Exige login e restringe o acesso interno a usuários com `is_staff` ("membro da equipe").
- Usa SQLite como banco padrão e armazena fotos/assinaturas em `media/`.
- Toda a interface e os nomes de domínio estão em português.

Os dados incluem informações pessoais (CPF, e-mail, celular, foto). Trate-os como sensíveis: não os exponha em rotas públicas, logs, testes de exemplo ou commits.

## 2. Stack e restrições

- Python 3.12 ou superior.
- Django `>=6.0.1,<6.1`.
- `qrcode >=8.2,<9` e Pillow `>=12.1,<13`.
- SQLite (`db.sqlite3`), configurado em `config/settings.py`.
- Não há Node.js, npm ou etapa de build. Não introduza bundlers/frameworks de front-end sem solicitação.
- A pasta `dist/` é o protótipo estático legado. A aplicação Django usa `gestao/static/gestao/app.css` para o tema e `dist/camera.js` para a captura de fotos; `dist/index.html`, `app.js` e `style.css` pertencem apenas ao protótipo.
- `.openai/hosting.json` descreve a hospedagem estática do protótipo e não é usada pelo Django. A aplicação exige hospedagem Python com WSGI/ASGI.

## 3. Comandos

Execute a partir da raiz do repositório (`igreja-yerushalaim/`), no PowerShell.

### Ambiente local

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py createsuperuser
.venv\Scripts\python manage.py runserver 8004
```

Acesse `http://127.0.0.1:8004`. O login fica em `/contas/login/` e o admin em `/admin/`.

### Testes

```powershell
.venv\Scripts\python manage.py test
.venv\Scripts\python manage.py test gestao.tests.GestaoTests
.venv\Scripts\python manage.py test gestao.tests.GestaoTests.test_member_crud_and_search
```

Sempre rode a suíte completa antes de considerar uma mudança concluída.

### Migrações

```powershell
.venv\Scripts\python manage.py makemigrations
.venv\Scripts\python manage.py migrate
```

Nunca edite uma migração já aplicada. Crie uma nova.

### Produção

```powershell
$env:DJANGO_DEBUG='0'
$env:DJANGO_SECRET_KEY='<chave-forte-e-estavel>'
$env:DJANGO_ALLOWED_HOSTS='igreja.seudominio.com'
$env:PUBLIC_BASE_URL='https://igreja.seudominio.com'
.venv\Scripts\python manage.py collectstatic
```

Sirva `config.wsgi:application` ou `config.asgi:application` com um servidor compatível e entregue `staticfiles/` pelo servidor web. Não use `runserver` em produção.

### Backup e restauração

```powershell
.venv\Scripts\python manage.py dumpdata gestao --indent 2 --output backup.json
.venv\Scripts\python manage.py loaddata backup.json
```

Para backup integral, pare a aplicação e copie `db.sqlite3` e `media/`. Guarde as cópias fora do servidor e fora do repositório.

## 4. Estrutura

```text
igreja-yerushalaim/
├── manage.py
├── requirements.txt
├── README.md
├── config/                 # settings, URLs raiz, WSGI/ASGI
├── gestao/                 # único app de negócio
│   ├── models.py           # Membro, Lancamento, ConfiguracaoCarteirinha, Lideranca
│   ├── views.py            # views de função
│   ├── forms.py            # ModelForms e validação de imagens
│   ├── urls.py             # rotas do app
│   ├── admin.py            # registro no Django Admin
│   ├── tests.py            # testes de integração
│   ├── static/gestao/      # app.css (tema da aplicação)
│   ├── migrations/
│   └── templates/gestao/   # base, ícones, painel, listas, perfil, formulários, carteirinha, verificação
├── dist/                   # protótipo estático legado + camera.js usado pelo Django
├── media/                  # uploads (não versionar)
└── db.sqlite3              # banco local (não versionar)
```

## 5. Modelos e regras de negócio

- `Membro`: foto, `verificacao` (UUID único usado no QR Code), nome, data de nascimento, estado civil, e-mail, celular, CEP, endereço, número, complemento, bairro, cidade, UF, CPF, ministério, situação (`Ativo`/`Inativo`), batizado e data de ingresso. Ordenado por nome.
- `Lancamento`: descrição, data, tipo (`Receita`/`Despesa`), categoria fixa e valor `Decimal(12,2)` com `CheckConstraint` de valor positivo.
- `ConfiguracaoCarteirinha`: nome do pastor presidente e assinatura. A aplicação a trata como singleton de `pk=1`.
- `Lideranca`: nome, tipo (`Diretor`/`Pastor`), cargo, vínculo opcional com `Membro` (`SET_NULL`), contato, início do exercício, situação e observações.

Regras importantes:

- Valores monetários usam `Decimal`, nunca `float`.
- A lista de categorias financeiras é fixa no modelo; ao alterá-la, gere migração e atualize os testes.
- Exclusões só acontecem via `POST`; `GET` apenas exibe a confirmação.
- Uploads aceitam JPG, PNG ou WebP de até 5 MB (validação em `forms.py`).
- Não apague nem regenere `Membro.verificacao` sem necessidade: isso invalida a carteirinha já emitida.

## 6. Rotas e permissões

O decorator `staff_required` (em `views.py`) combina `login_required` com verificação de `is_staff`. Usuário autenticado sem `is_staff` recebe `403`; visitante é redirecionado para o login.

Rotas principais:

- `/painel/` — painel inicial com indicadores, gráfico dos últimos seis meses, resumo financeiro e últimos registros.
- `/busca/` — busca global em membros, liderança e lançamentos financeiros.
- `/` — lista de membros, busca, filtro por situação e paginação (20 por página).
- `/financeiro/` — lançamentos, filtro por mês (`YYYY-MM`), períodos rápidos, totais, saldo e paginação.
- `/relatorios/` — página de relatórios e exportações.
- `/lideranca/` — diretores e pastores, com busca, filtros e paginação.
- `/membro/novo/`, `/lancamento/novo/`, `/lideranca/novo/` — criação via `definition(kind)`.
- `/<kind>/<pk>/editar/` e `/<kind>/<pk>/excluir/` — edição e exclusão.
- `/exportar/<kind>/` — CSV com delimitador `;`, BOM UTF-8 e proteção contra injeção de fórmulas. Respeita os filtros recebidos (`q`, `situacao`, `tipo`, `mes`).
- `/membro/<pk>/` — perfil do membro com dados pessoais, vínculos de liderança e atalhos.
- `/membro/<pk>/situacao/` — alterna entre ativo e inativo via `POST`; `GET` retorna 405.
- `/membro/<pk>/carteirinha/` — carteirinha imprimível (restrita à equipe).
- `/carteirinha/configuracao/` — nome e assinatura do pastor.
- `/carteirinha/imagem/<kind>/<pk>/` — entrega privada de foto/assinatura.
- `/verificar/<token>/` — verificação pública assinada; exibe apenas nome, matrícula (`pk`) e situação. Deve permanecer sem login, com `noindex`, `no-referrer` e `Cache-Control: no-store`.
- `/contas/...` — login/logout do Django.
- `/admin/` — Django Admin.

Ao criar novas rotas, mantenha a ordem de `gestao/urls.py` (rotas específicas antes das genéricas) e use nomes de URL existentes (`members`, `finance`, `edit`, `delete`, etc.) em vez de strings soltas nos templates.

## 7. Convenções de código e interface

- Siga o estilo existente: views de função, app único, sem DRF, sem SPA.
- Identificadores de domínio, mensagens, labels e templates em português. Nomes de framework podem permanecer em inglês.
- Use `Decimal` para dinheiro e `timezone.localdate()` para datas padrão.
- Após um `POST` bem-sucedido, use `messages.success` e redirecione (padrão POST-redirect-GET).
- Formulários usam `ModelForm`; campos de data usam `input type="date"` com formato `%Y-%m-%d`.
- Templates herdam de `gestao/base.html` e ficam em `gestao/templates/gestao/`.
- O tema da aplicação fica em `gestao/static/gestao/app.css`, com tokens de cor, tipografia e componentes. Os templates de páginas independentes (`card.html` e `verify.html`) mantêm CSS próprio, voltado à impressão/verificação pública.
- Ícones são SVGs inline definidos em `gestao/templates/gestao/_icons.html` e usados com `<svg class="icon"><use href="#i-nome"></use></svg>`.
- Preserve a identidade visual (verde `#237457`, fundo `#f5f7f5`, tipografia DM Sans/Manrope).
- Antes de adicionar dependência, verifique se a biblioteca padrão ou o Django já resolvem o problema.

## 8. Segurança e privacidade

- Nunca versione `db.sqlite3`, `media/`, `.venv/`, backups, `staticfiles/` ou arquivos `.env`.
- Não coloque segredos, chaves ou dados reais de membros no código, em testes ou em exemplos.
- `DJANGO_SECRET_KEY` deve ser forte e estável em produção. A verificação do QR Code depende dela: trocar a chave invalida carteirinhas já emitidas.
- Configure `PUBLIC_BASE_URL` com o endereço acessível por celulares antes de emitir carteirinhas. Sem isso, o QR usa o endereço da requisição (e `127.0.0.1` não funciona em outros dispositivos).
- Em produção, sempre `DJANGO_DEBUG=0`, HTTPS, `ALLOWED_HOSTS` explícito e cookies seguros (já ativados no `settings.py` quando `DEBUG` é falso).
- Mantenha CSRF habilitado em todos os formulários.
- A rota pública de verificação não pode expor CPF, e-mail, celular, foto ou outros dados além de nome, matrícula e situação.
- Valide uploads no servidor; não confie apenas no `accept` do HTML.

## 9. Testes e checklist de mudança

Antes de concluir qualquer tarefa:

- [ ] Li `README.md`, este `AGENTS.md` e os arquivos diretamente envolvidos.
- [ ] A mudança é a menor possível e segue os padrões existentes.
- [ ] Criei migração para toda alteração de modelo.
- [ ] Atualizei/criei testes em `gestao/tests.py` para o comportamento alterado.
- [ ] Rodei `.venv\Scripts\python manage.py test` e a suíte passou.
- [ ] Verifiquei permissões (`is_staff`) e o fluxo público da carteirinha, se afetados.
- [ ] Atualizei o `README.md` se comandos, configuração ou comportamento mudaram.
- [ ] Não incluí arquivos gerados, banco, mídia ou segredos no diff.

Os testes usam `django.test.TestCase`, `force_login`, `reverse` e `tempfile.TemporaryDirectory` com `MEDIA_ROOT` temporário. Siga esses padrões.

## 10. O que não fazer

- Não apague o banco, não rode `flush`, `loaddata` ou exclusões em massa sem confirmação explícita do usuário.
- Não remova nem reescreva migrações existentes.
- Não troque views de função por class-based views, DRF ou front-end separado sem pedido.
- Não reescreva o protótipo em `dist/` esperando que isso altere o Django; apenas `camera.js` é compartilhado.
- Não altere o `salt` de assinatura (`membership-card`) nem o campo `verificacao` sem tratar a migração das carteirinhas existentes.
- Não use `float` em cálculos financeiros nem confie em valores enviados pelo cliente.
- Não deixe `DEBUG=1`, segredos padrão ou `ALLOWED_HOSTS` amplo em produção.
