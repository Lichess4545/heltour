import time

import structlog
from django.core.cache import cache
from django.db.models.signals import post_save
from django.dispatch.dispatcher import receiver
from django.urls import reverse
from django.utils import timezone

from heltour import settings
from heltour.tournament import lichessapi, metrics, signals
from heltour.tournament.chat_client import SlackUser
from heltour.tournament.chatbackend import (
    bold,
    channel_message,
    direct_user_message,
    dm_link,
    italic,
    link,
    multiple_user_message,
    userlink_ping,
    userlink_silent,
)
from heltour.tournament.models import (
    LeagueChannel,
    Player,
    PlayerAvailability,
    PlayerBye,
    PlayerLateRegistration,
    PlayerNotificationSetting,
    PlayerWithdrawal,
    Registration,
    Round,
    abs_url,
    get_gamelink_from_gameid,
)

logger = structlog.get_logger(__name__)


def _round_log(round_):
    return logger.about(league=round_.season.league, round_=round_).bind(
        publish_pairings=round_.publish_pairings, is_completed=round_.is_completed
    )


def _send_notification(notification_type, league, text):
    if league.enable_notifications:
        for ln in league.leaguechannel_set.filter(type=notification_type, send_messages=True):
            try:
                channel_message(channel=ln.slack_channel, text=text)
            except Exception:
                logger.about(league=league).exception(
                    "channel notification not sent", conversation=ln.slack_channel
                )


def _message_user(league, username, text, userid=0):
    if league.enable_notifications:
        try:
            direct_user_message(username=username, text=text, userid=userid)
        except Exception:
            logger.about(league=league).exception(
                "direct notification not sent", lichess_user=username, chat_user_id=userid
            )


def _message_multiple_users(
    league,
    usernames: list[str],
    text: str,
    userids: list[str],
):
    if league.enable_notifications:
        try:
            multiple_user_message(usernames=usernames, text=text, userids=userids)
        except Exception:
            logger.about(league=league).exception(
                "group notification not sent",
                lichess_users=usernames,
                chat_user_ids=userids,
            )


def _lichess_message(league, username, subject, text):
    if league.enable_notifications:
        try:
            lichessapi.send_mail(username, subject, text)
        except lichessapi.ApiClientError as e:
            reason = str(e)
            if "The message was rejected" in reason:
                return
            raise
        except lichessapi.ApiWorkerError as e:
            logger.about(league=league).error(
                "Sending lichess messsage failed", lichess_user=username, error=e
            )


@receiver(signals.league_comment, dispatch_uid='heltour.tournament.notify')
def league_comment(league, comment, **kwargs):
    if comment.user is None:
        # Don't forward system-generated comments
        return
    if comment.content_type.model in ('gamenomination',):
        # Exclude some models
        return
    obj = comment.content_object
    admin_url = abs_url(
        reverse('admin:%s_%s_change' % (obj._meta.app_label, obj._meta.model_name), args=[obj.pk]))
    message = (
        f"{userlink_silent(_slack_user(comment.user_name))} commented on {comment.content_type.name} "
        f"{link(text=obj, url=admin_url)}:\n> {comment.comment}"
    )
    if league.get_leaguesetting().notify_for_comments:
        _send_notification('mod', league, message)


@receiver(post_save, sender=Registration, dispatch_uid='heltour.tournament.notify')
def registration_saved(instance, created, **kwargs):
    if not created:
        return
    league = instance.season.league
    metrics.REGISTRATIONS.labels(league.tag, "created").inc()
    reg_url = abs_url(reverse('admin:review_registration', args=[
        instance.pk]) + '?_changelist_filters=status__exact%3Dpending%26season__id__exact%3D' + str(
        instance.season.pk))
    list_url = abs_url(reverse(
        'admin:tournament_registration_changelist') + '?status__exact=pending&season__id__exact=' + str(
        instance.season.pk))
    reg_count = str(
        instance.season.registration_set.filter(
            status="pending", season=instance.season
        ).count()
    )
    pending_text = f"{reg_count} pending"
    message = (
        f"{userlink_silent(_slack_user(instance))} ({instance.rating}) has "
        f'{link(text="registered", url=reg_url)} for {league.name}. '
        f"{link(text=pending_text, url=list_url)}"
    )

    pre_season = instance.season.start_date and timezone.now() < instance.season.start_date
    setting = league.get_leaguesetting()
    if not pre_season and setting.notify_for_registrations or pre_season and setting.notify_for_pre_season_registrations:
        _send_notification('mod', league, message)


@receiver(post_save, sender=PlayerLateRegistration, dispatch_uid='heltour.tournament.notify')
def latereg_saved(instance, created, **kwargs):
    if not created:
        return
    league = instance.round.season.league
    manage_url = abs_url(reverse('admin:manage_players', args=[instance.round.season.pk]))
    message = (
        f"{userlink_silent(_slack_user(instance.player))} "
        f'{link(url=manage_url, text="added")} for round {instance.round.number}'
    )
    if league.get_leaguesetting().notify_for_latereg_and_withdraw:
        _send_notification('mod', league, message)


@receiver(post_save, sender=PlayerWithdrawal, dispatch_uid='heltour.tournament.notify')
def withdrawal_saved(instance, created, **kwargs):
    if not created:
        return
    league = instance.round.season.league
    manage_url = abs_url(reverse('admin:manage_players', args=[instance.round.season.pk]))
    message = (
        f"{userlink_silent(_slack_user(instance.player))} "
        f'{link(url=manage_url, text="withdrawn")} for round {instance.round.number}'
    )
    if league.get_leaguesetting().notify_for_latereg_and_withdraw:
        _send_notification('mod', league, message)


@receiver(signals.pairing_forfeit_changed, dispatch_uid='heltour.tournament.notify')
def pairing_forfeit_changed(instance, **kwargs):
    round_ = instance.get_round()
    if round_ is None:
        return
    league = round_.season.league
    message = (
        f"{userlink_silent(_slack_user(instance.white))} vs "
        f'{userlink_silent(_slack_user(instance.black))} {instance.result or "*"}'
    )
    if league.get_leaguesetting().notify_for_forfeits:
        _send_notification('mod', league, message)


