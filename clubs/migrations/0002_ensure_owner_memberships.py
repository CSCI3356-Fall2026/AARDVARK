from django.db import migrations


def repair(apps, schema_editor):
    Group = apps.get_model('clubs', 'Club')
    Member = apps.get_model('clubs', 'ClubMembership')
    alias = schema_editor.connection.alias
    for pk, owner in Group.objects.using(alias).exclude(manager_id=None).values_list('pk', 'manager_id').iterator():
        Member.objects.using(alias).get_or_create(club_id=pk, user_id=owner)


class Migration(migrations.Migration):
    dependencies = [('clubs', '0001_initial')]
    operations = [migrations.RunPython(repair, migrations.RunPython.noop)]
