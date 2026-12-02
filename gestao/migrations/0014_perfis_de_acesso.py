from django.db import migrations


def criar_perfis(apps, schema_editor):
    banco = schema_editor.connection.alias
    Grupo = apps.get_model('auth', 'Group')
    Usuario = apps.get_model('auth', 'User')
    for nome in ('Secretaria', 'Tesouraria', 'Diretoria', 'Administração'):
        Grupo.objects.using(banco).get_or_create(name=nome)
    equipe, _ = Grupo.objects.using(banco).get_or_create(name='Equipe existente')
    for usuario in Usuario.objects.using(banco).filter(is_staff=True, is_superuser=False).iterator():
        if not usuario.groups.using(banco).filter(
            name__in=('Secretaria', 'Tesouraria', 'Diretoria', 'Administração'),
        ).exists():
            usuario.groups.add(equipe)


class Migration(migrations.Migration):
    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
        ('gestao', '0013_membro_apelido_membro_nacionalidade_1_and_more'),
    ]

    operations = [migrations.RunPython(criar_perfis, migrations.RunPython.noop)]
