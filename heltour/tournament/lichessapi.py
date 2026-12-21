import json
import time

import requests
import structlog
from django.conf import settings
from django.core.cache import cache

from heltour.tournament import metrics

logger = structlog.get_logger(__name__)


def _apicall(url, timeout=1800, check_interval=0.1, post_data=None, call="other"):
    with metrics.LICHESS_CLIENT_WAIT.labels(call).time():
        # Make a request to the local API worker to put the result of a lichess API call into the redis cache
        if post_data:
            r = requests.post(url, data=post_data)
        else:
            r = requests.get(url)
        if r.status_code != 200:
            # Retry once
            if post_data:
                r = requests.post(url, data=post_data)
            else:
                r = requests.get(url)
            if r.status_code != 200:
                metrics.LICHESS_CLIENT_ERRORS.labels(call, "worker_http").inc()
                raise ApiWorkerError('API worker returned HTTP %s for %s' % (r.status_code, url))
        # This is the key we'll use to obtain the result, which may not be set yet
        redis_key = r.text

        # Wait until the result is set in redis (with a timeout)
        time_spent = 0
        while True:
            result = cache.get(redis_key)
            if result is not None:
                return result
            time.sleep(check_interval)
            time_spent += check_interval
            if time_spent >= timeout:
                metrics.LICHESS_CLIENT_ERRORS.labels(call, "timeout").inc()
                raise ApiWorkerError('Timeout for %s' % url)

def _apicall_with_error_parsing(*args, call="other", **kwargs):
    result = _apicall(*args, call=call, **kwargs)
    if result == '':
        metrics.LICHESS_CLIENT_ERRORS.labels(call, "failed").inc()
        raise ApiWorkerError('API failure')
    if result.startswith("CLIENT-ERROR: "):
        metrics.LICHESS_CLIENT_ERRORS.labels(call, "client_error").inc()
        raise ApiClientError(f'API failure: {result}')
    return result

def get_user_meta(lichess_username, priority=0, max_retries=5, timeout=1800):
    url = '%s/lichessapi/api/user/%s?priority=%s&max_retries=%s' % (
        settings.API_WORKER_HOST, lichess_username, priority, max_retries)
    result = _apicall_with_error_parsing(url, timeout, call='get_user_meta')
    return json.loads(result)


def enumerate_user_metas(lichess_usernames, priority=0, max_retries=5, timeout=1800):
    url = '%s/lichessapi/api/users?with_moves=1&priority=%s&max_retries=%s' % (
        settings.API_WORKER_HOST, priority, max_retries)
    while len(lichess_usernames) > 0:
        batch = lichess_usernames[:300]
        result = _apicall_with_error_parsing(url, timeout, post_data=','.join(batch), call='enumerate_user_metas')
        for meta in json.loads(result):
            yield meta
        lichess_usernames = lichess_usernames[300:]


def enumerate_user_statuses(lichess_usernames, priority=0, max_retries=5, timeout=1800):
    url = '%s/lichessapi/api/users/status?priority=%s&max_retries=%s' % (
        settings.API_WORKER_HOST, priority, max_retries)
    while len(lichess_usernames) > 0:
        batch = lichess_usernames[:40]
        result = _apicall_with_error_parsing('%s&ids=%s' % (url, ','.join(batch)), timeout, call='enumerate_user_statuses')
        for status in json.loads(result):
            yield status
        lichess_usernames = lichess_usernames[40:]


def enumerate_user_classical_rating_and_games_played(lichess_team_name, priority=0, max_retries=5,
                                                     timeout=1800):
    page = 1
    while True:
        url = '%s/lichessapi/api/user?team=%s&nb=100&page=%s&priority=%s&max_retries=%s' % (
            settings.API_WORKER_HOST, lichess_team_name, page, priority, max_retries)
        result = _apicall(url, timeout, call='enumerate_user_classical_rating_and_games_played')
        if result == '':
            break
        paginator = json.loads(result)['paginator']

        for user_info in paginator['currentPageResults']:
            classical = user_info['perfs']['classical']
            yield (user_info['username'], classical['rating'], classical['games'])

        page += 1
        if page > paginator['nbPages']:
            break


