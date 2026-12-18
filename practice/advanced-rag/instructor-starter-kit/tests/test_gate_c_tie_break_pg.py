"""Gate C retrieval tie-break (supabase/migrations/005_gate_c_search_tie_break.sql) on a REAL, throw-away PostgreSQL.

The rows and their order come from PostgreSQL + pgvector executing the migrations of this kit, not from reading the
SQL text. Nothing here reaches Supabase or any other service: initdb creates a temporary cluster in a temp folder,
it listens on 127.0.0.1 only with a random port, and it is deleted at the end of the module.

Needs PostgreSQL binaries (initdb, pg_ctl, pg_config) with the pgvector extension: PG_BIN, or
C:\\Program Files\\PostgreSQL\\*\\bin, or /usr/lib/postgresql/<n>/bin. Without them every test here is SKIPPED (NOT_RUN),
never passed. With REQUIRE_PG_TESTS=1 (set in CI, where pgvector is installed) a missing binary is a FAILURE instead.

tests/conftest.py blocks psycopg.connect for every test (no real database). This module keeps its own reference to
the real function, taken at import, and uses it only in Cluster.connect: the connection string pins
hostaddr=127.0.0.1 and the port of the cluster this module started, libpq PG* environment variables are removed for
the whole module, and after connecting the server address, port and data directory are checked to be that temporary
cluster. The per-test guard (offline_isolation) still applies to every other test. The cluster uses trust authentication on
127.0.0.1 (acceptable for a throw-away cluster that only holds synthetic rows).

Layout (two databases in one cluster):
  existing  schema.sql + 002 + 003 + 003 + 004 applied, data loaded, THEN 005 applied (an install that already runs)
  fresh     schema.sql + 002 + 003 + 003 + 004 + 005 applied before any data (a new install)
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

import pytest

try:
    import psycopg
    from psycopg import errors
    from psycopg import sql
    from psycopg.types.json import Jsonb

    _REAL_CONNECT = psycopg.connect  # taken before conftest's per-test guard replaces it
except ImportError:  # pragma: no cover
    psycopg = None

KIT = Path(__file__).resolve().parents[1]
MIG = KIT / "supabase" / "migrations"
BEFORE_005 = [KIT / "supabase" / "schema.sql", MIG / "002_gate_c_documents.sql", MIG / "003_gate_c_material_metadata.sql",
              MIG / "003_pdf_source_provenance.sql", MIG / "004_gate_d_agent.sql"]
M005 = MIG / "005_gate_c_search_tie_break.sql"
R005 = MIG / "005_gate_c_search_tie_break.rollback.sql"
FUNC = "public.poc_match_active_chunks(vector, integer, boolean)"
DIM = 1536


def _newest_first(dirs: list[str]) -> list[str]:
    """.../<major>/bin sorted by numeric major, newest first ("18" before "9.6")."""
    def major(d: str) -> float:
        try:
            return float(Path(d).parent.name)
        except ValueError:
            return -1.0
    return sorted(dirs, key=major, reverse=True)


def find_bin() -> Path | None:
    candidates = [os.environ.get("PG_BIN", "")]
    candidates += _newest_first(glob.glob(r"C:\Program Files\PostgreSQL\*\bin"))
    candidates += _newest_first(glob.glob("/usr/lib/postgresql/*/bin")) + ["/usr/local/bin", "/usr/bin"]
    for c in candidates:
        exe = ".exe" if os.name == "nt" else ""
        if c and (Path(c) / f"initdb{exe}").exists() and (Path(c) / f"pg_config{exe}").exists():
            try:
                share = subprocess.run([str(Path(c) / "pg_config"), "--sharedir"], capture_output=True, text=True,
                                       timeout=30)
            except (OSError, subprocess.SubprocessError):
                continue
            if share.returncode == 0 and (Path(share.stdout.strip()) / "extension" / "vector.control").exists():
                return Path(c)
    return None


BIN = find_bin() if psycopg is not None else None
NOT_RUN = "PostgreSQL + pgvector binaries or psycopg not found (NOT_RUN)"
REQUIRED = os.environ.get("REQUIRE_PG_TESTS") == "1"
pytestmark = pytest.mark.skipif(BIN is None and not REQUIRED, reason=NOT_RUN)


def vec(**weights: float) -> str:
    """pgvector text for a 1536-dim vector; weights are given as e<index>=value."""
    v = [0.0] * DIM
    for k, w in weights.items():
        v[int(k[1:])] = w
    return "[" + ",".join(repr(x) for x in v) + "]"


Q = vec(e0=1.0)        # query used for distance / tie tests
QF = vec(e100=1.0)     # query used for filter tests

# Gate C documents (sha256 hex = file identity; chunk ids carry the sha, as poc_store_chunks requires).
V1, V2, DRAFT = "1" * 64, "2" * 64, "3" * 64
# Twelve chunks of the ACTIVE version at exactly the same distance (1.0) from Q: orthogonal basis vectors.
# They are stored in a shuffled order so that heap order is not id order.
TIED = [f"{V2}:{i:02d}" for i in (7, 2, 11, 0, 9, 4, 1, 10, 5, 8, 3, 6)]
NEAR = f"{V2}:near"                     # distance ~0.005 from Q: must come first
FAR = [(f"{V2}:fa", 0.5), (f"{V2}:fb", 0.8), (f"{V2}:fc", 0.95)]   # (id, cos to Q): ids opposite to distance order
V2_FILTER = f"{V2}:filter"              # close to QF (cos 0.9)
LEGACY_NEAR_QF = "legacy:qf"            # Gate B row (document_id NULL), exactly QF
LEGACY_TIED = "legacy:tied"             # Gate B row at distance 1.0 from Q: ties with TIED
SUPERSEDED_IDS = [f"{V1}:00", f"{V1}:01"]   # v1, identical to Q / QF: would be first if it leaked in
DRAFT_IDS = [f"{DRAFT}:00"]                  # PROCESSING (never activated), identical to Q
# A chunk flagged is_active = true whose document is NOT ACTIVE (PROCESSING). The kit's functions never produce it;
# it is inserted directly so that the `d.state = 'ACTIVE'` condition itself is tested, not only `c.is_active`.
DRAFT_FLAGGED = f"{DRAFT}:flagged"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Cluster:
    def __init__(self, bin_dir: Path):
        self.bin, self.dir, self.port = bin_dir, Path(tempfile.mkdtemp(prefix="gatec_pg_")), _free_port()

    def connect(self, db: str, autocommit: bool = True):
        dsn = f"host=127.0.0.1 hostaddr=127.0.0.1 port={self.port} dbname={db} user=admin connect_timeout=5"
        conn = _REAL_CONNECT(dsn, autocommit=autocommit)
        try:
            data_dir = conn.execute("select current_setting('data_directory')").fetchone()[0]
            if conn.autocommit is False:
                conn.rollback()
            same_dir = os.path.normcase(os.path.realpath(data_dir)) == os.path.normcase(os.path.realpath(self.dir / "data"))
            if not (conn.info.hostaddr == "127.0.0.1" and conn.info.port == self.port and same_dir):
                raise RuntimeError("connected server is not this module's temporary cluster")
        except BaseException:
            conn.close()
            raise
        return conn

    def start(self) -> "Cluster":
        data = self.dir / "data"
        if BIN is None:
            pytest.fail("REQUIRE_PG_TESTS=1 but PostgreSQL + pgvector binaries were not found")
        # Unix: keep the socket inside the temp folder (the default /var/run/postgresql may not be writable).
        sock = "" if os.name == "nt" else f" -c unix_socket_directories={self.dir}"
        init = subprocess.run([str(self.bin / "initdb"), "-D", str(data), "-U", "admin", "--auth=trust", "-E", "UTF8",
                               "--locale=C"], capture_output=True, text=True, errors="replace")
        if init.returncode != 0:
            pytest.fail(f"initdb failed ({init.returncode}): {init.stderr.strip()[-2000:]}")
        # The server inherits pipes on Windows, so its output is discarded (waiting on it would never end).
        subprocess.run([str(self.bin / "pg_ctl"), "-D", str(data), "-o", f"-p {self.port} -c listen_addresses=127.0.0.1{sock}",
                        "-l", str(self.dir / "log.txt"), "-w", "-t", "60", "start"], check=True,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
        with self.connect("postgres") as c:
            # Supabase-like roles: API roles without login; the kit grants to service_role only, which bypasses RLS
            # in Supabase (the kit's tables have RLS on and no policies).
            c.execute("create role anon nologin; create role authenticated nologin; "
                      "create role service_role nologin bypassrls")
            for db in ("existing", "fresh"):
                c.execute(f"create database {db}")
                # Supabase's default search_path also lists the extensions schema (where pgvector lives).
                c.execute(f'alter database {db} set search_path = "$user", public, extensions')
        for db in ("existing", "fresh"):
            with self.connect(db) as c:
                c.execute("create schema extensions; grant usage on schema extensions to public")
        return self

    def stop(self) -> None:
        try:
            if (self.dir / "data" / "postmaster.pid").exists():
                subprocess.run([str(self.bin / "pg_ctl"), "-D", str(self.dir / "data"), "-m", "immediate", "-w", "stop"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        finally:
            shutil.rmtree(self.dir, ignore_errors=True)


def apply(conn, path: Path) -> None:
    """One file = one transaction (003_pdf_source_provenance.sql carries its own BEGIN/COMMIT)."""
    script = path.read_text(encoding="utf-8")
    own_transaction = "\nbegin;\n" in "\n" + script.lower()
    conn.execute(script if own_transaction else f"begin;\n{script}\ncommit;")


def load_data(conn) -> None:
    """Data through the kit's own functions, so the document states come from the real state transitions."""
    conn.execute("insert into public.poc_chunks (id, source, page, content, embedding) values "
                 "(%s, 'gate-b.pdf', 1, 'legacy near QF', %s::vector), (%s, 'gate-b.pdf', 2, 'legacy tied', %s::vector)",
                 (LEGACY_NEAR_QF, QF, LEGACY_TIED, vec(e50=1.0)))

    def register(sha: str) -> str:
        r = conn.execute("select public.poc_register_document('kb', %s, 'kb.pdf', 100, 'local', 'run_t')", (sha,)).fetchone()[0]
        return r["document"]["doc_id"]

    def rows(items):
        # poc_store_chunks reads the embedding as a JSON array ((r->'embedding')::text::vector)
        return Jsonb([{"id": i, "source": "kb.pdf", "page": 1, "content": i, "embedding": json.loads(e)}
                      for i, e in items])

    v1 = register(V1)
    conn.execute("select public.poc_store_chunks(%s, %s)", (v1, rows([(SUPERSEDED_IDS[0], Q), (SUPERSEDED_IDS[1], QF)])))
    conn.execute("select public.poc_activate_document(%s, 2)", (v1,))

    v2_items = [(NEAR, vec(e0=0.995, e1=0.0998749217771909))]
    v2_items += [(i, vec(e0=c, e2=(1 - c * c) ** 0.5)) for i, c in FAR]
    v2_items += [(i, vec(**{f"e{10 + n}": 1.0})) for n, i in enumerate(TIED)]
    v2_items += [(V2_FILTER, vec(e100=0.9, e101=0.4358898943540674))]
    v2 = register(V2)
    conn.execute("select public.poc_store_chunks(%s, %s)", (v2, rows(v2_items)))
    conn.execute("select public.poc_activate_document(%s, %s)", (v2, len(v2_items)))

    draft = conn.execute("select public.poc_register_document('draft', %s, 'draft.pdf', 100, 'local', 'run_t')",
                         (DRAFT,)).fetchone()[0]["document"]["doc_id"]
    conn.execute("select public.poc_store_chunks(%s, %s)", (draft, rows([(DRAFT_IDS[0], Q)])))
    conn.execute("insert into public.poc_chunks (id, source, page, content, embedding, document_id, is_active) "
                 "values (%s, 'draft.pdf', 1, 'flagged', %s::vector, %s, true)", (DRAFT_FLAGGED, Q, draft))


