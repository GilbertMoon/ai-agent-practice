"""Offline configuration, deterministic vectors and persistent lab telemetry."""
import hashlib
import math
import os
import re
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

load_dotenv(Path(__file__).with_name(".env"))
CATEGORIES = ("fall", "equipment", "management", "accidents")
FIXTURE_SUBJECT = "SAFETY_AGENT_SYNTHETIC_FIXTURE"
VECTOR_SIZE = 1536
CALL_KINDS = ("ingestion_embedding_calls", "query_embedding_calls", "llm_generation_calls")
USAGE_KINDS = CALL_KINDS + ("failed_calls", "retry_calls", "input_tokens", "output_tokens")
EMBEDDING_MODELS = ("hash-v1", "hash-v2")


class ModeBlocked(RuntimeError):
    """Raised before data processing or provider interaction in restricted modes."""


class Missing(ValueError):
    """A requested document, version or trace was not found."""


class Conflict(ValueError):
    """The request conflicts with current document state."""


class BudgetExceeded(RuntimeError):
    """The atomic team request limit was reached."""


def current_mode():
    return os.getenv("LAB_MODE", "OFFLINE").strip().upper()


def require_offline():
    if current_mode() != "OFFLINE":
        raise ModeBlocked("REAL_DATA and LIVE require separate data, transfer and model approvals.")


def db(readonly=False):
    require_offline()
    key = "READ_DATABASE_URL" if readonly else "DATABASE_URL"
    conn = psycopg.connect(
        os.environ[key], row_factory=dict_row, connect_timeout=5,
        options="-c statement_timeout=30000 -c lock_timeout=10000",
    )
    try:
        register_vector(conn)
    except Exception:
        conn.close()
        raise
    return conn


def profile():
    size = int(os.getenv("LAB_CHUNK_SIZE", "700"))
    overlap = int(os.getenv("LAB_CHUNK_OVERLAP", "100"))
    model = os.getenv("LAB_EMBEDDING_MODEL", EMBEDDING_MODELS[0])
    if not 100 <= size <= 2000 or not 0 <= overlap < size:
        raise ValueError("Invalid chunk size or overlap.")
    if model not in EMBEDDING_MODELS:
        raise ValueError("Unsupported offline embedding model.")
    return size, overlap, model


def processing_version():
    size, overlap, model = profile()
    return f"OFFLINE:page-char-v2:{size}:{overlap}:{model}:{VECTOR_SIZE}"


def data_root():
    root = Path(os.getenv("LAB_DATA_DIR", "data")).expanduser()
    return (Path(__file__).resolve().parent / root).resolve()


def reserve_usage(category, trace_id=None):
    require_offline()
    if category not in CALL_KINDS:
        raise ValueError("Unknown call type.")
    readonly = category == "query_embedding_calls"
    with db(readonly=readonly) as conn:
        if readonly:
            row = conn.execute("SELECT reserve_safety_query(%s) AS reserved", (trace_id,)).fetchone()
        else:
            row = conn.execute("SELECT reserve_safety_call(%s,%s) AS reserved", (category, trace_id)).fetchone()
    if not row["reserved"]:
        raise BudgetExceeded("Offline team request budget exhausted.")


def record_usage(category, trace_id=None, amount=1):
    require_offline()
    if category not in USAGE_KINDS or category in CALL_KINDS or type(amount) is not int or amount < 0:
        raise ValueError("Invalid usage record.")
    with db() as conn:
        conn.execute("INSERT INTO lab_usage(kind,trace_id,amount) VALUES(%s,%s,%s)", (category, trace_id, amount))


def usage(trace_id=None):
    with db() as conn:
        if trace_id is None:
            rows = conn.execute("SELECT kind, SUM(amount) AS count FROM lab_usage GROUP BY kind").fetchall()
        else:
            rows = conn.execute("SELECT kind, SUM(amount) AS count FROM lab_usage WHERE trace_id=%s GROUP BY kind", (trace_id,)).fetchall()
    counts = dict.fromkeys(USAGE_KINDS, 0)
    counts.update({row["kind"]: int(row["count"]) for row in rows})
    return counts


def offline_vector(text, model):
    if model not in EMBEDDING_MODELS:
        raise ValueError("Unsupported offline embedding model.")
    vector = [0.0] * VECTOR_SIZE
    tokens = re.findall(r"[^\W_]+", text.casefold())
    if not tokens:
        raise ValueError("No searchable tokens.")
    for token in tokens:
        digest = hashlib.sha256(f"{model}:{token}".encode()).digest()
        vector[int.from_bytes(digest[:4], "big") % VECTOR_SIZE] += 1
    norm = math.sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector]


def embed(texts, category="ingestion_embedding_calls", trace_id=None):
    require_offline()
    if not 1 <= len(texts) <= 32:
        raise ValueError("Embedding batch must contain 1–32 items.")
    reserve_usage(category, trace_id)
    model = profile()[2]
    return [offline_vector(text, model) for text in texts]