def get_pgn_with_cache(gameid, priority=0, max_retries=5, timeout=1800):
    result = cache.get('pgn_%s' % gameid)
    if result is not None:
        return result
    url = '%s/lichessapi/game/export/%s.pgn?priority=%s&max_retries=%s' % (
        settings.API_WORKER_HOST, gameid, priority, max_retries)
    result = _apicall_with_error_parsing(url, timeout, call='get_pgn_with_cache')
    cache.set('pgn_%s' % gameid, result, 60 * 60 * 24)  # Cache the PGN for 24 hours
    return result


def get_game_meta(gameid, priority=0, max_retries=5, timeout=1800):
    url = '%s/lichessapi/game/export/%s?priority=%s&max_retries=%s&format=application/json' % (
        settings.API_WORKER_HOST, gameid, priority, max_retries)
    result = _apicall_with_error_parsing(url, timeout, call='get_game_meta')
    return json.loads(result)


def get_latest_game_metas(*, lichess_username, since, number, opponent, variant, priority=0, max_retries=5, timeout=1800):
    url = (f'{settings.API_WORKER_HOST}/lichessapi/api/games/user/{lichess_username}?since={since}&max={number}'
           f'&vs={opponent}&perfType="{variant}"&ongoing=true&priority={priority}&max_retries={max_retries}&format=application/x-ndjson')
    result = _apicall_with_error_parsing(url, timeout, call='get_latest_game_metas')
    return [json.loads(g) for g in result.split('\n') if g.strip()]


# Sends a mail on lichess
def send_mail(
    lichess_username: str,
    subject: str,
    text: str,
    priority: int = 0,
    max_retries: int = 5,
    timeout: int = 1800
) -> None:
    url = (
        f"{settings.API_WORKER_HOST}/lichessapi/inbox/{lichess_username}"
        f"?priority={priority}&max_retries={max_retries}"
    )
    post_data = {"text": f"{subject}\n{text}"}
    result_json = _apicall_with_error_parsing(
        url=url,
        timeout=timeout,
        post_data=post_data,
        call='send_mail',
    )
    result = json.loads(result_json)
    if "ok" not in result or not result["ok"]:
        logger.error("Error sending mail", lichess_user=lichess_username)


def watch_games(game_ids):
    try:
        url = '%s/watch/' % (settings.API_WORKER_HOST)
        r = requests.post(url, data=','.join(game_ids))
        return r.json()['result']
    except Exception:
        logger.exception("Error watching games", games=len(game_ids))
        return []


def add_watch(game_id):
    try:
        url = '%s/watch/add/' % (settings.API_WORKER_HOST)
        requests.post(url, data=game_id)
    except Exception:
        logger.exception("Error adding watch", game_id=game_id)


# HTTP headers used to send non-API requests to lichess
_headers = {'Accept': 'application/vnd.lichess.v1+json'}

def get_peak_rating(lichess_username, perf_type):
    # This doesn't actually use the API proper, so it doesn't need the worker
    log = logger.bind(lichess_user=lichess_username, perf_type=perf_type)
    try:
        response = requests.get(
            settings.LICHESS_DOMAIN + '@/%s/perf/%s' % (lichess_username, perf_type),
            headers=_headers)
        if response.status_code != 200:
            log.about(response=response).error(
                "Received an error status when trying to retrieve peak rating on lichess"
            )
            return None
        try:
            return response.json()['stat']['highest']['int']
        # the KeyError below is caused by players who never had their rating established,
        # so lichess does not consider them to have a recorded highest rating. it can be ignored.
        except KeyError:
            return None
    except Exception:
        log.exception("Error retrieving peak rating")
        return None


def bulk_start_games(*, tokens, clock, increment, do_clockstart, clockstart, clockstart_in, variant, rated, leaguename, priority=0, max_retries=0, timeout=30):
    url = f'{settings.API_WORKER_HOST}/lichessapi/api/bulk-pairing?priority={priority}&max_retries={max_retries}&content_type=application/x-www-form-urlencoded'
    rated_param = 'true' if rated else 'false'
    if do_clockstart:
        post = f'players={tokens}&clock.limit={clock}&clock.increment={increment}&startClocksAt={clockstart}&rated={rated_param}&variant={variant}&message=Hello! Your {leaguename} game with {{opponent}} is ready. Please join it at {{game}}%0AClocks will be started in {clockstart_in} minutes, but you can begin playing at any time.&rules=noClaimWin'
    else:
        post = f'players={tokens}&clock.limit={clock}&clock.increment={increment}&rated={rated_param}&variant={variant}&message=Hello! Your {leaguename} game with {{opponent}} is ready. Please join it at {{game}}&rules=noClaimWin'
    result = _apicall_with_error_parsing(url=url, timeout=timeout, post_data=post, call='bulk_start_games')
    return json.loads(result)