@receiver(signals.player_account_status_changed, dispatch_uid='heltour.tournament.notify')
def player_account_status_changed(instance, old_value, new_value, **kwargs):
    if old_value != 'normal' and new_value == 'closed':
        # Don't notify if engine/booster accounts are closed
        return

    season_players = instance.seasonplayer_set.select_related('season__league').nocache()
    pending_regs = Registration.objects.filter(player__lichess_username__iexact=instance.lichess_username,
                                               status='pending') \
        .select_related('season__league').nocache()
    league_set = {sp.season.league for sp in season_players} | {reg.season.league for reg in
                                                                pending_regs}
    for league in league_set:
        latest_season = league.season_set.filter(is_active=True).order_by('-start_date',
                                                                          '-id').first()
        lichess_profile_url = 'https://lichess.org/@/%s' % instance.lichess_username
        if latest_season is not None:
            player_profile_url = abs_url(reverse('by_league:by_season:player_profile',
                                                 args=[league.tag, latest_season.tag,
                                                       instance.lichess_username]))
        else:
            player_profile_url = abs_url(
                reverse('by_league:player_profile', args=[league.tag, instance.lichess_username]))
        if old_value == 'normal':
            message = (
                f"{userlink_silent(_slack_user(instance))} marked as {new_value} on "
                f'{link(url=lichess_profile_url, text="lichess")}. '
                f'{link(url=player_profile_url, text="Player profile")}'
            )
        else:
            message = (
                f"{userlink_silent(_slack_user(instance))} "
                f'{link(url=lichess_profile_url, text="lichess")} account status changed '
                f"from {old_value} to {new_value}. "
                f'{link(url=player_profile_url, text="Player profile")}'
            )
        _send_notification('mod', league, message)


@receiver(signals.notify_mods_unscheduled, dispatch_uid='heltour.tournament.notify')
def notify_mods_unscheduled(round_, **kwargs):
    unscheduled_pairings = round_.pairings.filter(result='', scheduled_time=None).exclude(
        white=None).exclude(black=None).nocache()
    if len(unscheduled_pairings) == 0:
        message = f"{round_} - All games are scheduled."
    else:
        pairing_strs = (
            f"{userlink_silent(_slack_user(p.white))} vs "
            f"{userlink_silent(_slack_user(p.black))}"
            for p in unscheduled_pairings
        )
        message = '%s - The following games are unscheduled: %s' % (round_, ', '.join(pairing_strs))
    _send_notification('mod', round_.season.league, message)


@receiver(signals.notify_mods_no_result, dispatch_uid='heltour.tournament.notify')
def notify_mods_no_result(round_, **kwargs):
    no_result_pairings = round_.pairings.filter(result='').exclude(white=None).exclude(
        black=None).nocache()
    if len(no_result_pairings) == 0:
        message = f"{round_} - All games have results."
    else:
        pairing_strs = (
            f"{userlink_silent(_slack_user(p.white))} vs "
            f"{userlink_silent(_slack_user(p.black))}"
            for p in no_result_pairings
        )
        message = '%s - The following games are missing results: %s' % (
            round_, ', '.join(pairing_strs))
    _send_notification('mod', round_.season.league, message)


@receiver(signals.notify_mods_pending_regs, dispatch_uid='heltour.tournament.notify')
def notify_mods_pending_regs(round_, **kwargs):
    pending_count = round_.season.registration_set.filter(status='pending',
                                                          season=round_.season).count()
    if pending_count == 0:
        return
    list_url = abs_url(reverse(
        'admin:tournament_registration_changelist') + '?status__exact=pending&season__id__exact=' + str(
        round_.season.pk))
    link_text = f"{pending_count} pending registrations"
    message = f"{link(url=list_url, text=link_text)}"
    _send_notification('mod', round_.season.league, message)


@receiver(signals.notify_mods_pairings_published, dispatch_uid='heltour.tournament.notify')
def notify_mods_pairings_published(round_, **kwargs):
    message = '%s pairings published.' % round_
    _send_notification('mod', round_.season.league, message)


@receiver(signals.notify_mods_round_start_done, dispatch_uid='heltour.tournament.notify')
def notify_mods_round_start_done(round_, **kwargs):
    message = '%s notifications sent.' % round_
    _send_notification('mod', round_.season.league, message)


@receiver(signals.notify_mods_teams_created, dispatch_uid="heltour.tournament.notify")
def notify_mods_teams_created(league, username: str, time: str, **kwargs):
    message = f"Teams created as requested by {username}. Task ran for {time}."
    _send_notification("mod", league, message)


@receiver(
    signals.notify_mods_team_creation_failed, dispatch_uid="heltour.tournament.notify"
)
def notify_mods_team_creation_failed(
        league, username: str, time: str, **kwargs
):
    message = f"ERROR: Team creation requested by {username} failed after {time}."
    _send_notification("mod", league, message)


@receiver(
    signals.notify_mods_availability_changed, dispatch_uid="heltour.tournament.notify"
)
def notify_mods_availability_changed(round_, player, available, **kwargs):
    availability = "available" if available else "NOT available"
    league = round_.season.league
    review_url = abs_url(reverse('admin:review_pairings', args=[round_.pk]))
    message = (
        f"Player {userlink_silent(_slack_user(player))} changed to "
        f"{availability} for Round {round_.number}, unpublished pairings already exist."
        f' {link(url=review_url, text="Review")}'
    )
    if league.get_leaguesetting().notify_for_latereg_and_withdraw:
        _send_notification("mod", league, message)


@receiver(signals.pairings_generated, dispatch_uid='heltour.tournament.notify')
def pairings_generated(round_, **kwargs):
    league = round_.season.league
    review_url = abs_url(reverse('admin:review_pairings', args=[round_.pk]))
    message = (
        f"Pairings generated for round {round_.number}. "
        f'{link(url=review_url, text="Review")}'
    )
    _send_notification('mod', league, message)


@receiver(signals.no_round_transition, dispatch_uid='heltour.tournament.notify')
def no_round_transition(season, warnings, **kwargs):
    league = season.league
    message = 'Can\'t start the round transition.' + ''.join(['\n' + text for text, _ in warnings])
    _send_notification('no_transition', league, message)


