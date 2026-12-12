"""Retry a failed direct Gemini hostname lookup, keeping the TLS hostname intact."""
from ipaddress import IPv4Address
import socket

import requests
from urllib3.connection import HTTPSConnection
from urllib3.connectionpool import HTTPSConnectionPool
from urllib3.exceptions import NewConnectionError
from urllib3.util.connection import create_connection

HOST = "generativelanguage.googleapis.com"


def _addresses():
    # A separate unauthenticated query. Never send the Gemini payload or headers.
    with requests.Session() as lookup:
        lookup.trust_env = False
        response = lookup.get("https://dns.google/resolve", params={"name": HOST, "type": "A"},
                              timeout=4, allow_redirects=False)
        response.raise_for_status()
        body = response.json()
    if body.get("Status") != 0:
        return
    for answer in body.get("Answer", [])[:4]:
        if answer.get("type") == 1 and answer.get("name", "").rstrip(".") == HOST:
            ip = IPv4Address(answer["data"])
            if ip.is_global and not ip.is_multicast:
                yield str(ip)


class _GeminiConnection(HTTPSConnection):
    def _new_conn(self):
        try:
            return super()._new_conn()
        except NewConnectionError as failure:
            if (self.host != HOST or self.port != 443 or self.proxy
                    or not isinstance(failure.__cause__, socket.gaierror)):
                raise
            try:
                for address in _addresses():
                    try:
                        return create_connection((address, self.port), timeout=self.timeout,
                                                 source_address=self.source_address, socket_options=self.socket_options)
                    except OSError:
                        continue
            except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError):
                pass
            raise


class _GeminiPool(HTTPSConnectionPool):
    ConnectionCls = _GeminiConnection


class GeminiAdapter(requests.adapters.HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        # Copy the scheme table. Other sessions and proxy managers stay untouched.
        self.poolmanager.pool_classes_by_scheme = {
            **self.poolmanager.pool_classes_by_scheme, "https": _GeminiPool,
        }