SCHEMA_SNAPSHOT = (
    "select md5(string_agg(c.relname || ':' || a.attname || ':' || format_type(a.atttypid, a.atttypmod) || ':' "
    "|| a.attnotnull, ',' order by c.relname, a.attnum)) from pg_attribute a join pg_class c on c.oid = a.attrelid "
    "where c.relnamespace = 'public'::regnamespace and a.attnum > 0 and not a.attisdropped",
    "select md5(string_agg(c.relname || ':' || c.relkind::text || ':' || coalesce(c.relacl::text, '') || ':' "
    "|| c.relrowsecurity, ',' order by c.relname)) from pg_class c where c.relnamespace = 'public'::regnamespace",
    "select md5(string_agg(conrelid::regclass::text || ':' || conname || ':' || pg_get_constraintdef(oid), ',' "
    "order by conrelid::regclass::text, conname)) from pg_constraint where connamespace = 'public'::regnamespace",
    "select md5(coalesce(string_agg(p.polrelid::regclass::text || ':' || p.polname || ':' || p.polcmd::text || ':' "
    "|| p.polroles::text || ':' || coalesce(pg_get_expr(p.polqual, p.polrelid), '') || ':' "
    "|| coalesce(pg_get_expr(p.polwithcheck, p.polrelid), ''), ',' order by p.polrelid::regclass::text, p.polname), "
    "'')) from pg_policy p join pg_class c on c.oid = p.polrelid where c.relnamespace = 'public'::regnamespace",
)