@receiver(signals.starting_round_transition, dispatch_uid='heltour.tournament.notify')
def starting_round_transition(season, msg_list, **kwargs):
    league = season.league
    message = 'Starting automatic round transition...' + ''.join(
        ['\n' + text for text, _ in msg_list])
    _send_notification('mod', league, message)


@receiver(signals.publish_scheduled, dispatch_uid='heltour.tournament.notify')
def publish_scheduled(round_id, eta, **kwargs):
    round_ = Round.objects.get(id=round_id)
    message = '%s pairings will be published in %d minutes.' % (
        round_, (eta - timezone.now()).total_seconds() / 60)
    _send_notification('mod', round_.season.league, message)


@receiver(signals.alternate_search_started, dispatch_uid='heltour.tournament.notify')
def alternate_search_started(season, team, board_number, round_, **kwargs):
    league = season.league

    team_pairing = team.get_teampairing(round_)
    if team_pairing is not None:
        pairing = team_pairing.teamplayerpairing_set.filter(board_number=board_number).exclude(
            white=None).exclude(black=None).nocache().first()
    else:
        pairing = None

    team_member = team.teammember_set.filter(board_number=board_number).first()
    if pairing is not None:
        player = pairing.white if pairing.white_team() == team else pairing.black
    elif team_member is not None:
        player = team_member.player
    else:
        player = None

    # Send a DM to the player being replaced
    availability_url = abs_url(reverse('by_league:by_season:edit_availability', args=[league.tag, season.tag]))
    if player is not None:
        message_to_replaced_player = (
            f"{userlink_silent(_slack_user(player))}: I am searching for an alternate "
            f"to replace you for round {round_.number}, since you have been marked as "
            "unavailable. To stop the search and set yourself available again, "
            f'{link(text="click here", url=availability_url)}.'
        )
        _message_user(
            league=league,
            username=_slack_user(player).lichess_username,
            text=message_to_replaced_player,
            userid=player.slack_user_id,
        )

    # Send a DM to the opponent
    if pairing is not None:
        opponent = pairing.black if pairing.white_team() == team else pairing.white
        if opponent.is_available_for(round_):
            message_to_opponent = (
                f"{userlink_silent(_slack_user(opponent))}: Your opponent, "
                f"{userlink_silent(_slack_user(player))}, has been marked as "
                "unavailable. I am searching for an alternate for you to play, "
                "please be patient."
            )
            _message_user(
                league=league,
                username=_slack_user(opponent).lichess_username,
                text=message_to_opponent,
                userid=opponent.slack_user_id,
            )

    # Broadcast a message to both team captains
    message = (
        f"{_captains_ping(team, round_)} I have started searching for an alternate for "
        f"{userlink_silent(_slack_user(player))} on board {board_number} of "
        f'"{team.name}" in round {round_.number}.'
    )
    _send_notification('captains', league, message)


@receiver(signals.alternate_search_reminder, dispatch_uid='heltour.tournament.notify')
def alternate_search_reminder(season, team, board_number, round_, **kwargs):
    league = season.league

    team_pairing = team.get_teampairing(round_)
    if team_pairing is None:
        return
    pairing = team_pairing.teamplayerpairing_set.filter(board_number=board_number).exclude(
        white=None).exclude(black=None).nocache().first()
    if pairing is None:
        return
    player = pairing.white if pairing.white_team() == team else pairing.black

    # Broadcast a reminder to both team captains
    message = (
        f"{_captains_ping(team, round_)} I am still searching for an alternate for "
        f"{userlink_silent(_slack_user(player))} on board {board_number} of "
        f'"{team.name}" in round {round_.number}.'
    )
    _send_notification('captains', league, message)


@receiver(signals.alternate_search_all_contacted, dispatch_uid='heltour.tournament.notify')
def alternate_search_all_contacted(season, team, board_number, round_, number_contacted, **kwargs):
    league = season.league
    # Broadcast a message to both team captains
    message = (
        f"{_captains_ping(team, round_)} I have messaged every eligible alternate for "
        f'board {board_number} of "{team.name}". Still waiting for responses '
        f"from {number_contacted}."
    )
    _send_notification('captains', league, message)


@receiver(signals.alternate_search_failed, dispatch_uid='heltour.tournament.notify')
def alternate_search_failed(season, team, board_number, round_, **kwargs):
    league = season.league
    # Broadcast a message to both team captains
    message = (
        f"{_captains_ping(team, round_)} Sorry, I could not find an alternate for "
        f'board {board_number} of "{team.name}" in round {round_.number}.'
    )
    _send_notification('captains', league, message)


@receiver(signals.alternate_assigned, dispatch_uid='heltour.tournament.notify')
def alternate_assigned(season, alt_assignment, **kwargs):
    league = season.league
    aa = alt_assignment

    opponent = _notify_alternate_and_opponent(league, aa)
    if opponent is not None:
        opponent_notified = (
            f" Their opponent, {userlink_silent(_slack_user(opponent))}, "
            "has been notified."
        )
    else:
        opponent_notified = ''

    # Send a message to the captains
    if aa.player == aa.replaced_player:
        message = (
            f"{_captains_ping(aa.team, aa.round)} I have reassigned "
            f"{userlink_silent(_slack_user(aa.player))} to play on board "
            f'{aa.board_number} of "{aa.team.name}" for round {aa.round.number}.'
            f"{opponent_notified}"
        )
    else:
        message = (
            f"{_captains_ping(aa.team, aa.round)} I have assigned "
            f"{userlink_silent(_slack_user(aa.player))} to play on board "
            f'{aa.board_number} of "{aa.team.name}" in place of '
            f"{userlink_silent(_slack_user(aa.replaced_player))} for round "
            f"{aa.round.number}.{opponent_notified}"
        )
    _send_notification('captains', league, message)


def _pairing_text_tz() -> str:
    return(
        f'{{white_link}} ({italic("white pieces")}, {{white_tz}}) vs '
        f'{{black_link}} ({italic("black pieces")}, {{black_tz}})\n'
    )

def _pairing_text() -> str:
    return(
        f'{{white_link}} ({italic("white pieces")}) vs '
        f'{{black_link}} ({italic("black pieces")})\n'
    )


