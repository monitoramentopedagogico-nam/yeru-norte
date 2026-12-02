from pathlib import Path
from tempfile import TemporaryDirectory

from django.apps import apps
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

from gestao.acesso import PERFIS
from gestao.models import CategoriaFinanceira


class Command(BaseCommand):
    help = 'Copia o banco SQLite local para um PostgreSQL recém-migrado.'

    def handle(self, *args, **options):
        origem = 'sqlite_origem'
        destino = 'default'
        if origem not in connections or connections[destino].vendor != 'postgresql':
            raise CommandError('Configure DJANGO_POSTGRES_DB antes de iniciar a transferência.')
        if not Path(connections[origem].settings_dict['NAME']).is_file():
            raise CommandError('Banco SQLite de origem não encontrado.')

        excluidos = {'contenttypes.contenttype', 'auth.permission'}
        modelos = [
            modelo for modelo in apps.get_models()
            if modelo._meta.label_lower not in excluidos
        ]
        categorias_iniciais = {
            'Dízimos', 'Ofertas', 'Doações', 'Eventos', 'Aluguel', 'Água e energia',
            'Manutenção', 'Ação social', 'Outros', 'Prebenda pastoral',
        }

        with transaction.atomic(using=destino), TemporaryDirectory() as diretorio:
            categorias = CategoriaFinanceira.objects.using(destino)
            grupos = Group.objects.using(destino)
            if set(categorias.values_list('nome', 'ativa')) - {
                (nome, True) for nome in categorias_iniciais
            } or grupos.exclude(name__in=PERFIS).exists() or grupos.filter(
                permissions__isnull=False,
            ).exists() or any(
                modelo._base_manager.using(destino).exists()
                for modelo in modelos if modelo not in (CategoriaFinanceira, Group)
            ):
                raise CommandError('O destino já contém dados. Escolha um banco novo para a transferência.')

            arquivo = Path(diretorio) / 'transferencia.json'
            with arquivo.open('w', encoding='utf-8') as exportacao:
                call_command(
                    'dumpdata', database=origem, exclude=sorted(excluidos),
                    use_natural_foreign_keys=True, use_base_manager=True, stdout=exportacao,
                )
            categorias.delete()
            grupos.all().delete()
            call_command('loaddata', str(arquivo), database=destino)
            for modelo in modelos:
                origem_total = modelo._base_manager.using(origem).count()
                destino_total = modelo._base_manager.using(destino).count()
                if origem_total != destino_total:
                    raise CommandError(f'A contagem de {modelo._meta.label} divergiu da origem.')

        self.stdout.write(self.style.SUCCESS('Transferência concluída e contagens conferidas.'))
