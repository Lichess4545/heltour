# heltour

League management software for the Lichess4545 leagues. This codebase runs both the [Lichess4545 website](https://www.lichess4545.com) and its API. See the [API documentation](https://www.lichess4545.com/api/v2/docs/) for the available endpoints.

## Run heltour locally

Install [devenv](https://devenv.sh) 2.4.0 or newer. devenv provides Python 3.11, the poetry environment, postgres, redis, [mailpit](https://mailpit.axllent.org) and the Java runtime for the [JaVaFo](http://www.rrweb.org/javafo/) pairing engine in `thirdparty/`.

```
cp .env.example .env
devenv up
```

`devenv up` starts postgres, redis, mailpit, django, the api worker and a celery worker. In a second terminal, create the database and an admin account:

```
devenv shell -- python manage.py migrate
devenv shell -- python manage.py createsuperuser
```

The site runs at <http://localhost:8000> and mailpit at <http://localhost:8025>. `.env.example` lists every setting. `LOG_LEVEL` sets the log level and defaults to `INFO`.

### Ports

Each service starts on its usual port, or on the next free port when the usual one is taken.

| Service | Usual port |
| --- | --- |
| postgres | 5432 |
| redis | 6379 |
| mailpit | 1025 for SMTP, 8025 for the web page |
| django | 8000 |
| api worker | 8880 |

`devenv processes list` shows the ports in use. devenv sets `DATABASE_URL`, `REDIS_URL`, `BROKER_URL`, `EMAIL_HOST`, `EMAIL_PORT`, `API_WORKER_HOST` and `CSRF_TRUSTED_ORIGINS` to match those ports. These values override `.env`. A `devenv shell` started while `devenv up` is running uses the same ports as the running services. A shell started before `devenv up` keeps the usual ports until you re-enter the shell or direnv reloads.

### Without devenv

Run `poetry install`, start postgres and redis, and set `DATABASE_URL`, `REDIS_URL` and `BROKER_URL` in `.env` to match. Then run:

```
poetry run python manage.py migrate
poetry run python manage.py runserver
```

## Tests

With `devenv up` running:

```
devenv shell -- python manage.py test --settings=heltour.test_settings
```

ruff formats and lints `heltour/api_v2/`, and strict mypy type checks it:

```
devenv shell -- ruff format --check
devenv shell -- ruff check
devenv shell -- mypy
```

ty is installed for `heltour/api_v2/` as well, and it runs only by hand:

```
devenv shell -- ty check
```

## API documentation

drf-spectacular generates an OpenAPI schema for the v2 REST API from the `@extend_schema` decorators in `heltour/api_v2/views.py`. A running server serves the schema at `/api/v2/schema/` and a [Scalar](https://scalar.com) page for it at `/api/v2/docs/`. Neither URL needs an API key. Every v2 GET endpoint that returns publicly available data works without an API key. An API key and its permissions guard only the endpoints that write data and the endpoints that read data that is not public. The page loads Scalar from the jsDelivr CDN. The v2 tests check every response and every example against the schema.

This command writes the schema to `schema.yml`, and it fails when drf-spectacular reports a warning or an invalid schema:

```
devenv shell -- python manage.py spectacular --validate --fail-on-warn --file schema.yml
```

## Contributing

- Read [AI_POLICY.md](AI_POLICY.md) before you open a pull request.
- Write the pull request title as a [conventional commit](https://www.conventionalcommits.org), such as `feat: ...` or `fix: ...`. The squash merge uses the title as the commit subject on `main`, and the `release` command picks the next version from those subjects.
- Use an editor with [EditorConfig](https://editorconfig.org) support.
- Commit a new `python-deps.hash` with every change to `poetry.lock`. CI commits the hash for branches in this repository. On a fork, run `ci/python-deps-hash.sh` with nix installed and commit `python-deps.hash`.

[docs/deployment.md](docs/deployment.md) covers releases, the container image and production.
