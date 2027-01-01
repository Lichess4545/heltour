from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('tournament', '0020_player_link_chat_account_permission'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='playerpresence',
            options={'permissions': (('record_player_contact', 'Can record that a player contacted their opponent'),)},
        ),
    ]
