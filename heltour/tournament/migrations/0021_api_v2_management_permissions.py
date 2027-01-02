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
        migrations.AlterModelOptions(
            name='playeravailability',
            options={'permissions': (('set_player_availability', 'Can set whether a player is available for a round'),), 'verbose_name_plural': 'player availabilities'},
        ),
        migrations.AlterModelOptions(
            name='alternateassignment',
            options={'permissions': (('assign_alternate', 'Can assign an alternate to a board'),)},
        ),
        migrations.AlterModelOptions(
            name='playerpairing',
            options={'permissions': (('update_pairing', 'Can update the game, result and schedule of a pairing'),)},
        ),
    ]
