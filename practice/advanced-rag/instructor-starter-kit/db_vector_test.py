import os
from getpass import getpass
from pathlib import Path

import psycopg
from psycopg import sql
from uuid import uuid4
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

# 1536차원 합성 벡터 생성
vector = "[" + ",".join(
    ["1"] + ["0"] * 1535
) + "]"

test_id = "synthetic-" + uuid4().hex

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

        # 1. 개인 계정 및 Schema 확인
        cur.execute("SELECT current_user, current_schema()")
        assert cur.fetchone() == (DB_ROLE, DB_SCHEMA)

        print("DB CONNECTION PASS")

        # 2. 합성 벡터 저장
        cur.execute(
            sql.SQL("""
                INSERT INTO {}.poc_chunks
                    (id, source, page, content, embedding)
                VALUES (%s, %s, %s, %s, %s::extensions.vector)
            """).format(sql.Identifier(DB_SCHEMA)),
            (
                test_id,
                "synthetic_test",
                1,
                "Advanced RAG Vector Test",
                vector
            )
        )

        print("VECTOR INSERT PASS")

        # 3. 저장된 벡터 차원 확인
        cur.execute(
            sql.SQL("""
                SELECT extensions.vector_dims(embedding)
                FROM {}.poc_chunks
                WHERE id = %s
            """).format(sql.Identifier(DB_SCHEMA)),
            (test_id,)
        )

        dimensions = cur.fetchone()[0]
        assert dimensions == 1536

        print(f"VECTOR DIMENSION PASS: {dimensions}")

        # 4. 개인 Schema의 검색 함수 실행
        cur.execute(
            sql.SQL("""
                SELECT id, similarity
                FROM {}.poc_match_chunks(
                    %s::extensions.vector, 4
                )
            """).format(sql.Identifier(DB_SCHEMA)),
            (vector,)
        )

        rows = cur.fetchall()

        assert any(
            row[0] == test_id and abs(row[1] - 1.0) < 0.000001
            for row in rows
        ), "Vector search verification failed"

        print("VECTOR SEARCH PASS")
        print(rows)

    # 실습 데이터가 남지 않도록 롤백
    conn.rollback()
    print("ROLLBACK PASS")

print("ALL VECTOR TESTS PASS")
