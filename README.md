# Igreja Yerushalaim — Python e Django

Gestão de membros, liderança, receitas e despesas, com painel inicial, gráfico financeiro de seis meses, busca global, perfil individual com data de nascimento, estado civil e endereço/CEP, ativação/inativação de membros, filtros, paginação, períodos rápidos no financeiro, resumo financeiro, exportação CSV respeitando os filtros e painel administrativo. Banco SQLite persistente no servidor. Login obrigatório e acesso restrito a usuários com `is_staff` (membro da equipe). Todos os administradores acessam os mesmos registros.

## Executar no Windows

Requer Python 3.12 ou superior.

```powershell
cd igreja-yerushalaim
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py createsuperuser
.venv\Scripts\python manage.py runserver 8004
```

Acesse http://127.0.0.1:8004 e entre com o usuário criado. Gerencie outras contas em `/admin/`. Para permitir acesso, marque “membro da equipe”.

```powershell
python manage.py test
python manage.py dumpdata gestao --indent 2 --output backup.json
python manage.py loaddata backup.json
```

Guarde os backups fora do servidor. A restauração por `loaddata` atualiza registros com as mesmas chaves; faça uma cópia do banco antes. Para backup integral, pare a aplicação e copie `db.sqlite3` para um local seguro.

## Perfis de acesso

Um superusuário pode abrir **Administração → Usuários**, editar a conta e atribuir grupos no campo **Grupos**.

- **Secretaria** gerencia membros e lideranças e exporta os cadastros dessas áreas.
- **Tesouraria** gerencia receitas, despesas e fornecedores, emite recibos e baixa relatórios financeiros.
- **Diretoria** consulta e baixa os relatórios financeiros, revisa o fechamento e pode reabrir um mês com justificativa.
- **Administração** tem acesso a todas as áreas de gestão. O painel administrativo do Django também exige o status de membro da equipe e as permissões aplicáveis a cada modelo. Reserve o gerenciamento de usuários e grupos aos superusuários.

Os acessos dos grupos se somam. A migração preserva o acesso das contas de equipe que já existiam por meio do grupo **Equipe existente**. Para restringir uma dessas contas, retire esse grupo e atribua o perfil correspondente. Superusuários mantêm acesso completo.

Por segurança, a sessão de acesso expira após 30 minutos sem atividade. Cada requisição ao sistema renova esse prazo.

Em **Administração → Exportações registradas**, superusuários podem consultar a conta, a data, o tipo de arquivo, a quantidade de registros e o mês de referência, quando houver. O histórico guarda se houve filtro e dispensa o conteúdo exportado e os termos de busca.

## Patrimônio da igreja

Em **Patrimônio**, cadastre os bens da igreja com código patrimonial gerado automaticamente, foto capturada pela câmera ou enviada como arquivo, categoria, quantidade, data e valor de aquisição, localização, responsável, situação e observações. As fotos aceitam JPG, PNG ou WebP de até 5 MB. A Tesouraria, a Diretoria e a Administração podem cadastrar, pesquisar, editar e excluir os registros.

Ao salvar um bem, o sistema abre uma etiqueta imprimível com QR Code assinado. A leitura valida o cadastro e mostra somente o código, o nome, a categoria e a situação atual. Configure `PUBLIC_BASE_URL` com o domínio público para que os QR Codes impressos abram corretamente em celulares.

Em **Relatórios → Patrimônio**, abra o cadastro ou baixe os registros em CSV.

## Fechamento financeiro

Em **Financeiro → Fechamento mensal**, selecione um mês e confira os lançamentos com o caixa e o extrato bancário. A tesouraria pode anexar arquivos PDF, JPG ou PNG de até 5 MB aos lançamentos. Depois da conferência, confirme a caixa de seleção e envie o mês para revisão.

A diretoria pode aprovar ou devolver o mês com uma justificativa. Durante a revisão e depois do fechamento, o sistema bloqueia alterações, inclusões e exclusões de lançamentos naquele mês. A diretoria pode reabrir um mês fechado com justificativa. O histórico registra responsáveis e mudanças. A DRE informa a situação do mês e, quando fechado, o responsável e a data da aprovação.

