# API documentation

drf-spectacular generates an OpenAPI schema for the v2 REST API from the `@extend_schema` decorators in `heltour/api_v2/views.py`. A running server serves the schema at `/api/v2/schema/` and a [Scalar](https://scalar.com) page for it at `/api/v2/docs/`. Neither URL needs an API key. Every v2 GET endpoint that returns publicly available data works without an API key. An API key and its permissions guard only the endpoints that write data and the endpoints that read data that is not public. The page loads Scalar from the jsDelivr CDN. The v2 tests check every response and every example against the schema.

This command writes the schema to `schema.yml`, and it fails when drf-spectacular reports a warning or an invalid schema:

```
devenv shell -- python manage.py spectacular --validate --fail-on-warn --file schema.yml
```

## Google AIP

We try to make the v2 API follow Google's [API Improvement Proposals](https://google.aip.dev) (AIPs). Compliance is a goal, and the API is not fully compliant. Check the relevant AIPs when you add or change an endpoint.

The v2 API follows these patterns today:

- **Resource paths** ([AIP-122](https://google.aip.dev/122)): paths alternate collections and identifiers, such as `leagues/{league}/seasons/{season}/games/{game}`. Seasons and games return that path, without slashes at either end, in their `name` field.
- **Get and List** ([AIP-131](https://google.aip.dev/131), [AIP-132](https://google.aip.dev/132)): a GET request on a resource returns the resource itself. A GET request on a collection returns an object with a field named after the collection, such as `seasons`.
- **Pagination** ([AIP-158](https://google.aip.dev/158)): the games list takes `pageSize` and `pageToken` and returns `nextPageToken`, which the last page leaves out. A `pageSize` above the maximum is lowered to the maximum. Page tokens are opaque and work only on the list that gave them.
- **Reading across collections** ([AIP-159](https://google.aip.dev/159)): `-` stands for any league in the seasons list, and for any league or any season in the games list. Each result's `name` holds the real league and season.

The v2 API differs from the AIPs in these ways:

- The `name` of a league, a team or a player is a display name or a username, not a resource name. Rounds have no `name`.
- Only the games list has pages. AIP-158 asks for pagination on every list.
- Timestamps are integers in milliseconds since the Unix epoch, in fields such as `startsAt`. [AIP-142](https://google.aip.dev/142) recommends the `Timestamp` type and names that end in `_time`.
- Errors use Django REST framework's format, such as `{"detail": "Not found."}`, not the `google.rpc.Status` format of [AIP-193](https://google.aip.dev/193).
- Linking a chat account uses PUT, where [AIP-134](https://google.aip.dev/134) recommends PATCH. Unlinking one uses a DELETE request with a body, which [AIP-135](https://google.aip.dev/135) does not allow.
