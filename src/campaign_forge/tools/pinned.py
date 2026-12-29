"""Connections that go to the address that was checked, whatever the DNS says next."""

from __future__ import annotations

from collections.abc import Collection

import httpx

from ..security.url_safety import Resolver, safe_addresses


class PinnedTransport(httpx.HTTPTransport):
    """Resolves the host of every request once, checks its addresses, and connects to one.

    A server that answers the check with a public address and the connection with a private
    one (DNS rebinding) gains nothing. The certificate is still checked for the name.

    ``UnsafeURLError`` leaves a request to an address that is not allowed. The settings for a
    proxy in the environment are not used: a proxy would resolve the name again.
    """

    def __init__(
        self, *, resolver: Resolver | None = None, private_hosts: Collection[str] = ()
    ) -> None:
        # Connections are kept by address. The next request to the same address may be for
        # another name, which the certificate of this connection was not checked for.
        super().__init__(limits=httpx.Limits(max_keepalive_connections=0))
        self._resolver = resolver
        self._private_hosts = private_hosts

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        failed: httpx.TransportError | None = None
        for address in safe_addresses(
            str(request.url), resolver=self._resolver, private_hosts=self._private_hosts
        ):
            pinned = httpx.Request(
                request.method,
                request.url.copy_with(host=address),
                headers=request.headers,  # with the name of the host
                stream=request.stream,
                extensions={**request.extensions, "sni_hostname": request.url.host},
            )
            try:
                return super().handle_request(pinned)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                failed = exc  # nothing was sent, so the next address may be tried
        assert failed is not None  # there is at least one address
        raise failed
