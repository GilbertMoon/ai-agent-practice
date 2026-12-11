import os
from pathlib import Path
import psycopg
from psycopg import sql
from dotenv import load_dotenv
load_dotenv(Path.cwd() / ".env")
u = os.environ["DB_USER"].split(".")[0]
s = os.environ["DB_SCHEMA"]
if not u.startswith("ax2_") or not u.endswith("_user") or u[:-5] != s:
    raise SystemExit("HOLD: account/schema mismatch")
with psycopg.connect(host=os.environ["DB_HOST"], port=int(os.environ["DB_PORT"]),
    dbname=os.environ["DB_NAME"], user=os.environ["DB_USER"],
    password=os.environ["DB_PASSWORD"], sslmode="require", connect_timeout=10) as conn:
    with conn.cursor() as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute("SELECT current_user, session_user, current_schema()")
        if cur.fetchone() != (u, u, s):
            raise SystemExit("HOLD: actual identity mismatch")
        cur.execute("SELECT has_schema_privilege(current_user, 'extensions', 'USAGE'), has_schema_privilege(current_user, 'extensions', 'CREATE')")
        if cur.fetchone() != (True, False):
            raise SystemExit("HOLD: extension permissions")
        cur.execute("SELECT extensions.vector_dims('[1,0,0]'::extensions.vector), '[1,0,0]'::extensions.vector OPERATOR(extensions.<=>) '[1,0,0]'::extensions.vector")
        print("vector:", cur.fetchone())
        cur.execute("SELECT to_regclass(%s)", (sql.Identifier(s, "poc_chunks").as_string(conn),))
        exists = cur.fetchone()[0] is not None
        print("account/schema:", u, s, "rag_table:", exists)
        if exists:
            cur.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(s, "poc_chunks")))
            print("chunks:", cur.fetchone()[0])
        else:
            print("RAG_TABLE: NOT_RUN (Chapter 01 HOLD)")