def snapshot(conn) -> tuple:
    """Every column of every row of every table in public (Gate B/C/D, 003/004 columns included), plus the
    columns, relations, privileges, RLS flags, constraints and RLS policies of the public schema."""
    tables = [r[0] for r in conn.execute("select tablename from pg_tables where schemaname = 'public' order by 1")]
    rows = tuple(conn.execute(sql.SQL("select md5(coalesce(string_agg(t::text, '|' order by t::text), '')) "
                                      "from public.{} t").format(sql.Identifier(t))).fetchone()[0] for t in tables)
    return tuple(tables), rows, tuple(conn.execute(q).fetchone()[0] for q in SCHEMA_SNAPSHOT)


def match(conn, query: str, *args):
    placeholders = "".join(", %s" for _ in args)
    cur = conn.execute(f"select * from public.poc_match_active_chunks(%s::vector{placeholders})", (query, *args))
    return [r[0] for r in cur.fetchall()], cur


def sims(conn, query: str, *args) -> list[float]:
    placeholders = "".join(", %s" for _ in args)
    query_sql = f"select similarity from public.poc_match_active_chunks(%s::vector{placeholders})"
    return [r[0] for r in conn.execute(query_sql, (query, *args)).fetchall()]


def func_facts(conn) -> dict:
    row = conn.execute(
        "select pg_get_functiondef(p.oid), p.prosecdef, p.provolatile, p.proconfig, coalesce(p.proacl::text, ''), "
        "pg_get_function_result(p.oid), pg_get_function_arguments(p.oid), l.lanname "
        "from pg_proc p join pg_language l on l.oid = p.prolang where p.oid = %s::regprocedure", (FUNC,)).fetchone()
    keys = ("def", "security_definer", "volatility", "config", "acl", "result", "arguments", "language")
    return dict(zip(keys, row))


