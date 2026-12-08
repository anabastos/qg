# SoundCloud API integration rules

When a task involves the SoundCloud HTTP API, follow the current SoundCloud developer guidance:

- Treat the OpenAPI JSON at https://developers.soundcloud.com/docs/api/explorer/api.json as the source of truth for paths, parameters, request bodies, and response shapes. Parse it before choosing an endpoint or writing API code. The YAML spec at https://github.com/soundcloud/api/blob/master/openapi/api.yaml is also available for code generation. Use the API Explorer only to try or inspect an endpoint after finding it in the spec.
- Pair the spec with the API Guide at https://developers.soundcloud.com/docs/api/guide for authentication, uploads, playback, pagination, and errors. For agent-oriented summary use https://developers.soundcloud.com/docs/llm-context.
- Use `https://api.soundcloud.com` as the API base URL and `https://secure.soundcloud.com` for OAuth token requests.
- Authentication uses OAuth 2.1. PKCE is required for the authorization code flow. Follow the API Guide for exact flows and parameters. Send API access tokens with `Authorization: OAuth <access_token>` unless the spec says otherwise for a particular endpoint.
- Access tokens expire after roughly one hour. Refresh tokens are single-use; refresh safely, avoid infinite retry loops, and reuse/cache tokens until near expiry. Client Credentials token exchange is rate-limited per app and IP, so cache those tokens rather than requesting one for every startup or request.
- Respect rate limits, including play-stream limits. On HTTP 429, back off exponentially and report errors clearly.
- For list endpoints that support it, use `linked_partitioning=true` and follow `next_href` until it is absent.
- Handle track preview, blocked, and streamable states as documented; not every track is playable by every client.
- Never hardcode client IDs, client secrets, or access/refresh tokens. Load credentials from environment variables or a secrets manager; keep secrets out of prompts, source control, logs, and URLs.
- Follow SoundCloud API Terms of Use and attribution/branding requirements when shipping a product.

For credentials, SoundCloud recommends its API CLI before a browser flow. The CLI requires Node.js 18+ and an Artist Pro subscription; never expose the returned secret. See https://developers.soundcloud.com/docs/api/register-app for registration details.
