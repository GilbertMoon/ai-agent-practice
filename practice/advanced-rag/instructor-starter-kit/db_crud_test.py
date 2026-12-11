import os
from getpass import getpass
from pathlib import Path

import psycopg
from psycopg import sql
from dotenv import load_dotenv

# 학생별 DB 계정 · 스키마 분리 정책(ax2_<이름>, 계정 <스키마>_user, TLS 필수)은
# Starter Kit의 scripts/student_db.py 검증을 그대로 재사용한다.
from scripts.student_db import personal_settings

# 접속 정보(DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_SSLMODE, DB_SCHEMA)는
# Starter Kit 폴더의 .env 에서 읽는다(.env 는 Git 추적 제외, 예시는 .env.example).
# 이미 설정된 환경변수가 .env 보다 우선한다.
load_dotenv(Path(__file__).resolve().parent / ".env")

# 비밀번호는 .env 의 DB_PASSWORD, 없으면 실행 시 직접 입력한다.
if not os.environ.get("DB_PASSWORD"):
    os.environ["DB_PASSWORD"] = getpass("DB Password: ")

settings = personal_settings()
DB_ROLE = settings["role"]
DB_SCHEMA = settings["schema"]

with psycopg.connect(
    host=settings["host"],
    port=settings["port"],
    dbname=settings["dbname"],
    user=settings["user"],
    password=settings["password"],
    sslmode=settings["sslmode"],
    connect_timeout=10,
) as conn:
    with conn.cursor() as cur:

        # 개인 DB 계정 및 Schema 확인
        cur.execute("SELECT current_user, current_schema()")

        assert cur.fetchone() == (
            DB_ROLE,
            DB_SCHEMA,
        ), "Account or schema mismatch"

        print("DB CONNECTION PASS")

        # 테스트 테이블 생성 (개인 Schema)
        cur.execute(sql.SQL("""
            CREATE TABLE IF NOT EXISTS {}.crud_test (
                id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                content TEXT NOT NULL,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        """).format(sql.Identifier(DB_SCHEMA)))

        print("TABLE CREATE PASS")

        # CREATE: 테스트 데이터 등록
        cur.execute(sql.SQL("""
            INSERT INTO {}.crud_test (content)
            VALUES (%s)
            RETURNING id
        """).format(sql.Identifier(DB_SCHEMA)), ("Advanced RAG CRUD Test",))

        created_id = cur.fetchone()[0]

        print(f"CREATE PASS: id={created_id}")

        # READ: 등록한 데이터 조회
        cur.execute(sql.SQL("""
            SELECT id, content, created_at
            FROM {}.crud_test
            WHERE id = %s
        """).format(sql.Identifier(DB_SCHEMA)), (created_id,))

        row = cur.fetchone()

        # 조회 결과 검증
        assert row is not None, "Data not found"
        assert row[1] == "Advanced RAG CRUD Test"

        print(f"READ PASS: {row}")

    # 데이터베이스 변경사항 저장
    conn.commit()

    print("COMMIT PASS")