def _notify_alternate_and_opponent(league, aa):
    captain = aa.team.captain()
    if captain is not None:
        captain_text = f" The team captain is {userlink_silent(_slack_user(captain))}."
    else:
        captain_text = ''

    team_pairing = aa.team.get_teampairing(aa.round)
    if team_pairing is None:
        # Round hasn't started yet
        message_to_alternate = (
            f"{userlink_silent(_slack_user(aa.player))}: You will be playing on board "
            f'{aa.board_number} of "{aa.team.name}" for '
            f"round {aa.round.number}.{captain_text}"
        )
        _message_user(
            league=league,
            username=_slack_user(aa.player).lichess_username,
            text=message_to_alternate,
            userid=aa.player.slack_user_id,
        )
        return None

    pairing = team_pairing.teamplayerpairing_set.filter(board_number=aa.board_number).exclude(
        white=None).exclude(black=None).nocache().first()
    if pairing is None:
        # No pairing yet for some reason
        message_to_alternate = (
            f"{userlink_silent(_slack_user(aa.player))}: You will be playing on board "
            f'{aa.board_number} of "{aa.team.name}" for '
            f"round {aa.round.number}.{captain_text}"
        )
        _message_user(
            league=league,
            username=_slack_user(aa.player).lichess_username,
            text=message_to_alternate,
            userid=aa.player.slack_user_id,
        )
        return None

    opponent = pairing.black if pairing.white_team() == aa.team else pairing.white
    if not opponent.is_available_for(aa.round):
        # Still looking for an alternate for the opponent
        message_to_alternate = (
            f"{userlink_silent(_slack_user(aa.player))}: You are playing on board "
            f'{aa.board_number} of "{aa.team.name}".{captain_text}\n'
            "I am still searching for another alternate for you to play,"
            " please be patient."
        )
        _message_user(
            league=league,
            username=_slack_user(aa.player).lichess_username,
            text=message_to_alternate,
            userid=aa.player.slack_user_id,
        )
        return None

    # Normal assignment
    message_to_alternate = (
        f"{userlink_silent(_slack_user(aa.player))}: You are playing on board "
        f'{aa.board_number} of "{aa.team.name}".{captain_text}\n'
        f"Please contact your opponent, {userlink_silent(_slack_user(opponent))}, "
        "as soon as possible."
    )
    _message_user(
        league=league,
        username=_slack_user(aa.player).lichess_username,
        text=message_to_alternate,
        userid=aa.player.slack_user_id,
    )

    # Send a DM to the opponent
    if aa.player == aa.replaced_player:
        message_to_opponent = (
            f"{userlink_silent(_slack_user(opponent))}: Your opponent, "
            f"{userlink_silent(_slack_user(aa.replaced_player))}, no longer requires "
            f"an alternate. Please contact {userlink_silent(_slack_user(aa.player))} "
            "as soon as possible."
        )
    elif aa.replaced_player is not None:
        message_to_opponent = (
            f"{userlink_silent(_slack_user(opponent))}: Your opponent, "
            f"{userlink_silent(_slack_user(aa.replaced_player))}, has been replaced by "
            "an alternate. Please contact your new opponent, "
            f"{userlink_silent(_slack_user(aa.player))}, as soon as possible."
        )
    else:
        message_to_opponent = (
            f"{userlink_silent(_slack_user(opponent))}: Your opponent has been "
            "replaced by an alternate. Please contact your new opponent, "
            f"{userlink_silent(_slack_user(aa.player))}, as soon as possible."
        )
    _message_user(
        league=league,
        username=_slack_user(opponent).lichess_username,
        text=message_to_opponent,
        userid=opponent.slack_user_id,
    )

    # Send configured notifications
    im_msg = (
        'You have been paired for Round {round} in {season}.\n'
        f"{_pairing_text_tz()}"
        "Send a direct message to your opponent, "
        f'{{opponent_link}}, as soon as possible.\n'
        'When you have agreed on a time, post it in {scheduling_channel_link}.'
    )

    mp_msg = 'You have been paired for Round {round} in {season}.\n' \
             + _pairing_text_tz() \
             + 'Message your opponent here as soon as possible.\n' \
             + 'When you have agreed on a time, post it in {scheduling_channel_link}.'

    li_subject = 'Round {round} - {league}'
    li_msg = 'You have been paired for Round {round} in {season}.\n' \
             + '@{white} (white pieces, {white_tz}) vs @{black} (black pieces, {black_tz})\n' \
             + 'Message your opponent on Slack as soon as possible.\n' \
             + '{slack_url}\n' \
             + 'When you have agreed on a time, post it in {scheduling_channel}.'

    send_pairing_notification('round_started', pairing, im_msg, mp_msg, li_subject, li_msg)

    return opponent


@receiver(signals.alternate_needed, dispatch_uid='heltour.tournament.notify')
def alternate_needed(alternate, round_, response_time, accept_url, decline_url, **kwargs):
    league = round_.season.league
    player = alternate.season_player.player
    setting = PlayerNotificationSetting.get_or_default(player=player, type='alternate_needed',
                                                       league=league, offset=None)

    # Send a DM to the alternate, regardless of settings
    round_str = "this round" if round_.publish_pairings else f"round {round_.number}"
    message = (
        f"{userlink_silent(_slack_user(alternate.season_player))}: A team needs an "
        f"alternate for {round_str}. Would you like to play? Please click one of the "
        f"following links within {_offset_str(response_time)}.\n"
        f'{link(url=abs_url(accept_url), text="Yes, I want to play")}\n'
        f'{link(url=abs_url(decline_url), text="No, maybe next week")}'
    )
    _message_user(
        league=league,
        username=_slack_user(player).lichess_username,
        text=message,
        userid=player.slack_user_id,
    )

    if setting.enable_lichess_mail:
        # Send a lichess message
        li_subject = f"Round {round_.number} - {league.name}"
        li_msg = (
            f"A team needs an alternate for {round_str}. Please check Slack for more "
            f"information.\n{dm_link(usernames=[], userids=[], add_bot=True)}"
            # dm_link usernames empty, because the listening bot is added automatically
        )
        _lichess_message(
            league=league,
            username=_slack_user(player).lichess_username,
            subject=li_subject,
            text=li_msg
        )


