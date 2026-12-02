import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.utils import timezone

from gestao.models import armazenamento_comprovantes


class Command(BaseCommand):
    help = 'Cria e verifica um arquivo de backup com o banco, as fotos e os comprovantes.'

    def add_arguments(self, parser):
        parser.add_argument('destino', type=Path)
        parser.add_argument('--pg-dump', default='pg_dump')

    def handle(self, *args, **options):
        destino = options['destino'].resolve()
        fontes = {
            'media': Path(settings.MEDIA_ROOT).resolve(),
            'private_media': Path(armazenamento_comprovantes().location).resolve(),
        }
        if any(destino.is_relative_to(fonte) for fonte in fontes.values()):
            raise CommandError('Escolha uma pasta de backup fora das pastas de arquivos da aplicação.')
        if not destino.is_dir():
            raise CommandError('A pasta de destino precisa existir.')

        nome = timezone.localtime().strftime('yerushalaim-%Y%m%d-%H%M%S-%f.zip')
        try:
            with TemporaryDirectory(dir=destino) as pasta:
                pasta = Path(pasta)
                banco = self.copiar_banco(pasta, options['pg_dump'])
                temporario = pasta / nome
                with ZipFile(temporario, 'x', compression=ZIP_DEFLATED) as pacote:
                    pacote.write(banco, banco.name)
                    for prefixo, origem in fontes.items():
                        for arquivo in origem.rglob('*'):
                            if arquivo.is_file() and arquivo.resolve().is_relative_to(origem):
                                pacote.write(arquivo, f'{prefixo}/{arquivo.relative_to(origem).as_posix()}')
                with ZipFile(temporario) as pacote:
                    if pacote.testzip() is not None:
                        raise CommandError('A verificação de integridade do arquivo de backup falhou.')
                temporario.rename(destino / nome)
        except (OSError, sqlite3.Error, subprocess.CalledProcessError) as erro:
            raise CommandError(f'Falha ao gerar o backup: {erro}') from erro
        self.stdout.write(self.style.SUCCESS(f'Backup verificado em {destino / nome}'))

    def copiar_banco(self, pasta, pg_dump):
        conexao = connections['default']
        config = conexao.settings_dict
        if conexao.vendor == 'sqlite':
            arquivo = pasta / 'db.sqlite3'
            conexao.ensure_connection()
            with closing(sqlite3.connect(arquivo, autocommit=True)) as copia:
                conexao.connection.backup(copia)
                if copia.execute('PRAGMA integrity_check').fetchone() != ('ok',):
                    raise CommandError('A verificação de integridade do banco SQLite falhou.')
            return arquivo

        if conexao.vendor != 'postgresql':
            raise CommandError('O backup aceita PostgreSQL e SQLite.')
        arquivo = pasta / 'postgres.dump'
        ambiente = os.environ.copy()
        if config['OPTIONS'].get('passfile'):
            ambiente['PGPASSFILE'] = config['OPTIONS']['passfile']
        subprocess.run([
            pg_dump, '--no-password', '--format=custom', '--file', str(arquivo),
            '--host', config['HOST'], '--port', str(config['PORT']),
            '--username', config['USER'], '--dbname', config['NAME'],
        ], env=ambiente, check=True)
        return arquivo
