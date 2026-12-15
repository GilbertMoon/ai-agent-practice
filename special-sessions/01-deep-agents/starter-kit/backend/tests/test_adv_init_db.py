"""init-db의 DB 자동 생성 판정 — 서버 로캘과 무관해야 한다.

접속 시작 단계의 오류에는 SQLSTATE가 없고 문구는 서버 로캘을 따른다(한국어 Windows 설치 기본값
lc_messages=Korean_Korea.949 → UTF-8 클라이언트에서 깨진 문자). 그래서 'DB 없음'은 문구가 아니라
관리용 DB에서 pg_database를 조회해 판정한다. 아래 가짜 접속 시험 6건은 DB 없이 돌고,
마지막 시험은 실제 서버에서 새 DB를 만들고 다시 실행해도 그대로인지(멱등) 확인한 뒤 지운다.
"""
from __future__ import annotations

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app.cli import prepare_db
from app.cli.prepare_db import DatabaseSetupError, ensure_database

URL = "host=127.0.0.1 port=5432 user=student password=pw dbname=ss01_student"
# 한국어 로캘 서버가 실제로 보낸 'DB 없음' 오류가 UTF-8로 깨진 모양(2026-12 PostgreSQL 18.7 Korean_Korea.949에서 관찰)
GARBLED = ('connection failed: connection to server at "127.0.0.1", port 5432 failed: '
           'ġ����:  "ss01_student" �����ͺ��')


class _Cursor:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _AdminConn:
    def __init__(self, server):
        self.server = server

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, query, params=None):
        text = query.as_string(None) if hasattr(query, "as_string") else str(query)
        if "pg_database" in text:
            return _Cursor((1,) if params[0] in self.server["dbs"] else None)
        if text.startswith("CREATE DATABASE"):
            if not self.server.get("createdb", True):
                raise psycopg.errors.InsufficientPrivilege("permission denied to create database")
            if self.server.get("race"):                  # 조회와 생성 사이에 다른 창이 먼저 만들었다
                raise psycopg.errors.DuplicateDatabase('database "ss01_student" already exists')
            self.server["dbs"].add(text.split('"')[1])
            self.server["created"] += 1
            return _Cursor(None)
        raise AssertionError(text)


def _fake_server(monkeypatch, *, dbs=(), up=True, password_ok=True, createdb=True, can_connect_existing=True,
                 missing_msg=GARBLED, postgres_db_ok=True, race=False):
    server = {"dbs": set(dbs), "created": 0, "createdb": createdb, "race": race, "admin": []}

    def connect(conninfo, autocommit=False, connect_timeout=None):
        info = conninfo_to_dict(conninfo)
        if not up:
            raise psycopg.OperationalError('connection failed: connection to server at "127.0.0.1", port 5432 failed: '
                                           "Connection refused (0x0000274D/10061)")
        if not password_ok:
            raise psycopg.OperationalError(GARBLED.replace("ss01_student", ""))   # 인증 실패 문구도 깨진다
        name = info["dbname"]
        if name == "postgres" and not postgres_db_ok:
            raise psycopg.OperationalError(GARBLED.replace("ss01_student", "postgres"))   # pg_hba가 postgres DB를 막은 경우
        if name in ("postgres", "template1"):
            server["admin"].append(name)
            return _AdminConn(server)
        if name not in server["dbs"] or not can_connect_existing:
            raise psycopg.OperationalError(missing_msg)
        return _AdminConn(server)

    monkeypatch.setattr(prepare_db.psycopg, "connect", connect)
    monkeypatch.setattr(prepare_db, "_server_reachable", lambda url, timeout=3.0: up)
    return server


def test_missing_db_is_created_even_when_server_message_is_garbled(monkeypatch):
    # 한국어 로캘: 오류 문구에 'does not exist'도 '존재하지'도 없다 → 그래도 만든다
    server = _fake_server(monkeypatch)
    assert ensure_database(URL) is True
    assert server["dbs"] == {"ss01_student"} and server["created"] == 1


def test_missing_db_is_created_with_english_message(monkeypatch):
    server = _fake_server(monkeypatch, missing_msg='connection failed: FATAL:  database "ss01_student" does not exist')
    assert ensure_database(URL) is True and server["created"] == 1


def test_second_run_keeps_existing_db(monkeypatch):
    server = _fake_server(monkeypatch, dbs={"ss01_student"})
    assert ensure_database(URL) is False
    assert server["created"] == 0


