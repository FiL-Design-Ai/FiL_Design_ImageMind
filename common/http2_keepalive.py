"""Keep one synchronous Gemini HTTP/2 request active while waiting for data."""

import time
from collections.abc import Iterable, Iterator

from httpcore import NetworkStream, ReadTimeout, SyncBackend
from hyperframe.frame import PingFrame


class _HTTP2PingStream(NetworkStream):
    def __init__(self, stream: NetworkStream, deadline: float, *, http2: bool = False):
        self._stream = stream
        self._deadline = deadline
        self._http2 = http2
        self._sequence = 0

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        if not self._http2:
            return self._stream.read(max_bytes, timeout)

        deadline = self._deadline
        if timeout is not None:
            deadline = min(deadline, time.monotonic() + timeout)
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                return self._stream.read(max_bytes, min(1.0, remaining))
            except ReadTimeout:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise
                self._sequence += 1
                ping = PingFrame(0, opaque_data=self._sequence.to_bytes(8, "big"))
                self._stream.write(ping.serialize(), timeout=remaining)
        raise ReadTimeout("Gemini HTTP/2 response deadline exceeded")

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self._stream.write(buffer, timeout)

    def close(self) -> None:
        self._stream.close()

    def start_tls(self, ssl_context, server_hostname=None, timeout=None) -> NetworkStream:
        stream = self._stream.start_tls(ssl_context, server_hostname, timeout)
        tls = stream.get_extra_info("ssl_object")
        is_http2 = tls is not None and tls.selected_alpn_protocol() == "h2"
        return _HTTP2PingStream(stream, self._deadline, http2=is_http2)

    def get_extra_info(self, info: str):
        return self._stream.get_extra_info(info)


class GeminiHTTP2Backend(SyncBackend):
    def __init__(self, timeout: float):
        self._deadline = time.monotonic() + timeout

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None) -> NetworkStream:
        stream = super().connect_tcp(host, port, timeout, local_address, socket_options)
        return _HTTP2PingStream(stream, self._deadline)


def iter_sse_lines(chunks: Iterable[bytes]) -> Iterator[bytes]:
    pending = b""
    for chunk in chunks:
        lines = (pending + chunk).split(b"\n")
        pending = lines.pop()
        yield from lines
    if pending:
        yield pending
