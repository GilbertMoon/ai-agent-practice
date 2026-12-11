import os
from getpass import getpass
from pathlib import Path

import psycopg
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
        cur.execute("""
            SELECT current_user, current_schema()
        """)

        db_user, db_schema = cur.fetchone()

        # 개인 DB 계정 및 Schema 일치 여부 확인
        assert db_user == DB_ROLE, "Account mismatch"
        assert db_schema == DB_SCHEMA, "Schema mismatch"

        print(f"DB USER: {db_user}")
        print(f"DB SCHEMA: {db_schema}")
        print("ENV DB CONNECTION PASS")