def build(cluster) -> dict:
    """existing: 002..004, data, then 005 (rows and function facts recorded around it); fresh: 002..005, then data."""
    facts = {}
    with cluster.connect("existing") as c:
        for f in BEFORE_005:
            apply(c, f)
        load_data(c)
        facts["existing_before"] = func_facts(c)
        facts["before_rows"] = {
            "q_tie": match(c, Q, 4)[0], "q_default": match(c, Q)[0], "q_10": match(c, Q, 10)[0],
            "q_10_sims": sims(c, Q, 10), "qf_no_legacy_sims": sims(c, QF, 10, False),
            "qf_legacy": match(c, QF, 10, True)[0], "qf_no_legacy": match(c, QF, 10, False)[0],
            "count": {n: len(match(c, Q, n)[0]) for n in (-5, 0, 1, 4, 10, 11, 1000)},
            "null_count": len(match(c, Q, None)[0]),
        }
        facts["rows_before_005"] = snapshot(c)
        apply(c, M005)
        facts["rows_after_005"] = snapshot(c)
        facts["existing_after"] = func_facts(c)
    with cluster.connect("fresh") as c:
        for f in BEFORE_005 + [M005]:
            apply(c, f)
        facts["fresh_after"] = func_facts(c)
        load_data(c)
    return facts