No fechamento mensal, use **PDF de despesas com comprovantes** para baixar um arquivo imprimível com os dados de cada despesa e suas imagens ou páginas PDF anexadas. A exportação reúne somente as despesas do mês selecionado e exige acesso aos relatórios financeiros.

## Backup completo

Execute a partir da raiz do projeto com uma pasta de destino existente e de acesso restrito. No PostgreSQL, se o executável estiver fora do PATH, informe o caminho com `--pg-dump`.

```powershell
python manage.py backup_igreja 'D:/Backups/Yerushalaim' --pg-dump 'C:/Program Files/PostgreSQL/18/bin/pg_dump.exe'
```

O comando gera um ZIP verificado com o banco, os arquivos de `media/` e os comprovantes de `private_media/`. Use o Agendador de Tarefas do Windows para executá-lo com a frequência escolhida. Valide a recuperação em uma instalação de teste: restaure `postgres.dump` em um banco vazio com `pg_restore`, ou use `db.sqlite3` em uma instalação SQLite, e recoloque as duas pastas de arquivos nos locais correspondentes. Confira o login, um cadastro e um comprovante.

## PostgreSQL e pgAdmin 4

O pgAdmin 4 administra o servidor PostgreSQL. Para transferir uma instalação local, crie um banco vazio no PostgreSQL, atribua a propriedade a um usuário dedicado e configure a credencial no arquivo `%APPDATA%\postgresql\pgpass.conf`. No arquivo de senha, os campos são separados por dois-pontos, na ordem host, porta, banco, usuário e senha. Mantenha o arquivo fora do repositório.

Pare o servidor Django durante a transferência para evitar alterações no SQLite e conserve uma cópia de `db.sqlite3` e de `media/`. Com as dependências instaladas, execute no PowerShell a partir da raiz do projeto:

```powershell
$env:DJANGO_POSTGRES_DB = 'yerushalaim'
$env:DJANGO_POSTGRES_USER = 'yerushalaim'
python manage.py migrate --noinput
python manage.py migrar_para_postgres
python manage.py check --database default
python manage.py runserver 8004
```

O comando recusa um destino que já contenha dados, além das categorias iniciais criadas pela migração. Ele confere as contagens antes de finalizar a transação. Mantenha as variáveis de conexão no ambiente da aplicação ou salve o nome do banco e do usuário em `config/database.local.json`, usando as chaves `name` e `user`. As variáveis têm prioridade sobre o arquivo local. O host e a porta padrão são `127.0.0.1` e `5432`. Use `DJANGO_POSTGRES_HOST`, `DJANGO_POSTGRES_PORT` ou `DJANGO_POSTGRES_PASSFILE` se a configuração for diferente. A pasta `media/` continua contendo os arquivos carregados.

## Localização pelo CEP

Em **Membros**, abra o perfil do membro e clique em **Ver CEP no mapa**, na seção **Dados pessoais**. O OpenStreetMap abre em uma nova aba e busca a região aproximada pelo CEP. O resultado depende da cobertura de CEPs do mapa.

## Categorias financeiras

Em **Administração → Categorias financeiras**, cadastre as opções de categoria para os lançamentos. Somente categorias ativas aparecem nos novos lançamentos. O nome registrado continua disponível no lançamento existente, mesmo após renomear, desativar ou excluir a categoria do cadastro.

Em **Financeiro**, filtre a listagem por **Entradas** ou **Despesas**. A busca, o mês e o tipo também se aplicam à exportação CSV. Os cartões seguem mostrando o resumo do período.

## Recibos de despesas

Em **Financeiro → Prestadores e fornecedores**, cadastre o nome ou a razão social e o CPF ou CNPJ. Selecione o cadastro ao criar ou editar a despesa. Você pode reutilizar o mesmo cadastro em vários lançamentos.

No painel administrativo, use **Gestão → Prestadores e fornecedores** para gerenciar o mesmo cadastro. A lista de **Lançamentos** mostra o prestador ou fornecedor vinculado.

