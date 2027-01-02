# Commits and pull requests

- Write pull request titles as [conventional commits](https://www.conventionalcommits.org), such as `feat: ...` or `fix: ...`.
- Commit a new `python-deps.hash` with every change to `poetry.lock`. The [README](../../README.md#contributing) explains how to generate it.
- Do not edit `CHANGELOG.md` or the version in `pyproject.toml` by hand. The `release` command updates them.