@pytest.fixture(scope="module")
def pg():
    with pytest.MonkeyPatch.context() as mp:
        for key in [k for k in os.environ if k.startswith("PG") and k != "PG_BIN"]:
            mp.delenv(key)   # libpq PGHOST/PGHOSTADDR/PGSERVICE/PGOPTIONS... must not redirect the connection
        cluster = Cluster(BIN)
        try:
            cluster.start()
            yield cluster, build(cluster)
        finally:
            cluster.stop()


def expected_q(k: int) -> list[str]:
    """Q ranking: NEAR, then FAR by distance, then every chunk at distance 1.0 in id order. Python's sorted() equals
    the database order only because the cluster is created with --locale=C (byte order)."""
    far = [i for i, _ in sorted(FAR, key=lambda x: -x[1])]
    tied = sorted(TIED + [LEGACY_TIED, V2_FILTER, LEGACY_NEAR_QF])   # all orthogonal to Q
    return ([NEAR] + far + tied)[:k]


# ---------------- 1-4: ordering ----------------
@pytest.mark.parametrize("db", ["existing", "fresh"])
def test_different_distances_are_ordered_by_distance_not_id(pg, db):
    cluster, _ = pg
    with cluster.connect(db) as c:
        ids, _ = match(c, Q, 4)
        got = sims(c, Q, 4)
    assert ids == [NEAR] + [i for i, _ in sorted(FAR, key=lambda x: -x[1])]
    assert got == sorted(got, reverse=True) and len(set(got)) == 4
    assert [i for i, _ in FAR] == sorted(i for i, _ in FAR)   # FAR ids ascend while their distance DEscends


@pytest.mark.parametrize("db", ["existing", "fresh"])
def test_equal_distances_are_ordered_by_id(pg, db):
    cluster, _ = pg
    with cluster.connect(db) as c:
        rows = c.execute("select id, similarity from public.poc_match_active_chunks(%s::vector, 10)", (Q,)).fetchall()
    tied = [r for r in rows if r[1] == 0.0]
    assert len(tied) == 6 and [r[0] for r in rows] == expected_q(10)
    assert [r[0] for r in tied] == sorted(r[0] for r in tied)


@pytest.mark.parametrize("db", ["existing", "fresh"])
@pytest.mark.parametrize("k", [5, 6, 7, 9])
def test_top_k_boundary_inside_a_tie_takes_the_smallest_ids(pg, db, k):
    cluster, _ = pg
    with cluster.connect(db) as c:
        ids, _ = match(c, Q, k)
    assert ids == expected_q(k)   # 4 distinct distances first, then the k-4 smallest ids of the 15 tied rows