Clique em **Emitir recibo** na linha da despesa. O recibo usa o nome e o documento do cadastro vinculado e o número e a data do lançamento. Preencha a cidade da assinatura se desejar, clique em **Gerar recibo** e use **Imprimir / Salvar PDF**. Despesas sem vínculo ainda permitem o preenchimento manual na emissão.

## Publicação

### EasyPanel

Na origem **GitHub**, selecione o repositório e a branch com o código, com caminho de compilação `/`. Use o builder **Dockerfile** com o caminho `Dockerfile`. Na configuração do domínio, aponte o proxy HTTPS para a porta interna `8000`.

Na seção de ambiente da aplicação, configure `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `PUBLIC_BASE_URL`, `DJANGO_POSTGRES_DB`, `DJANGO_POSTGRES_USER`, `DJANGO_POSTGRES_HOST`, `DJANGO_POSTGRES_PORT` e `PGPASSWORD` (ou monte um arquivo de senhas e indique seu caminho em `DJANGO_POSTGRES_PASSFILE`). Para gerar uma chave, execute `python -c "import secrets; print(secrets.token_urlsafe(64))"`. O domínio em `DJANGO_ALLOWED_HOSTS` vai sem protocolo. Em `PUBLIC_BASE_URL`, informe a URL HTTPS completa.

Monte volumes persistentes em `/app/media` e `/app/private_media` para preservar fotos, assinaturas e comprovantes nos próximos deploys. A imagem coleta os arquivos estáticos durante o build. No início do contêiner, o Django aplica as migrações e o Gunicorn inicia o serviço na porta `8000`.

O Django permite oito envios de login por nome de usuário em dez minutos, somando o formulário comum e o administrativo. Depois disso, responde com HTTP 429 e o tempo restante. O limite funciona sem depender dos cabeçalhos de IP do proxy.

Para limitar também antes do Django, verifique os middlewares associados ao domínio do aplicativo no EasyPanel. Quando houver uma configuração Traefik por rota, aplique um middleware `rateLimit` por IP aos POSTs de `/contas/login/` e `/admin/login/`. Um ponto de partida é `average: 30`, `period: 1m` e `burst: 15`. Se houver outro proxy à frente do Traefik, revise a origem do IP antes de ativar a regra.

O contêiner inicia o HSTS com `max-age=300` para respostas HTTPS do aplicativo. Depois de validar o certificado, o redirecionamento HTTPS e o login, aumente `DJANGO_HSTS_SECONDS` no ambiente primeiro para `86400` e depois para `2592000`. O cabeçalho fica restrito ao domínio da resposta e dispensa preload.

## Carteirinha com QR Code

Na lista de membros, clique em **Carteirinha** e depois em **Imprimir / Salvar PDF**, com escala de 100%. O QR Code contém um endereço assinado que consulta o cadastro atual sem exigir login. A consulta pública mostra o primeiro nome, as iniciais dos demais nomes e a situação da carteirinha. A matrícula e o nome completo ficam no documento emitido. Cadastros inativos são sinalizados. Cadastros excluídos deixam de ser reconhecidos.

Para leitura pelo celular, configure `PUBLIC_BASE_URL` com o endereço acessível do servidor antes de emitir as carteirinhas. Por exemplo, no PowerShell: `$env:PUBLIC_BASE_URL='https://igreja.seudominio.com'`. Mantenha `DJANGO_SECRET_KEY` estável: alterar a chave invalida os códigos já emitidos. O endereço local `127.0.0.1` não funciona em outros dispositivos.

Esta versão requer hospedagem Python com WSGI/ASGI, não é compatível com a hospedagem estática do Sites. O endereço anterior continua com o protótipo estático; não executa este Django. A pasta `dist` preserva o protótipo e fornece o `camera.js`; o Django usa `gestao/static/gestao/app.css`. Seus dados anteriores no navegador não são importados automaticamente.

Para produção, defina `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY` e `DJANGO_ALLOWED_HOSTS` (domínios separados por vírgula), configure HTTPS, execute `collectstatic` e use um servidor WSGI/ASGI compatível com `config.wsgi:application` ou `config.asgi:application`. Sirva `staticfiles` pelo servidor web. Não use `runserver` em produção.
