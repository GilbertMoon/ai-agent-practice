"""LangChain BaseRetriever와 Retriever.invoke().

교수자 Reference 구현의 RowsRetriever와 같은 구조다.
- Vector Store는 '저장하고 찾는 곳', Retriever는 '질문 → Document 목록'이라는 LangChain 표준 입구다.
- 검색 함수(질문, k) → 행 목록을 주입받는다. Retriever.invoke(질문)는 순위(rank)·점수(similarity)·점수 종류
  (score_kind)·출처(doc_id, page, start_index …)를 metadata에 담은 Document 목록을 돌려준다.
- RetrieverCallRecorder는 콜백으로 Retriever 시작·종료만 센다(질문·본문은 저장하지 않는다).
"""
from __future__ import annotations

from typing import Callable

from langchain_core.callbacks import BaseCallbackHandler, CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever

PROVENANCE_KEYS = ("document_key", "doc_id", "version", "source_version_label", "page_start", "page_end",
                   "start_index")
ROW_KEYS = ("id", "source", "page", "content", "similarity")


def row_to_document(row: dict, rank: int, score_kind: str) -> Document:
    metadata = {"id": row["id"], "source": row["source"], "page": row["page"], "similarity": row["similarity"],
                "rank": rank, "score_kind": score_kind}
    metadata.update({k: row[k] for k in PROVENANCE_KEYS if k in row})
    return Document(page_content=row["content"], metadata=metadata, id=row["id"])


def document_to_row(doc: Document) -> dict:
    md = doc.metadata
    row = {"id": md["id"], "source": md["source"], "page": md["page"], "content": doc.page_content,
           "similarity": md["similarity"]}
    row.update({k: md[k] for k in PROVENANCE_KEYS if k in md})
    return row


class RowsRetriever(BaseRetriever):
    """검색 함수를 감싸는 BaseRetriever. _get_relevant_documents만 구현하면 invoke·batch·콜백은 LangChain이 제공한다."""

    search: Callable[[str, int], list[dict]]
    k: int = 4
    score_kind: str = "synthetic_cosine"

    def _get_relevant_documents(self, query: str, *, run_manager: CallbackManagerForRetrieverRun) -> list[Document]:
        rows = self.search(query, self.k)
        if len(rows) > self.k:
            raise ValueError("search returned more than k rows")
        return [row_to_document(r, i, self.score_kind) for i, r in enumerate(rows, 1)]


class RetrieverCallRecorder(BaseCallbackHandler):
    def __init__(self):
        self.starts = 0
        self.ends = 0
        self.documents = 0

    def on_retriever_start(self, serialized, query, **kwargs):
        self.starts += 1

    def on_retriever_end(self, documents, **kwargs):
        self.ends += 1
        self.documents += len(documents)

    def summary(self) -> dict:
        return {"invoked": self.starts > 0, "starts": self.starts, "ends": self.ends, "documents": self.documents}