@pytest.mark.parametrize("db", ["existing", "fresh"])
def test_repeated_calls_and_new_sessions_return_the_same_rows(pg, db):
    cluster, _ = pg
    seen = set()
    for _ in range(3):
        with cluster.connect(db) as c:
            for k in (5, 7, 10):
                seen.add((k, tuple(match(c, Q, k)[0])))
    assert seen == {(k, tuple(expected_q(k))) for k in (5, 7, 10)}


def test_rows_inside_a_tie_were_not_already_in_id_order_before_005(pg):
    """Discrimination check: before 005 the same data did not come back in id order inside the tie, so the
    tie-break tests above would fail against the 002 definition (the rollback is checked the same way below).
    The 002 order inside a tie is whatever PostgreSQL's top-N heapsort returns for this insert order; on another
    PostgreSQL version it could happen to be id order. That would make this test fail (a false failure), never
    let a missing tie-break pass."""
    _, facts = pg
    assert facts["before_rows"]["q_10"][:4] == expected_q(4)          # distinct distances: unchanged
    assert facts["before_rows"]["q_10"] != expected_q(10)             # tie: not id order
    assert sorted(facts["before_rows"]["q_10"][4:]) != facts["before_rows"]["q_10"][4:]


# ---------------- 5-8: existing filter contract ----------------
@pytest.mark.parametrize("db", ["existing", "fresh"])
def test_only_active_versions_are_searched_superseded_and_processing_excluded(pg, db):
    cluster, _ = pg
    with cluster.connect(db) as c:
        states = dict(c.execute("select doc_id, state from public.poc_documents").fetchall())
        returned = set()
        for q in (Q, QF):
            for legacy in (True, False):
                returned |= set(match(c, q, 10, legacy)[0])
    assert states == {"kb@v1": "SUPERSEDED", "kb@v2": "ACTIVE", "draft@v1": "PROCESSING"}
    # identical to the query vector, still never returned; DRAFT_FLAGGED is excluded only by d.state = 'ACTIVE'
    assert not returned & set(SUPERSEDED_IDS + DRAFT_IDS + [DRAFT_FLAGGED])


@pytest.mark.parametrize("db", ["existing", "fresh"])
def test_legacy_rows_are_included_by_default_and_excluded_on_request(pg, db):
    cluster, _ = pg
    with cluster.connect(db) as c:
        with_default, _ = match(c, QF, 10)
        with_legacy, _ = match(c, QF, 10, True)
        without, _ = match(c, QF, 10, False)
    assert with_default == with_legacy and with_legacy[:2] == [LEGACY_NEAR_QF, V2_FILTER]
    assert without[0] == V2_FILTER and not {LEGACY_NEAR_QF, LEGACY_TIED} & set(without)
    assert all(i.startswith(V2 + ":") for i in without)


@pytest.mark.parametrize("db", ["existing", "fresh"])
def test_match_count_is_clamped_to_1_10_and_defaults_to_4(pg, db):
    cluster, facts = pg
    with cluster.connect(db) as c:
        counts = {n: len(match(c, Q, n)[0]) for n in (-5, 0, 1, 4, 10, 11, 1000)}
        default, null_count = len(match(c, Q)[0]), len(match(c, Q, None)[0])
    assert counts == {-5: 1, 0: 1, 1: 1, 4: 4, 10: 10, 11: 10, 1000: 10} == facts["before_rows"]["count"]
    assert default == 4 and null_count == facts["before_rows"]["null_count"] == 1


def test_results_match_the_002_function_wherever_002_was_already_deterministic(pg):
    cluster, facts = pg
    before = facts["before_rows"]
    with cluster.connect("existing") as c:
        assert match(c, Q, 4)[0] == before["q_tie"] and match(c, Q)[0] == before["q_default"]
        # k=10 ends inside a 15-row tie: 002 picked any 6 of them, 005 picks the 6 smallest ids. The distances
        # returned are the same; only which tied rows (and their order) is now fixed.
        assert match(c, Q, 10)[0][:4] == before["q_10"][:4] and sims(c, Q, 10) == before["q_10_sims"]
        assert match(c, QF, 10, True)[0][:2] == before["qf_legacy"][:2]
        assert match(c, QF, 10, False)[0][0] == before["qf_no_legacy"][0] == V2_FILTER
        assert sims(c, QF, 10, False) == before["qf_no_legacy_sims"]


