# Changelog

All notable changes to the Corbie Python SDK are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Entries are assembled from the fragments in `changelog.d/` by
[towncrier](https://towncrier.readthedocs.io).

<!-- towncrier release notes start -->

## 2.1.0 - 2026-12-16

### Features

- Add HTTPS submission to the synchronous and asyncio clients, including the
  `HTTPClient` convenience class, `HTTPError`/`SubmissionError`, bounded response
  handling, and `Retry-After` parsing. Add signed notification webhook delivery
  support with `Verifier.verify_event`, `X-Corbie-Event`, and `decode_event`, and
  align documentation and examples with the open-source Corbie mail runtime.


## 2.0.0 - 2026-12-09

### Breaking Changes

- Renamed the distribution, import package, and base runtime error to `corbie`
  and `CorbieError`.
- Signed endpoint requests use the `X-Corbie-*` headers.
- Routing-script documentation uses the `corbie.http`, `corbie.log`, and
  `corbie.*` namespace.
- Default and example endpoints are `smtp.corbie.mx`, `https://api.corbie.sh`,
  and `wss://nats.corbie.sh`.
- The generated MIME boundary and NATS client name use Corbie branding.