def update_or_create_broadcast(
    *,
    broadcast_id: str | None = None,
    name: str,
    nrounds: int = 8,
    format_: str = "Team Swiss",
    location: str = "lichess.org",
    tc: str = "45+45",
    infoplayers: str = "",
    website: str = "lichess4545.com",
    standings: str = "",
    markdown: str = "",
    showScores: bool = True,
    showRatingDiffs: bool = True,
    teamTable: bool = True,
    players: str = "",
    teams: str = "",
    grouping: str = "",
    priority: int = 0,
    max_retries: int = 2,
    timeout: int = 30,
) -> dict:
    infoformat = f"{nrounds}-round {format_}"
    postdict = {
        "name": name,
        "info.format": infoformat,
        "info.location": location,
        "info.tc": tc,
    }
    if infoplayers:
        postdict["info.players"] = infoplayers
    if standings:
        postdict["info.standings"] = standings
    if markdown:
        postdict["markdown"] = markdown
    if not showScores:  # lichess default is true
        postdict["showScores"] = "false"
    if not showRatingDiffs:  # lichess default is true
        postdict["showRatingDiffs"] = "false"
    if teamTable:  # lichess default is false
        postdict["teamTable"] = "true"
    if players:
        postdict["players"] = players
    if teams:
        postdict["teams"] = teams
    # needs token with web:mod permission, and presumably broadcast permssions on lichess
    if grouping:
        postdict["grouping"] = grouping
    post_data = "&".join("{}={}".format(*i) for i in postdict.items())
    pre_url = f"{settings.API_WORKER_HOST}/lichessapi/broadcast/"
    post_url = (
        f"?priority={priority}&max_retries={max_retries}&"
        "content_type=application/x-www-form-urlencoded&format=application/json"
    )
    url = (
        f"{pre_url}{broadcast_id}/edit{post_url}"
        if broadcast_id
        else f"{pre_url}new{post_url}"
    )
    result = _apicall_with_error_parsing(url=url, timeout=timeout, post_data=post_data, call='update_or_create_broadcast')
    return json.loads(result)


def update_or_create_broadcast_round(
    *,
    broadcast_id: str = "",
    broadcast_round_id: str = "",
    round_number: int = 0,
    game_links: list[str] = [""],
    startsAt: int | None = None,
    startsAfterPrevious: bool = False,
    delay: int | None = None,
    status: str = "started",
    rated: int = True,
    priority: int = 0,
    max_retries: int = 2,
    timeout: int = 30,
) -> dict:
    if (not broadcast_id and not broadcast_round_id) or (
        broadcast_id and broadcast_round_id
    ):
        raise ValueError(
            "Need exactly one of either broadcast_id or boradcast_round_id"
        )
    if status not in ["new", "started", "finished"]:
        raise ValueError("status can only be new, started or finished")
    name = f"Round {round_number}"
    syncIds = " ".join(game_links)
    postdict = {
        "name": name,
        "syncIds": syncIds,
        "status": status,
    }
    if startsAt:
        postdict["startsAt"] = str(startsAt)
    if startsAfterPrevious: # lichess default is false
        postdict["startsAfterPrevious"] = "true"
    if delay:
        postdict["delay"] = str(delay)
    if not rated: # lichess default is true
        postdict["rated"] = "false"
    post_data = "&".join("{}={}".format(*i) for i in postdict.items())
    pre_url = f"{settings.API_WORKER_HOST}/lichessapi/broadcast/"
    post_url = (
        f"?priority={priority}&max_retries={max_retries}&"
        "content_type=application/x-www-form-urlencoded&format=application/json"
    )
    url = (
        f"{pre_url}{broadcast_id}/new{post_url}"
        if broadcast_id
        else f"{pre_url}round/{broadcast_round_id}/edit{post_url}"
    )
    result = _apicall_with_error_parsing(url=url, timeout=timeout, post_data=post_data, call='update_or_create_broadcast_round')
    return json.loads(result)


class ApiWorkerError(Exception):
    pass

class ApiClientError(ApiWorkerError):
    log_message = False