# ---------------- 9: privileges and function properties ----------------
@pytest.mark.parametrize("db", ["existing", "fresh"])
def test_only_service_role_can_execute_and_it_runs_as_the_caller(pg, db):
    cluster, _ = pg
    with cluster.connect(db, autocommit=False) as c:
        for role in ("anon", "authenticated"):
            c.execute(f"set role {role}")
            with pytest.raises(errors.InsufficientPrivilege) as e:
                c.execute("select * from public.poc_match_active_chunks(%s::vector, 4)", (Q,))
            assert "function poc_match_active_chunks" in e.value.diag.message_primary
            c.rollback()
        c.execute("set role service_role")
        assert [r[0] for r in c.execute("select * from public.poc_match_active_chunks(%s::vector, 4)", (Q,))] == expected_q(4)
        c.rollback()
        # SECURITY INVOKER: a role that may execute the function but cannot read the tables is still refused.
        c.execute(f"grant execute on function {FUNC} to authenticated")
        c.execute("set role authenticated")
        with pytest.raises(errors.InsufficientPrivilege) as e:
            c.execute("select * from public.poc_match_active_chunks(%s::vector, 4)", (Q,))
        assert e.value.diag.message_primary.startswith("permission denied for table poc_")
        c.rollback()   # the grant above is rolled back with the transaction


# ---------------- 10: new install and existing install reach the same function ----------------
def test_existing_and_fresh_installs_have_the_same_function_after_005(pg):
    _, facts = pg
    assert facts["existing_after"] == facts["fresh_after"]
    assert "order by c.embedding <=> query_embedding, c.id\n" in facts["fresh_after"]["def"]


def test_005_changes_only_the_order_by_and_keeps_properties_and_privileges(pg):
    _, facts = pg
    before, after = facts["existing_before"], facts["existing_after"]
    assert {k: v for k, v in before.items() if k != "def"} == {k: v for k, v in after.items() if k != "def"}
    assert after["def"].replace(", c.id\n", "\n") == before["def"]
    assert before["security_definer"] is False and before["volatility"] == "s" and before["language"] == "sql"
    assert before["config"] == ["search_path=public, extensions"]
    assert set(before["acl"].strip("{}").split(",")) == {"admin=X/admin", "service_role=X/admin"}   # no PUBLIC/anon
    assert before["result"] == ("TABLE(id text, source text, page integer, content text, similarity double precision, "
                                "document_id text, document_key text, version integer)")
    assert before["arguments"] == "query_embedding vector, match_count integer DEFAULT 4, include_legacy boolean DEFAULT true"


def test_rollback_restores_the_002_definition_and_005_can_be_reapplied(pg):
    cluster, facts = pg
    with cluster.connect("existing") as c:
        apply(c, R005)
        try:
            assert func_facts(c) == facts["existing_before"]
            restored = match(c, Q, 10)[0]
            assert restored == facts["before_rows"]["q_10"] and restored != expected_q(10)   # 002 order again
        finally:
            apply(c, M005)   # leave the shared database on 005 even if an assert above fails
        apply(c, M005)   # idempotent: applying twice gives the same function
        assert func_facts(c) == facts["existing_after"]
        assert match(c, Q, 10)[0] == expected_q(10)


def test_005_touches_no_rows(pg):
    """Every column of every row, from right before 005 on the existing install to right after it, and again for a
    re-apply."""
    cluster, facts = pg
    assert facts["rows_after_005"] == facts["rows_before_005"]
    with cluster.connect("existing") as c:
        before = snapshot(c)
        apply(c, M005)
        assert snapshot(c) == before