def test_existing_db_but_access_denied_is_not_recreated(monkeypatch):
    # DB는 있는데 접속 실패(CONNECT 권한·pg_hba 등) → 만들려고 하지 않고 접속 거부로 알린다
    server = _fake_server(monkeypatch, dbs={"ss01_student"}, can_connect_existing=False)
    with pytest.raises(DatabaseSetupError) as e:
        ensure_database(URL)
    assert e.value.kind == "auth_or_access" and server["created"] == 0


def test_wrong_password_is_reported_as_auth_not_missing_db(monkeypatch):
    server = _fake_server(monkeypatch, password_ok=False)
    with pytest.raises(DatabaseSetupError) as e:
        ensure_database(URL)
    assert e.value.kind == "auth_or_access" and server["created"] == 0


def test_server_down_is_reported_as_unreachable(monkeypatch):
    _fake_server(monkeypatch, up=False)
    with pytest.raises(DatabaseSetupError) as e:
        ensure_database(URL)
    assert e.value.kind == "server_unreachable"


def test_falls_back_to_template1_when_postgres_db_is_refused(monkeypatch):
    server = _fake_server(monkeypatch, postgres_db_ok=False)
    assert ensure_database(URL) is True
    assert server["admin"] == ["template1"] and server["created"] == 1


def test_concurrent_creation_counts_as_existing(monkeypatch):
    server = _fake_server(monkeypatch, race=True)
    assert ensure_database(URL) is False
    assert server["created"] == 0


def test_no_createdb_privilege_gives_recovery_hint(monkeypatch, capsys):
    _fake_server(monkeypatch, createdb=False)
    with pytest.raises(DatabaseSetupError) as e:
        ensure_database(URL)
    assert e.value.kind == "create_denied"
    msg = prepare_db.SETUP_FAIL[e.value.kind].format(db=e.value.database)
    assert "CREATE DATABASE ss01_student;" in msg and "CREATEDB" in msg


def test_real_server_creates_missing_db_once_and_keeps_data():
    """실제 서버(학생 PC의 로캘 그대로)에서: 없는 DB 생성 → 데이터 넣기 → 두 번째 실행은 그대로 → 지우기."""
    from app.config import get_settings
    base = get_settings().database_url
    probe = conninfo_to_dict(base)["dbname"] + "_initdb_probe"
    url = make_conninfo(base, dbname=probe)
    admin = make_conninfo(base, dbname="postgres")
    try:
        with psycopg.connect(admin, autocommit=True, connect_timeout=5) as c:
            c.execute(psycopg.sql.SQL("DROP DATABASE IF EXISTS {}").format(psycopg.sql.Identifier(probe)))
    except psycopg.Error:
        pytest.skip("관리용 postgres DB에 접속할 수 없어 실제 생성 시험을 건너뜀(가짜 접속 시험은 위에서 확인)")
    try:
        try:
            created = ensure_database(url)
        except DatabaseSetupError as exc:
            if exc.kind == "create_denied":
                pytest.skip("이 계정에 CREATEDB 권한이 없어 실제 생성 시험을 건너뜀(안내 문구 시험은 위에서 확인)")
            raise
        assert created is True
        with psycopg.connect(url, autocommit=True) as c:
            c.execute("CREATE TABLE keep_me (v int)")
            c.execute("INSERT INTO keep_me VALUES (42)")
        assert ensure_database(url) is False
        with psycopg.connect(url) as c:
            assert c.execute("SELECT v FROM keep_me").fetchone() == (42,)
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(psycopg.sql.SQL("DROP DATABASE IF EXISTS {}").format(psycopg.sql.Identifier(probe)))


def test_check_step_stops_with_db_message_when_server_is_down(tmp_path):
    """DB 서버가 꺼져 있으면 자동 검사는 학생 코드 FAIL이 아니라 DB 안내와 종료 코드 2로 멈춘다."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    backend = Path(__file__).resolve().parents[1]
    env = dict(os.environ, SS01_DATABASE_URL="postgresql://nobody:x@127.0.0.1:1/ss01_down", PYTHONIOENCODING="utf-8")
    env.pop("SS01_DATABASE_SUFFIX", None)
    r = subprocess.run([sys.executable, "-m", "pytest", "-m", "step1", "-q", "-p", "no:cacheprovider"],
                       cwd=backend, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 2, r.stdout[-800:]
    assert "시험 DB를 준비할 수 없습니다" in r.stdout + r.stderr
    assert "FAIL  TODO" not in r.stdout