@receiver(signals.alternate_spots_filled, dispatch_uid='heltour.tournament.notify')
def alternate_spots_filled(alternate, response_time, **kwargs):
    league = alternate.season_player.season.league
    # Send a DM to the alternate
    if alternate.status == 'unresponsive':
        message = 'All available alternate spots have now been filled. You\'ve been moved to the bottom of the list since you didn\'t respond within %s.' % _offset_str(
            response_time)
    else:
        message = 'All available alternate spots have now been filled. You\'ll be notified again if another spot opens.'
    _message_user(
        league=league,
        username=_slack_user(alternate.season_player).lichess_username,
        text=message,
        userid=alternate.season_player.player.slack_user_id,
    )


# TODO: Special notification for cancelling a search/reassigning the original player?

def _offset_str(offset):
    if offset is None:
        return '?'
    s = offset.total_seconds()
    if s == 3600:
        return '1 hour'
    elif s % 3600 == 0:
        return '%d hours' % (s / 3600)
    else:
        return '%d minutes' % (s / 60)


def send_pairing_notification(type_, pairing, im_msg, mp_msg, li_subject, li_msg, offset=None,
                              player=None):
    if pairing.white is None or pairing.black is None:
        return
    round_ = pairing.get_round()
    season = round_.season
    league = season.league
    scheduling = LeagueChannel.objects.filter(league=league, type='scheduling').first()
    white = pairing.white.lichess_username.lower()
    black = pairing.black.lichess_username.lower()
    white_id = pairing.white.slack_user_id
    black_id = pairing.black.slack_user_id

    white_setting = PlayerNotificationSetting.get_or_default(
        player=pairing.white, type=type_, league=league, offset=offset
    )
    black_setting = PlayerNotificationSetting.get_or_default(
        player=pairing.black, type=type_, league=league, offset=offset
    )
    use_mpim = bool(
        white_setting.enable_slack_mpim and black_setting.enable_slack_mpim and mp_msg
    )
    send_to_white = player is None or player == pairing.white
    send_to_black = player is None or player == pairing.black

    white_link = userlink_silent(_slack_user(pairing.white))
    black_link = userlink_silent(_slack_user(pairing.black))

    common_params = {
        "white": white,
        "white_link": white_link,
        'white_tz': pairing.white.timezone_str,
        "black": black,
        "black_link": black_link,
        'black_tz': pairing.black.timezone_str,
        'round': round_.number,
        'season': season.name,
        'league': league.name,
        'time_control': league.time_control,
        'offset': _offset_str(offset),
        'contact_period': _offset_str(league.get_leaguesetting().contact_period),
        'scheduling_channel': scheduling.slack_channel if scheduling is not None else '#scheduling',
        'scheduling_channel_link': scheduling.channel_link() if scheduling is not None else '#scheduling'
    }
    white_params = {
        "opponent": black,
        "opponent_link": black_link,
        'color': 'white',
        'slack_url': dm_link(usernames=[black], userids=[black_id], add_bot=use_mpim),
    }
    white_params.update(common_params)
    black_params = {
        "opponent": white,
        "opponent_link": white_link,
        'color': 'black',
        "slack_url": dm_link(usernames=[white], userids=[white_id], add_bot=use_mpim),
    }
    black_params.update(common_params)

    # Send slack ims
    if send_to_white and (
        white_setting.enable_slack_im or white_setting.enable_slack_mpim) and not use_mpim and im_msg:
        _message_user(
            league=league,
            username=white,
            text=im_msg.format(**white_params),
            userid=white_id,
        )
    if send_to_black and (
        black_setting.enable_slack_im or black_setting.enable_slack_mpim) and not use_mpim and im_msg:
        _message_user(
            league=league,
            username=black,
            text=im_msg.format(**black_params),
            userid=black_id,
        )
    # Send slack mpim
    if send_to_white and use_mpim:
        _message_multiple_users(
            league=league,
            usernames=[white, black],
            text=mp_msg.format(**common_params),
            userids=[white_id, black_id],
        )

    # Send lichess mails second.
    if send_to_white and white_setting.enable_lichess_mail and li_subject and li_msg:
        _lichess_message(league, white, li_subject.format(**white_params),
                         li_msg.format(**white_params))
    if send_to_black and black_setting.enable_lichess_mail and li_subject and li_msg:
        _lichess_message(league, black, li_subject.format(**black_params),
                         li_msg.format(**black_params))


def send_bye_notification(
        *,
        player: Player,
        round_: Round,
        im_msg: str,
        li_subject: str,
        li_msg: str,
) -> None:
    season = round_.season
    league = season.league
    setting = PlayerNotificationSetting.get_or_default(
        player=player, type="round_started", league=league, offset=None
    )
    playername = player.lichess_username.lower()
    params = {
        "round": round_.number,
        "season": season.name,
        "league": league.name,
    }
    if (setting.enable_slack_im or setting.enable_slack_mpim) and im_msg:
        _message_user(
            league=league,
            username=playername,
            text=im_msg.format(**params),
            userid=player.slack_user_id,
        )
    if setting.enable_lichess_mail and li_subject and li_msg:
        _lichess_message(
            league=league,
            username=playername,
            subject=li_subject.format(**params),
            text=li_msg.format(**params),
        )



