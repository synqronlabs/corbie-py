# Changelog

All notable changes to the Corbie Python SDK are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Entries are assembled from the fragments in `changelog.d/` by
[towncrier](https://towncrier.readthedocs.io).

<!-- towncrier release notes start -->

## 2.0.0 - 2026-12-09

### Breaking Changes

- Renamed the distribution and import package from `mxraven` to `corbie`.
  Install `corbie` and import `corbie`; the old `mxraven` package is deprecated.
- Renamed the base runtime error from `MxRavenError` to `CorbieError`.
- Signed endpoint requests now use the `X-Corbie-*` headers.
- Routing-script documentation uses the `corbie.http`, `corbie.log`, and
  `corbie.*` namespace.
- Default and example endpoints are `smtp.corbie.mx`, `https://api.corbie.sh`,
  and `wss://nats.corbie.sh`.
- The generated MIME boundary and NATS client name now use Corbie branding.

The pre-2.0 history of the mxraven Python SDK is preserved at
<https://github.com/synqronlabs/mxraven-py/blob/main/CHANGELOG.md>.
