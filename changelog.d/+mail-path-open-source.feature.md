Add HTTPS submission to the synchronous and asyncio clients, including the
`HTTPClient` convenience class, `HTTPError`/`SubmissionError`, bounded response
handling, and `Retry-After` parsing. Add signed notification webhook delivery
support with `Verifier.verify_event`, `X-Corbie-Event`, and `decode_event`, and
align documentation and examples with the open-source Corbie mail runtime.
