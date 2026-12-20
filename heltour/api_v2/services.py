from django.db import transaction

from heltour.api_v2 import selectors
from heltour.tournament.models import Player

NO_CHAT_ACCOUNT = ""


@transaction.atomic
def link_chat_account(lichess_username: str, chat_user_id: str) -> Player:
    player = locked(Player.get_or_create(lichess_username))
    if player.slack_user_id in (NO_CHAT_ACCOUNT, chat_user_id):
        Player.link_slack_account(player.lichess_username, chat_user_id)
        player.refresh_from_db(fields=["slack_user_id"])
    return player


@transaction.atomic
def unlink_chat_account(lichess_username: str, chat_user_id: str) -> Player | None:
    found = selectors.player(lichess_username)
    if found is None:
        return None
    player = locked(found)
    if player.slack_user_id == chat_user_id:
        player.slack_user_id = NO_CHAT_ACCOUNT
        player.save(update_fields=["slack_user_id"])
    return player


def locked(player: Player) -> Player:
    rows = selectors.uncached(Player.objects.select_for_update().filter(pk=player.pk))
    return rows.get()