@receiver(signals.notify_players_round_start, dispatch_uid='heltour.tournament.notify')
def notify_players_round_start(round_, **kwargs):
    im_msg = (
        'You have been paired for Round {round} in {season}.\n'
        f"{_pairing_text_tz()}"
        "Send a direct message to your opponent, "
        "{opponent_link}, within {contact_period}.\n"
        "When you have agreed on a time, post it in {scheduling_channel_link}."
    )

    mp_msg = 'You have been paired for Round {round} in {season}.\n' \
             + _pairing_text_tz() \
             + 'Message your opponent here within {contact_period}.\n' \
             + 'When you have agreed on a time, post it in {scheduling_channel_link}.'

    li_subject = 'Round {round} - {league}'
    li_msg = 'You have been paired for Round {round} in {season}.\n' \
             + '@{white} (white pieces, {white_tz}) vs @{black} (black pieces, {black_tz})\n' \
             + 'Message your opponent on Slack within {contact_period}.\n' \
             + '{slack_url}\n' \
             + 'When you have agreed on a time, post it in {scheduling_channel}.'

    season = round_.season
    league = season.league
    if not league.enable_notifications:
        return
    if not round_.publish_pairings or round_.is_completed:
        _round_log(round_).error(
            "Could not send round start notifications due to incorrect round state"
        )
        return
    unavailable_players = {pa.player for pa in
                           PlayerAvailability.objects.filter(round=round_, is_available=False) \
                               .select_related('player').nocache()}

    with cache.lock('round_start'):
        for pairing in round_.pairings.select_related('white', 'black'):
            if season.alternates_manager_enabled() and (
                pairing.white in unavailable_players or pairing.black in unavailable_players):
                # Don't send a notification, since the alternates manager will handle it
                continue
            send_pairing_notification('round_started', pairing, im_msg, mp_msg, li_subject, li_msg)
            time.sleep(settings.SLEEP_UNIT)
        # in theory there should only be one pairings-bye per round
        # but i am not completely certain, so let's loop over that one bye just in case.
        for bye in PlayerBye.objects.filter(
            round=round_, type="full-point-pairing-bye"
        ):
            msg = (
                "You have been given a full-point bye for Round {round} in {season} "
                "due to there being an odd number of players.\n"
                "If you have any questions, please summon the league mods. "
                "They may be able to find a pairing for you before the end of the round."
            )
            send_bye_notification(
                player=bye.player,
                round_=round_,
                im_msg=msg,
                li_subject=li_subject,
                li_msg=msg,
            )



@receiver(signals.notify_players_late_pairing, dispatch_uid='heltour.tournament.notify')
def notify_players_late_pairing(round_, pairing, **kwargs):
    im_msg = (
        'You have been paired for Round {round} in {season}.\n'
        f"{_pairing_text_tz()}"
        "Send a direct message to your opponent, "
        "{opponent_link}, within {contact_period}.\n"
        "When you have agreed on a time, post it in {scheduling_channel_link}."
    )

    mp_msg = 'You have been paired for Round {round} in {season}.\n' \
             + _pairing_text_tz() \
             + 'Message your opponent here within {contact_period}.\n' \
             + 'When you have agreed on a time, post it in {scheduling_channel_link}.'

    li_subject = 'Round {round} - {league}'
    li_msg = 'You have been paired for Round {round} in {season}.\n' \
             + '@{white} (white pieces, {white_tz}) vs @{black} (black pieces, {black_tz})\n' \
             + 'Message your opponent on Slack within {contact_period}.\n' \
             + '{slack_url}\n' \
             + 'When you have agreed on a time, post it in {scheduling_channel}.'

    season = round_.season
    league = season.league
    if not league.enable_notifications:
        return
    if not round_.publish_pairings or round_.is_completed:
        _round_log(round_).about(pairing=pairing).error(
            "Could not send round start notifications due to incorrect round state"
        )
        return

    send_pairing_notification('round_started', pairing, im_msg, mp_msg, li_subject, li_msg)
    time.sleep(settings.SLEEP_UNIT)


@receiver(
    signals.notify_players_game_scheduled, dispatch_uid="heltour.tournament.notify"
)
def notify_players_game_scheduled(round_, pairing, **kwargs):
    # if scheduled_time is None, a mod removed a scheduled time, usually on request:
    if pairing.scheduled_time is None:
        return
    league = round_.get_league()
    league_setting = league.get_leaguesetting()
    if not league_setting.start_games:
        return
    time_part = (
        f"Your game has been scheduled for {pairing.scheduled_time:%A, %H:%M UTC}."
        "\nYou can agree to the game being started automatically on lichess at that time"
    )
    condition_part = (
        "The game will only be started automatically "
        "if your opponent agrees to it as well."
    )
    confirm_url = abs_url(reverse("by_league:confirm_scheduled_time", args=[league.tag]))
    im_msg = f'{time_part} {link(url=confirm_url, text="here")}. {condition_part}'

    li_subject = f"Round {round_} - {league}"
    li_msg = f"{time_part} here: {confirm_url} - {condition_part}"
    send_pairing_notification(
        type_="game_scheduled",
        pairing=pairing,
        im_msg=im_msg,
        mp_msg=im_msg,
        li_subject=li_subject,
        li_msg=li_msg,
    )


@receiver(signals.notify_players_game_time, dispatch_uid='heltour.tournament.notify')
def notify_players_game_time(pairing, **kwargs):
    im_msg = 'Your game is about to start.\n' \
             + _pairing_text() \
             + f'Send a {link(url="https://lichess.org/?user={opponent}#friend", text="lichess challenge")} for a rated {{time_control}} game as {{color}}.'

    mp_msg = 'Your game is about to start.\n' \
             + _pairing_text() \
             + 'Send a lichess challenge for a rated {time_control} game.'

    li_subject = 'Round {round} - {league}'
    li_msg = 'Your game is about to start.\n' \
             + '@{white} (white pieces) vs @{black} (black pieces)\n' \
             + 'Send a challenge for a rated {time_control} game as {color}.\n' \
             + 'https://lichess.org/?user={opponent}#friend'

    if pairing.game_link == '' and pairing.result == '':
        send_pairing_notification('game_time', pairing, im_msg, mp_msg, li_subject, li_msg)


@receiver(signals.notify_players_game_started, dispatch_uid='heltour.tournament.notify')
def notify_players_game_started(*, pairing, do_clockstart, clockstart_in, gameid, **kwargs):
    im_msg = (
        'We created your game.\n'
        f'{link(url=get_gamelink_from_gameid(gameid), text="Please join it here")}.'
    )
    if do_clockstart:
        im_msg = f'{im_msg}\nClocks will start in about {clockstart_in} minutes, but you can start making moves at any time.'
    
    mp_msg = im_msg
    li_subject = '' # sent via bulk pairing api
    li_msg = ''
    send_pairing_notification('game_started', pairing, im_msg, mp_msg, li_subject, li_msg)


