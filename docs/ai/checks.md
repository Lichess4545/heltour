# Checks

Run the tests with `devenv up` running:

```
devenv shell -- python manage.py test --settings=heltour.test_settings
```

After a change in `heltour/api_v2/`, also run:

```
devenv shell -- ruff format --check
devenv shell -- ruff check
devenv shell -- mypy
```

ruff and mypy cover only `heltour/api_v2/`. Do not reformat code outside it.
