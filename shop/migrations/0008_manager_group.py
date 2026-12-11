from django.db import migrations


def create_manager_group(apps, schema_editor):
    alias = schema_editor.connection.alias
    content_type, _ = apps.get_model('contenttypes', 'ContentType').objects.using(alias).get_or_create(
        app_label='shop', model='staffenquiry',
    )
    permission, _ = apps.get_model('auth', 'Permission').objects.using(alias).get_or_create(
        content_type=content_type, codename='manage_staff',
        defaults={'name': 'Can add staff and review staff progress'},
    )
    group, _ = apps.get_model('auth', 'Group').objects.using(alias).get_or_create(name='Managers')
    group.permissions.add(permission)


class Migration(migrations.Migration):
    dependencies = [
        ('shop', '0007_alter_staffenquiry_options'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]
    operations = [migrations.RunPython(create_manager_group, migrations.RunPython.noop)]
