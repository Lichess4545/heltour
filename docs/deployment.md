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
| `heltour-web` (default) | gunicorn for the site on port 8000 |
| `heltour-apiworker` | gunicorn for the api worker on port 8880 |
| `heltour-celery` | the celery worker, which also runs celery beat |
| `heltour-migrate` | runs migrations, clears the cacheops cache and exits |
| `heltour-caddy` | caddy on port 8080, serving `/static` and `/media` and proxying everything else to `web:8000` |
| `heltour-manage` | `manage.py` with any arguments |

The image runs as `nobody` and contains the collected static files. Uploaded media lives in `/var/lib/heltour/media`, which the web and caddy containers share.

Environment variables configure the image, and `.env.example` lists them. heltour reads any variable `NAME` from the file named by `NAME_FILE`. Setting both `NAME` and `NAME_FILE` is an error.

## Logging

Every heltour process logs to stdout, one event per line. `LOG_LEVEL` sets the lowest level and defaults to `INFO`.

The lines are plain text by default. Set `HELTOUR_LOG_FORMAT=json` on a process to get JSON lines instead. heltour refuses to start with any other value.

heltour never logs email addresses, tokens, passwords, webhook URLs, request bodies or the text of chat messages, and the same rule covers what heltour posts to the chat error channel. A log call must not pass that data. As a safety net, heltour also masks anything that looks like an email address or a token before writing an event.

## Production

Flux deploys heltour to production on Kubernetes. Production's Kubernetes manifests live in a separate repository. This repository only publishes the image.

When the celery worker starts, heltour posts its version and a link to the release notes in the chat channel named by `STATUS_CHANNEL`, such as `#dev-website-and-bot`. Each post goes to a topic named after the version and the date, such as `heltour v2.8.1 2026-12-21`. Production's manifests set `STATUS_CHANNEL`. When `STATUS_CHANNEL` is empty, heltour only logs the start.
