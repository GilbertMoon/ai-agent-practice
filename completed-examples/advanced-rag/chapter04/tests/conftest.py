"""모든 테스트는 네트워크·API Key·DB 없이 실행된다.

- Trace 전송을 끈다(LANGSMITH_TRACING=false, LANGCHAIN_TRACING_V2=false).
- 제공자 키 환경변수를 지운다.
- 루프백(127.0.0.1, ::1, localhost)이 아닌 곳으로의 연결(connect)과 이름 조회(getaddrinfo)를 막고 시도를 기록한다.
  테스트마다 시도 0건을 확인하고, 마지막에 전체 시도 건수를 출력한다.
"""
import os
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
for key in ("OPENAI_API_KEY", "LANGSMITH_API_KEY", "LANGCHAIN_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY",
            "CH04_DEEP_LIVE", "CH04_DEEP_LIVE_MODEL"):
    os.environ.pop(key, None)

LOOPBACK = {"127.0.0.1", "::1", "localhost"}
ATTEMPTS: list = []          # 세션 전체의 외부 연결 시도 기록


class ExternalCallBlocked(ConnectionError):
    pass


def _host(address):
    return address[0] if isinstance(address, tuple) else address


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    """테스트 중 외부 연결·이름 조회 시도를 막고 기록한다. 테스트가 끝나면 이번 테스트의 시도가 0건인지 확인한다."""
    start = len(ATTEMPTS)
    real_connect = socket.socket.connect
    real_getaddrinfo = socket.getaddrinfo

    def guarded_connect(self, address, *args, **kwargs):
        if _host(address) in LOOPBACK and self is not None:
            return real_connect(self, address, *args, **kwargs)   # asyncio(Windows) 내부 socketpair 등 루프백만 허용
        ATTEMPTS.append(("connect", repr(address)))
        raise ExternalCallBlocked(f"external connection blocked: {address!r}")

    def guarded_getaddrinfo(host, *args, **kwargs):
        if host in LOOPBACK or host is None:
            return real_getaddrinfo(host, *args, **kwargs)
        ATTEMPTS.append(("getaddrinfo", str(host)))
        raise ExternalCallBlocked(f"name lookup blocked: {host!r}")

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "create_connection", lambda address, *a, **k: guarded_connect(None, address))
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
    yield ATTEMPTS
    new = ATTEMPTS[start:]   # 가드 자체를 시험하는 테스트는 일부러 만든 시도를 확인한 뒤 목록에서 직접 지운다
    assert new == [], f"external network call attempted during test: {new}"


def pytest_terminal_summary(terminalreporter):
    terminalreporter.write_line(f"외부 연결 시도(차단·기록): {len(ATTEMPTS)}건")
