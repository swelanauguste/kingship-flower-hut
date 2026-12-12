import uuid

from django.db import migrations, models


def populate_tracking_tokens(apps, schema_editor):
    Order = apps.get_model('shop', 'Order')
    orders = Order.objects.using(schema_editor.connection.alias)
    for pk in list(orders.values_list('pk', flat=True)):
        orders.filter(pk=pk).update(tracking_token=uuid.uuid4())


class Migration(migrations.Migration):
    dependencies = [('shop', '0010_order_delivery_fee')]

    operations = [
        migrations.AddField(
            model_name='order',
            name='tracking_token',
            field=models.UUIDField(editable=False, null=True),
        ),
        migrations.RunPython(populate_tracking_tokens, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='order',
            name='tracking_token',
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
    ]
