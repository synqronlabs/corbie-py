"""Submission clients for the Corbie submission service.

:class:`Client` speaks SMTP over a bounded, thread-safe pool of authenticated
connections and is safe for concurrent use. The submission service requires
STARTTLS and SMTP AUTH, so both are always used. Passing ``base_url`` to the
client selects the HTTPS submission transport instead, which posts raw RFC 5322
messages to ``POST /v1/messages``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from corbie._internal.http import DEFAULT_SYNC_TRANSPORT, UrllibTransport
from corbie._internal.http_submission import (
    DEFAULT_HTTP_SUBMISSION_TIMEOUT,
    SyncHttpSubmission,
    resolve_http_endpoint,
    validate_http_credentials,
    validate_http_timeout,
)
from corbie._internal.smtp.driver import ConnectionConfig
from corbie._internal.smtp.pool import Pool
from corbie._internal.submission import (
    transaction_from_built,
    transaction_from_envelope,
    validate_options,
)
from corbie.message import Envelope, Message

if TYPE_CHECKING:
    import ssl
    from collections.abc import Iterable, Sequence

    from corbie._internal.http import SyncTransport
    from corbie.result import Result

__all__ = ["DEFAULT_ADDRESS_PORT", "Client", "HTTPClient"]

DEFAULT_ADDRESS_PORT = 587
_DEFAULT_POOL_SIZE = 5
_DEFAULT_CONNECT_TIMEOUT = 30.0
_DEFAULT_READ_TIMEOUT = 300.0
_DEFAULT_WRITE_TIMEOUT = 300.0


class Client:
    """Submits mail to the Corbie submission service.

    By default the client speaks SMTP and maintains a bounded pool of
    authenticated connections. Use it as a context manager or call
    :meth:`close` to release them.

    Pass `base_url` to submit raw RFC 5322 messages over the Corbie HTTPS
    submission endpoint (``POST /v1/messages``) instead. HTTPS submission is the
    compatibility path for environments that cannot speak SMTP; it supports a
    subset of SMTP and returns no per-recipient detail.

    Example:
        ```python
        client = Client(
            host="smtp.corbie.mx",
            username="crb_tx_ab12cd34ef56",
            secret=secret,
        )
        with client:
            result = client.send(message)
        ```

        ```python
        with Client(
            base_url="https://smtp.corbie.mx",
            username="crb_tx_ab12cd34ef56",
            secret=secret,
        ) as client:
            result = client.send(message)
        ```

    Args:
        host: The SMTP submission server host; a port must not be included.
            Omit when `base_url` selects HTTPS submission.
        port: The SMTP submission server port. Defaults to ``587``.
        username: The submission credential username.
        secret: The submission credential secret.
        base_url: The HTTPS submission base URL. Mutually exclusive with
            `host`; when set, submission uses ``POST /v1/messages``.
        tls: A custom TLS ``ssl.SSLContext`` for STARTTLS or HTTPS submission.
            The default verifies the server certificate against the system
            roots.
        pool_size: The maximum number of pooled SMTP connections. Defaults to
            ``5``.
        connect_timeout: The TCP connect timeout in seconds.
        read_timeout: The per-reply SMTP read timeout in seconds.
        write_timeout: The per-write SMTP timeout in seconds.
        local_name: The name sent in SMTP ``EHLO``. Defaults to ``localhost``.
        starttls: Whether to issue SMTP ``STARTTLS`` when advertised.
        require_tls: Whether to fail when SMTP ``STARTTLS`` is not advertised.
        implicit_tls: Whether the SMTP connection uses TLS from the first byte
            (SMTPS, typically port 465). When true, ``STARTTLS`` is not issued.
        local_address: An optional local bind address, ``host`` or
            ``host:port``.
        auth_mechanisms: Preferred SASL mechanisms in order. When empty, the
            client prefers ``PLAIN`` then ``LOGIN``.
        timeout: The HTTPS submission request timeout in seconds. Defaults to
            11 minutes. Ignored for SMTP submission.
        transport: An optional HTTP transport for HTTPS submission. Ignored for
            SMTP submission.

    Raises:
        ValueError: A required argument is missing or invalid.
    """

    def __init__(
        self,
        host: str | None = None,
        *,
        port: int = DEFAULT_ADDRESS_PORT,
        username: str,
        secret: str,
        base_url: str | None = None,
        tls: ssl.SSLContext | None = None,
        pool_size: int = _DEFAULT_POOL_SIZE,
        connect_timeout: float = _DEFAULT_CONNECT_TIMEOUT,
        read_timeout: float = _DEFAULT_READ_TIMEOUT,
        write_timeout: float = _DEFAULT_WRITE_TIMEOUT,
        local_name: str | None = None,
        starttls: bool = True,
        require_tls: bool = True,
        implicit_tls: bool = False,
        local_address: str | None = None,
        auth_mechanisms: Sequence[str] = (),
        timeout: float = DEFAULT_HTTP_SUBMISSION_TIMEOUT,
        transport: SyncTransport | None = None,
    ) -> None:
        """Initialize the client and its connection pool or HTTP transport."""
        self._pool: Pool | None = None
        self._http: SyncHttpSubmission | None = None
        if base_url is not None:
            if host is not None and host.strip():
                message = "mail: use either host or base_url, not both"
                raise ValueError(message)
            endpoint = resolve_http_endpoint(base_url)
            validate_http_credentials(username, secret)
            validate_http_timeout(timeout)
            chosen = transport
            if chosen is None:
                chosen = UrllibTransport(tls=tls) if tls is not None else DEFAULT_SYNC_TRANSPORT
            self._http = SyncHttpSubmission(
                endpoint=endpoint,
                username=username,
                secret=secret,
                timeout=timeout,
                transport=chosen,
            )
            return
        resolved_host = host or ""
        validate_options(
            host=resolved_host,
            port=port,
            username=username,
            secret=secret,
            pool_size=pool_size,
            connect_timeout=connect_timeout,
            read_timeout=read_timeout,
            write_timeout=write_timeout,
        )
        config = ConnectionConfig(
            host=resolved_host,
            port=port,
            local_name=local_name if local_name else "localhost",
            username=username,
            password=secret,
            tls_context=tls,
            starttls=starttls,
            require_tls=require_tls,
            implicit_tls=implicit_tls,
            local_address=local_address,
            auth_mechanisms=tuple(auth_mechanisms),
            connect_timeout=connect_timeout,
            read_timeout=read_timeout,
            write_timeout=write_timeout,
        )
        self._pool = Pool(config, pool_size)

    def send(self, message: Message) -> Result:
        """Submit a composed message and return the server's result.

        Args:
            message: The message to submit. It may be sent more than once.

        Returns:
            The server's result for the submission, including the Corbie
            `message_ref` and per-recipient acceptance. HTTPS submission does
            not report per-recipient detail.

        Raises:
            TypeError: `message` is not a :class:`Message`.
            ValueError: The message cannot be built, or it uses an SMTP-only
                envelope extension on the HTTPS transport.
            HTTPError: The HTTPS submission endpoint refused the message.
            SMTPError: The SMTP server rejected a command.
            SMTPTransactionError: Every recipient was rejected; the
                per-recipient detail is on the exception's `result`.
        """
        candidate: object = message
        if not isinstance(candidate, Message):
            error = "mail: message is required"
            raise TypeError(error)
        built = message.build()
        if self._http is not None:
            return self._http.send_message(built)
        if self._pool is None:  # pragma: no cover - guarded by construction
            error = "mail: client is not initialized"
            raise ValueError(error)
        return self._pool.send(transaction_from_built(built), built.data)

    def send_raw(
        self,
        envelope: Envelope,
        data: bytes | bytearray | memoryview | Iterable[bytes],
        *,
        prefer_bdat: bool = False,
    ) -> Result:
        """Stream an already serialized RFC 5322 message with an explicit envelope.

        The message is not parsed, so the caller is responsible for RFC 5322
        correctness. Prefer this for large or pre-rendered messages. On the
        HTTPS transport, an iterable of chunks is collected before upload.

        Args:
            envelope: The submission envelope, independent of the message
                headers.
            data: The complete message bytes, or an iterable of chunks that is
                streamed through ``DATA`` over SMTP.
            prefer_bdat: Whether to use ``BDAT`` when ``CHUNKING`` is
                advertised on SMTP. Streaming sources always use ``DATA``.

        Returns:
            The server's result for the submission.

        Raises:
            TypeError: `envelope` is not an :class:`Envelope`.
            ValueError: The envelope has no recipients or an address is
                invalid, or it uses an SMTP-only envelope extension on the
                HTTPS transport.
            HTTPError: The HTTPS submission endpoint refused the message.
            SMTPError: The SMTP server rejected a command.
            SMTPTransactionError: Every recipient was rejected.
        """
        candidate: object = envelope
        if not isinstance(candidate, Envelope):
            error = "mail: envelope is required"
            raise TypeError(error)
        if self._http is not None:
            if isinstance(data, bytes | bytearray | memoryview):
                body = bytes(data)
            else:
                body = _collect_chunks(data)
            return self._http.send_raw(envelope, body)
        if self._pool is None:  # pragma: no cover - guarded by construction
            error = "mail: client is not initialized"
            raise ValueError(error)
        if isinstance(data, bytes | bytearray | memoryview):
            raw = bytes(data)
            return self._pool.send(
                transaction_from_envelope(envelope, raw), raw, prefer_bdat=prefer_bdat
            )
        return self._pool.send(transaction_from_envelope(envelope, None), data)

    def close(self) -> None:
        """Release pooled connections. Safe to call more than once.

        The HTTPS transport holds no persistent resources, so `close` is a
        no-op for it.
        """
        if self._pool is not None:
            self._pool.close()

    def __enter__(self) -> Self:
        """Return the client."""
        return self

    def __exit__(self, *exc_info: object) -> None:
        """Release pooled connections."""
        self.close()


class HTTPClient(Client):
    """Submits mail over the Corbie HTTPS submission endpoint.

    This is a convenience constructor for :class:`Client` with `base_url` set.
    It exposes the same :meth:`send`, :meth:`send_raw`, and context-manager
    methods, using ``POST /v1/messages`` with HTTP Basic authentication.

    Args:
        base_url: The HTTPS submission base URL, for example
            ``https://smtp.corbie.mx``.
        username: The submission credential username.
        secret: The submission credential secret.
        tls: An optional TLS context for HTTPS requests.
        timeout: The request timeout in seconds. Defaults to 11 minutes.
        transport: An optional HTTP transport to use instead of the default.

    Raises:
        ValueError: The base URL or credentials are missing or invalid.
    """

    def __init__(
        self,
        base_url: str,
        *,
        username: str,
        secret: str,
        tls: ssl.SSLContext | None = None,
        timeout: float = DEFAULT_HTTP_SUBMISSION_TIMEOUT,
        transport: SyncTransport | None = None,
    ) -> None:
        """Initialize the HTTPS submission client."""
        super().__init__(
            base_url=base_url,
            username=username,
            secret=secret,
            tls=tls,
            timeout=timeout,
            transport=transport,
        )


def _collect_chunks(chunks: Iterable[bytes]) -> bytes:
    out = bytearray()
    for chunk in chunks:
        out += chunk
    return bytes(out)