@receiver(signals.before_game_time, dispatch_uid='heltour.tournament.notify')
def before_game_time(player, pairing, offset, **kwargs):
    im_msg = 'Reminder: Your game will start in {offset}.\n' \
             + _pairing_text()

    mp_msg = 'Reminder: Your game will start in {offset}.'

    li_subject = 'Round {round} - {league}'
    li_msg = 'Reminder: Your game will start in {offset}.\n' \
             + '@{white} (white pieces) vs @{black} (black pieces)'

    if pairing.game_link == '' and pairing.result == '':
        send_pairing_notification('before_game_time', pairing, im_msg, mp_msg, li_subject, li_msg,
                                  offset, player)


@receiver(signals.notify_players_unscheduled, dispatch_uid='heltour.tournament.notify')
def notify_players_unscheduled(round_, **kwargs):
    im_msg = 'Reminder: Your game is currently unscheduled.\n' \
             + _pairing_text() \
             + 'When you have agreed on a time, post it in {scheduling_channel_link}.\n' \
             + 'If you have any issues, please contact a mod.'

    mp_msg = 'Reminder: Your game is currently unscheduled.\n' \
             + 'When you have agreed on a time, post it in {scheduling_channel_link}.\n' \
             + 'If you have any issues, please contact a mod.'

    li_subject = 'Round {round} - {league}'
    li_msg = 'Reminder: Your game is currently unscheduled.\n' \
             + '@{white} (white pieces) vs @{black} (black pieces)\n' \
             + 'When you have agreed on a time, post it in {scheduling_channel}.\n' \
             + 'If you have any issues, please contact a mod.'

    season = round_.season
    league = season.league
    if not league.enable_notifications:
        return
    if not round_.publish_pairings or round_.is_completed:
        _round_log(round_).error(
            "Could not send unscheduled notifications due to incorrect round state"
        )
        return
    unavailable_players = {pa.player for pa in
                           PlayerAvailability.objects.filter(round=round_, is_available=False) \
                               .select_related('player').nocache()}
    for pairing in round_.pairings.filter(result='', game_link='',
                                          scheduled_time=None).select_related('white', 'black'):
        if season.alternates_manager_enabled() and (
            pairing.white in unavailable_players or pairing.black in unavailable_players):
            # Don't send a notification, since the alternates manager is searching for an alternate
            continue
        send_pairing_notification('unscheduled_game', pairing, im_msg, mp_msg, li_subject, li_msg)
        time.sleep(settings.SLEEP_UNIT)


@receiver(signals.game_warning, dispatch_uid='heltour.tournament.notify')
def game_warning(pairing, warning, **kwargs):
    mistakepart = ('If this was a mistake, please correct it and try again.\n'
             'If this is not a league game, you may ignore this message.')

    im_msg = f"Important: Your game is not valid because {bold(warning)}\n{mistakepart}"

    mp_msg = im_msg

    li_subject = 'Round {round} - {league}'
    li_msg = f"Important: Your game is not valid because {warning}\n{mistakepart}"

    send_pairing_notification('game_warning', pairing, im_msg, mp_msg, li_subject, li_msg)


@receiver(signals.mod_request_created, dispatch_uid='heltour.tournament.notify')
def mod_request_created(instance, **kwargs):
    review_url = abs_url(reverse('admin:tournament_modrequest_review', args=[instance.pk]))
    message = (
        f"{userlink_silent(_slack_user(instance.requester))} created a request: "
        f"{link(url=review_url, text=instance.get_type_display())}"
    )
    _send_notification('mod', instance.season.league, message)


@receiver(signals.mod_request_approved, dispatch_uid='heltour.tournament.notify')
def mod_request_approved(instance, **kwargs):
    if instance.status_changed_by == 'System':
        message = 'Auto-approved.'
        if instance.response:
            message += ' Response: %s' % instance.response
    else:
        review_url = abs_url(reverse('admin:tournament_modrequest_review', args=[instance.pk]))
        message = (
            f"{instance.status_changed_by} approved a request by "
            f"{userlink_silent(_slack_user(instance.requester))}: "
            f"{link(text=instance.get_type_display(), url=review_url)}"
        )
    _send_notification('mod', instance.season.league, message)

    message = 'Your request for %s (%s) has been approved.' % (
        instance.season, instance.get_type_display())
    if instance.response:
        message += ' %s' % instance.response
    _message_user(
        league=instance.season.league,
        username=_slack_user(instance.requester).lichess_username,
        text=message,
        userid=instance.requester.slack_user_id,
    )


@receiver(signals.mod_request_rejected, dispatch_uid='heltour.tournament.notify')
def mod_request_rejected(instance, **kwargs):
    if instance.status_changed_by == 'System':
        message = 'Auto-rejected.'
        if instance.response:
            message += ' Response: %s' % instance.response
    else:
        review_url = abs_url(reverse('admin:tournament_modrequest_review', args=[instance.pk]))
        message = (
            f"{userlink_silent(_slack_user(instance.status_changed_by))} rejected a request by "
            f"{userlink_silent(_slack_user(instance.requester))}: "
            f"{link(url=review_url, text=instance.get_type_display())}"
        )
    _send_notification('mod', instance.season.league, message)

    message = 'Your request for %s (%s) has been declined.' % (
        instance.season, instance.get_type_display())
    if instance.response:
        message += ' %s' % instance.response
    _message_user(
        league=instance.season.league,
        username=_slack_user(instance.requester).lichess_username,
        text=message,
        userid=instance.requester.slack_user_id,
    )


@receiver(signals.notify_unresponsive, dispatch_uid='heltour.tournament.notify')
def notify_unresponsive(round_, player, punishment, allow_continue, pairing, **kwargs):
    season = round_.season
    league = season.league
    appeal_url = abs_url(reverse('by_league:by_season:modrequest',
                                 args=[league.tag, season.tag, 'appeal_late_response']))
    message = (
        f"Notice: You haven't messaged your {league.name} opponent in the provided "
        f"chat. You are required to message your opponent within "
        f"{_offset_str(league.get_leaguesetting().contact_period)} of the round start. "
        f"{punishment}\nIf you've messaged your opponent elsewhere, "
        f'{link(url=appeal_url, text="click here")} to send a screenshot to the mods.'
    )
    if allow_continue:
        continue_url = abs_url(reverse('by_league:by_season:modrequest',
                                       args=[league.tag, season.tag, 'request_continuation']))
        message = (
            f"{message}\nIf you haven't but want to continue playing next round, "
            f'{link(url=continue_url, text="click here")}'
        )
    _message_user(
        league=league,
        username=_slack_user(player).lichess_username,
        text=message,
        userid=player.slack_user_id,
    )

    if league.competitor_type == 'team':
        tpp = pairing.teamplayerpairing
        if tpp.white == player:
            team = tpp.white_team()
        else:
            team = tpp.black_team()
        message = (
            f"{_captains_ping(team, round_)} {userlink_silent(_slack_user(player))} "
            f'appears to be unresponsive on board {tpp.board_number} of "{team.name}" '
            f"in round {round_.number}."
        )
        _send_notification('captains', league, message)


