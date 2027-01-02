# The v2 API

- Read [docs/api.md](../api.md) before you add or change an endpoint. It lists the Google AIP patterns that the API follows.
- Describe every endpoint with `@extend_schema`, and give examples. The tests check every response and every example against the schema.
- Keep public reads open without an API key. Guard writes, and reads of data that is not public, with an API key and a permission.
