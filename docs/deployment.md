# Releases and deployment

## Release a version

Run `release` from the devenv shell on `main`. The working tree must be clean, and `main` must contain everything on `origin/main`.

```
release
```

The `release` command:

1. Picks the next version from the commit subjects since the last `v*` tag. A `feat` commit raises the minor version. Any other type raises the patch version. A `!` or a `BREAKING CHANGE` footer raises the major version.
2. Updates `CHANGELOG.md` and the version in `pyproject.toml`.
3. Asks you to confirm.
4. Pushes `main` and the new tag, then watches the Release workflow.

To choose the version yourself, pass a bump or a version:

```
release minor
release v2.1.0
```

The new tag starts the Release workflow in `.github/workflows/release.yml`. The Release workflow builds the image, publishes `ghcr.io/lichess4545/heltour:<version>` and creates a GitHub release. For a stable release, the Release workflow also moves the `latest` image tag. A prerelease leaves the `latest` image tag alone. The Release workflow does not deploy the version.

## Container image

Build the image and load it into docker:

```
nix build .#container
docker load --input result
```

The project builds one container image. Each heltour process runs that image with a different command.

| Command | Process |
| --- | --- |
| `heltour-web` (default) | gunicorn for the site on port 8000, with metrics on port 9090 |
| `heltour-apiworker` | gunicorn for the api worker on port 8880, with metrics on port 9090 |
| `heltour-celery` | the celery worker, which also runs celery beat, with metrics on port 9090 |
| `heltour-migrate` | runs migrations, clears the cacheops cache and exits |
| `heltour-caddy` | caddy on port 8080, serving `/static` and `/media` and proxying everything else to `web:8000` |
| `heltour-manage` | `manage.py` with any arguments |

The image runs as `nobody` and contains the collected static files. Uploaded media lives in `/var/lib/heltour/media`, which the web and caddy containers share.

Environment variables configure the image, and `.env.example` lists them. heltour reads any variable `NAME` from the file named by `NAME_FILE`. Setting both `NAME` and `NAME_FILE` is an error.

## Logging

Every heltour process logs to stdout, one event per line. `LOG_LEVEL` sets the lowest level and defaults to `INFO`.

The lines are plain text by default. Set `HELTOUR_LOG_FORMAT=json` on a process to get JSON lines instead. heltour refuses to start with any other value.

heltour never logs email addresses, tokens, passwords, webhook URLs, request bodies or the text of chat messages, and the same rule covers what heltour posts to the chat error channel. A log call must not pass that data. As a safety net, heltour also masks anything that looks like an email address or a token before writing an event.

## Metrics

The `heltour-web`, `heltour-apiworker` and `heltour-celery` commands serve Prometheus metrics at `/metrics` on the port named by `HELTOUR_METRICS_LISTEN_PORT`, which defaults to 9090. The `heltour-migrate`, `heltour-manage` and `heltour-caddy` commands serve no metrics. Each process runs in its own container, so each container serves its own metrics on the same port number.

The variable has a long name because Kubernetes sets a `<SERVICE>_PORT` variable in every pod for each Service in the namespace, so a shorter name such as `METRICS_PORT` would be overwritten by a Service named `metrics`.

| Command | What serves the metrics | What the metrics report |
| --- | --- | --- |
| `heltour-web` | The gunicorn master process, which combines the values from all of its workers | Requests, database and cache use, gunicorn workers, logins, the lichess OAuth token and account endpoints, the lichess client, chat, email, and the league events that the site handled |
| `heltour-apiworker` | The gunicorn master process, which combines the values from all of its workers | The lichess API worker, gunicorn workers, and the requests that the worker handled |
| `heltour-celery` | The celery worker process | Celery tasks and the queue depth, the league state, database and cache use, the lichess OAuth account email endpoint, the lichess client, chat, email, and the league events that the worker handled |

The site and the celery worker both run the tournament code, so both the `heltour-web` and `heltour-celery` commands report the lichess client, chat, email and league events. Only the site reports logins.

The `heltour-web` command sets `PROMETHEUS_MULTIPROC_DIR` to `/dev/shm/heltour-metrics-web`, and the `heltour-apiworker` command sets it to `/dev/shm/heltour-metrics-apiworker`. Each command empties its directory every time it starts. The gunicorn workers write their values to that directory, and the gunicorn master reads the values back when Prometheus scrapes. The `heltour-celery` command does not set `PROMETHEUS_MULTIPROC_DIR`, because the celery worker runs as a single process and serves the values of that process. Production's manifests must not set `PROMETHEUS_MULTIPROC_DIR` on the celery container either. When someone starts gunicorn by hand without `PROMETHEUS_MULTIPROC_DIR`, the gunicorn master logs that it serves no metrics.

The league state and the celery queue depth come only from `heltour-celery`, so Prometheus must scrape the celery container to see them. The counters for league events come from whichever process handled the event, and so do the counters for the lichess client, chat and email. A dashboard therefore sums those counters across the scrape targets.

The metrics port must not be published through the ingress, and the `heltour-caddy` command does not proxy it. Prometheus scrapes the port from inside the cluster. When a process cannot start its metrics server, for example because another process already uses the port, that process logs one error and keeps running without metrics.

When `DEBUG` is on, the site and the API worker also serve `/metrics` on their normal ports. Production leaves `DEBUG` off.

No metric label carries a player name, a username, a game id, a token or an email address.

## Production

Flux deploys heltour to production on Kubernetes. Production's Kubernetes manifests live in a separate repository. This repository only publishes the image.

When the celery worker starts, heltour posts its version and a link to the release notes in the chat channel named by `STATUS_CHANNEL`, such as `#dev-website-and-bot`. Each post goes to a topic named after the version and the date, such as `heltour v2.8.1 2026-12-21`. Production's manifests set `STATUS_CHANNEL`. When `STATUS_CHANNEL` is empty, heltour only logs the start.
