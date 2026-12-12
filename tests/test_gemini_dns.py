import socket
from unittest.mock import Mock

import pytest
import requests
from urllib3.exceptions import NewConnectionError

from FiL_Design_ImageMind.common import gemini_dns as dns


def test_gemini_dns_connection_keeps_tls_identity_and_does_not_change_other_pools(monkeypatch):
    def failed(conn):
        raise NewConnectionError(conn, "lookup failed") from socket.gaierror()

    monkeypatch.setattr(dns.HTTPSConnection, "_new_conn", failed)
    monkeypatch.setattr(dns, "_addresses", lambda: ["8.8.8.8"])
    open_socket = Mock()
    monkeypatch.setattr(dns, "create_connection", open_socket)
    conn = dns._GeminiConnection(dns.HOST)
    assert conn._new_conn() is open_socket.return_value
    assert conn.host == dns.HOST
    assert open_socket.call_args.args[0] == ("8.8.8.8", 443)
    with pytest.raises(NewConnectionError):
        dns._GeminiConnection("example.org")._new_conn()
    assert open_socket.call_count == 1
    assert dns.GeminiAdapter().poolmanager.pool_classes_by_scheme["https"] is dns._GeminiPool
    assert requests.adapters.HTTPAdapter().poolmanager.pool_classes_by_scheme["https"] is not dns._GeminiPool


def test_gemini_dns_checks_record_type_host_and_public_address(monkeypatch):
    def query(session, url, **kwargs):
        assert url == "https://dns.google/resolve" and not kwargs["allow_redirects"]
        assert kwargs["params"] == {"name": dns.HOST, "type": "A"}
        assert not session.auth and "x-goog-api-key" not in session.headers
        response = Mock()
        response.json.return_value = {"Status": 0, "Answer": [
            {"name": dns.HOST, "type": 1, "data": "127.0.0.1"},
            {"name": dns.HOST, "type": 5, "data": "example.org"},
            {"name": "example.org", "type": 1, "data": "1.1.1.1"},
            {"name": dns.HOST + ".", "type": 1, "data": "8.8.8.8"},
        ]}
        return response
    monkeypatch.setattr(requests.Session, "get", query)
    assert list(dns._addresses()) == ["8.8.8.8"]
