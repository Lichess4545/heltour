import time
from platform import python_version

import requests
import structlog
from django import __version__ as djangoversion
from django.conf import settings
from django.core.cache import cache
from django.http.response import HttpResponse, JsonResponse
from django.utils.crypto import get_random_string
from django.views.decorators.csrf import csrf_exempt

from heltour.api_worker import metrics, worker
from heltour.settings import HELTOUR_VERSION

logger = structlog.get_logger(__name__)

# Optimize for typical rate limits: 1, 2, 5, 10 minutes
retry_wait_times = {0: 60, 1: 60, 2: 180, 3: 300, 4: 600}


def _get_lichess_api_token():
    return settings.LICHESS_API_TOKEN or None


def _do_lichess_api_call(
    redis_key,
    path,
    method,
    post_data,
    params,
    priority,
    max_retries,
    format,
    content_type=None,
    retry_count=0,
) -> None:
    url = settings.LICHESS_DOMAIN  + path
    token = _get_lichess_api_token()


    log = logger.bind(
        http_method=method,
        lichess_path=path,
        attempts=retry_count + 1,
        max_retries=max_retries,
    )
    log.info("API call")

    try:
        headers = {
            "User-Agent": f"Lichess4545 (heltour/{HELTOUR_VERSION}; django/{djangoversion}; python/{python_version()})",
        }
        if token:
            headers['Authorization'] = 'Bearer %s' % token
        if format:
            headers['Accept'] = format
        if content_type:
            headers['Content-Type'] = content_type
        with metrics.REQUEST_DURATION.time():
            try:
                if method == 'POST':
                    r = requests.post(url, params=params, data=post_data, headers=headers)
                else:
                    r = requests.get(url, params, headers=headers)
            except Exception:
                metrics.count_request(method, None)
                raise
        metrics.count_request(method, r)
        log = log.about(response=r)

        if r.status_code >= 400 and r.status_code < 500 and r.status_code != 429:
            # Unrecoverable error
            log.info("API Client Error")
            cache.set(redis_key, f'CLIENT-ERROR: [{r.status_code}] {r.text}', timeout=60)
            time.sleep(settings.SLEEP_UNIT*2)
            return

        if r.status_code == 200:
            # Success
            log.info("API success")
            cache.set(redis_key, r.text, timeout=60)
            time.sleep(settings.SLEEP_UNIT*2)
            return

        log.warning("API status code")

    except Exception as e:
        log.error("API unexpected error", error=e)
        r = None

    # Failure
    if retry_count >= max_retries:
        log.error("API exceeded maximum retries")
        cache.set(redis_key, '', timeout=60)
        metrics.GAVE_UP.inc()
    else:
        # Retry
        log.warning("API queuing retry")
        worker.queue_work(priority, _do_lichess_api_call, redis_key, path, method, post_data,
                          params, priority, max_retries, format, content_type, retry_count + 1)
        metrics.RETRIES.inc()

    if r is not None and r.status_code == 429:
        # Too many requests
        wait_time = retry_wait_times.get(retry_count, 600)
        log.warning("API 429, sleeping", retry_in_seconds=wait_time)
        metrics.RATE_LIMIT_SLEEP.inc(wait_time)
        time.sleep(wait_time)
    else:
        time.sleep(settings.SLEEP_UNIT*2)


@csrf_exempt
def lichess_api_call(request, path):
    params = request.GET.dict()
    priority = int(params.pop('priority', 0))
    max_retries = int(params.pop('max_retries', 5))
    format = params.pop('format', None)
    content_type = params.pop('content_type', None)
    redis_key = get_random_string(length=16)

    # support either a form encoded body or a raw body
    post_data = request.POST.dict()
    if len(post_data) == 0:
        post_data = request.body.decode('utf-8')

    worker.queue_work(priority, _do_lichess_api_call, redis_key, path, request.method,
                      post_data, params, priority, max_retries, format, content_type)
    return HttpResponse(redis_key)

@csrf_exempt
def watch(request):
    game_ids = request.body.decode('utf-8').split(',')
    result = worker.watch_games(game_ids)
    return JsonResponse({'result': result})


@csrf_exempt
def watch_add(request):
    game_id = request.body.decode('utf-8')
    worker.add_watch(game_id)
    return JsonResponse({'ok': True})