@receiver(signals.notify_scheduling_draw_claim, dispatch_uid='heltour.tournament.notify')
def notify_scheduling_draw_claim(round_, player, **kwargs):
    season = round_.season
    league = season.league
    appeal_url = abs_url(reverse('by_league:by_season:modrequest',
                                 args=[league.tag, season.tag, 'appeal_draw_scheduling']))
    message = (
        f"Notice: Your {league.name} game has been ruled a scheduling draw. "
        f'If you disagree with this, {link(url=appeal_url, text="click here")} to appeal. '
        "Please provide reasons and a screenshot of the conversation with your opponent.")
    _message_user(
        league=league,
        username=_slack_user(player).lichess_username,
        text=message,
        userid=player.slack_user_id,
    )


@receiver(signals.notify_opponent_unresponsive, dispatch_uid='heltour.tournament.notify')
def notify_opponent_unresponsive(round_, player, opponent, pairing, **kwargs):
    season = round_.season
    league = season.league
    if league.competitor_type != 'team':
        message = (
            f"Notice: Your {league.name} opponent, "
            f"{userlink_silent(_slack_user(opponent))}, hasn't messaged you in the "
            "provided chat. If they haven't contacted you, you're entitled to a win by "
            "forfeit. Contact a mod to request a new pairing."
        )
        _message_user(
            league=league,
            username=_slack_user(player).lichess_username,
            text=message,
            userid=player.slack_user_id,
        )


@receiver(signals.notify_noshow, dispatch_uid='heltour.tournament.notify')
def notify_noshow(round_, player, opponent, **kwargs):
    season = round_.season
    league = season.league
    claim_url = abs_url(reverse('by_league:by_season:modrequest',
                                args=[league.tag, season.tag, 'claim_win_noshow']))
    message = (
        f"Notice: It appears your opponent, {userlink_silent(_slack_user(opponent))}, "
        f"has not shown up for your scheduled game time in {league.name}. "
        f'To claim a win by forfeit, {link(url=claim_url, text="click here")}.'
    )
    _message_user(
        league=league,
        username=_slack_user(player).lichess_username,
        text=message,
        userid=player.slack_user_id,
    )


@receiver(signals.notify_noshow_claim, dispatch_uid='heltour.tournament.notify')
def notify_noshow_claim(round_, player, punishment, allow_continue, **kwargs):
    season = round_.season
    league = season.league
    appeal_url = abs_url(
        reverse('by_league:by_season:modrequest', args=[league.tag, season.tag, 'appeal_noshow']))
    message = (
        f"Notice: You didn't show up for your scheduled game time in {league.name}. "
        "Your opponent has been given a win by forfeit. "
        f'{punishment}\nTo appeal, {link(url=appeal_url, text="click here")}.'
    )
    if allow_continue:
        continue_url = abs_url(reverse('by_league:by_season:modrequest',
                                       args=[league.tag, season.tag, 'request_continuation']))
        message = (
            f"{message}\nOtherwise, if you want to continue playing next round, "
            f'{link(url=continue_url, text="click here")}.\nNote '
            "that you can reach out to your opponent and try to reschedule the game."
        )
    _message_user(
        league=league,
        username=_slack_user(player).lichess_username,
        text=message,
        userid=player.slack_user_id,
    )


@receiver(signals.notify_mods_unresponsive, dispatch_uid='heltour.tournament.notify')
def notify_mods_unresponsive(round_, warnings, yellows, reds, **kwargs):
    season = round_.season
    league = season.league

    def list_str(players):
        if players:
            users = sorted(
                (_slack_user(p) for p in players), key=lambda u: u.lichess_username
            )
            return ", ".join(userlink_silent(u) for u in users)
        else:
            return '(no players)'

    message = 'The following actions have been taken for unresponsive players:' \
              + '\nWarning - %s' % list_str(warnings) \
              + '\nYellow Card - %s' % list_str(yellows) \
              + '\nRed Card - %s' % list_str(reds)
    _send_notification('mod', league, message)


@receiver(signals.slack_account_linked, dispatch_uid='heltour.tournament.notify')
def slack_account_linked(lichess_username, slack_user_id, **kwargs):
    direct_user_message(
        username=lichess_username.lower(),
        text=(
            "Your account has been successfully linked to "
            f"the lichess account {lichess_username}. "
            "Contact a moderator if this is incorrect."
        ),
        userid=slack_user_id,
    )


def _slack_user(obj) -> SlackUser:
    username = "?"
    slack_id = ""
    if hasattr(obj, "player"):
        return SlackUser(
            id=obj.player.slack_user_id,
            lichess_username=obj.player.lichess_username.lower(),
        )
    if obj is None:
        return SlackUser(lichess_username="?")
    if hasattr(obj, "lichess_username"):
        username = obj.lichess_username.lower()
    else:
        username = str(obj).lower()
    if hasattr(obj, "slack_user_id"):
        slack_id = obj.slack_user_id
    return SlackUser(id=slack_id, lichess_username=username)


def _captains_ping(team, round_):
    captains = []
    captain = team.captain()
    if captain is not None:
        captains.append(captain)
    opp = team.get_opponent(round_)
    if opp is not None:
        opp_captain = opp.captain()
        if opp_captain is not None:
            captains.append(opp_captain)
    return (
        ""
        if len(captains) == 0
        else f"{userlink_ping(_slack_user(captains[0]))}:"
        if len(captains) == 1
        else (
            f"{userlink_ping(_slack_user(captains[0]))},"
            f" {userlink_ping(_slack_user(captains[1]))}:"
        )
    )
