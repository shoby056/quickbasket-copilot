"""Help-center knowledge base: loading, chunking, indexing and search."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

_TITLE_PATTERN = re.compile(r"(?m)^#[ \t]+(.+?)[ \t]*$")
_HEADING_PATTERN = re.compile(r"(?m)^##[ \t]+(.+?)[ \t]*$")
_DEFAULT_COLLECTION = "quickbasket_help"
_DEFAULT_FOLDER = "data/help"
_DEFAULT_MAX_CHARS = 800
_DEFAULT_MIN_SCORE = 0.6
_MAX_RESULTS = 3
_OVERLAP_CAP = 100


def _safe_error_message(exc: Exception) -> str:
    """Return an exception message with configured API keys hidden."""
    message = str(exc) or exc.__class__.__name__
    for name in ("GOOGLE_API_KEY", "QDRANT_API_KEY"):
        secret = os.environ.get(name, "").strip()
        if secret:
            message = message.replace(secret, "[REDACTED]")
    return message


def _extract_title(text: str, fallback: str) -> str:
    """Return the first Markdown H1 heading, or the supplied fallback."""
    match = _TITLE_PATTERN.search(text)
    if match:
        title = match.group(1).strip()
        if title:
            return title
    return fallback


def load_help_pages(folder: str | Path = _DEFAULT_FOLDER) -> list[Document]:
    """Load one LangChain Document per Markdown help page."""
    path = Path(folder)
    if not path.is_dir():
        return []

    pages: list[Document] = []
    for file_path in sorted(path.glob("*.md"), key=lambda item: item.name):
        try:
            text = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        title = _extract_title(text, file_path.stem)
        pages.append(
            Document(
                page_content=text,
                metadata={"file": file_path.name, "title": title},
            )
        )
    return pages


def _section_source(title: str, heading: str) -> str:
    """Build the combined Title › Heading source label."""
    if title and heading and title != heading:
        return f"{title} › {heading}"
    return title or heading


def _split_text(text: str, max_chars: int) -> list[str]:
    """Split text into chunks of at most max_chars with a small overlap."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    overlap = min(_OVERLAP_CAP, max(max_chars // 4, 0))
    if overlap >= max_chars:
        overlap = max(max_chars - 1, 0)

    chunks: list[str] = []
    start = 0
    length = len(cleaned)
    while start < length:
        end = min(start + max_chars, length)
        if end < length:
            window = cleaned[start:end]
            break_at = window.rfind("\n")
            if break_at < max_chars // 2:
                break_at = window.rfind(" ")
            minimum_break = max(max_chars // 2, 1)
            if break_at >= minimum_break:
                end = start + break_at
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= length:
            break
        next_start = end - overlap
        if next_start <= start:
            next_start = start + 1
        start = next_start
    return chunks


def _page_sections(page: Document) -> list[tuple[str, str]]:
    """Split one page into (heading, body) sections at H2 headings."""
    text = page.page_content or ""
    title = str(page.metadata.get("title", "") or "")
    matches = list(_HEADING_PATTERN.finditer(text))
    sections: list[tuple[str, str]] = []

    if not matches:
        lines = [
            line
            for line in text.splitlines()
            if not re.match(r"^#[ \t]+", line.strip())
        ]
        body = "\n".join(lines).strip()
        if body:
            sections.append((title, body))
        return sections

    preamble = text[: matches[0].start()]
    preamble_lines = [
        line
        for line in preamble.splitlines()
        if not re.match(r"^#[ \t]+", line.strip())
    ]
    preamble_body = "\n".join(preamble_lines).strip()
    if preamble_body:
        sections.append((title, preamble_body))

    for index, match in enumerate(matches):
        heading = match.group(1).strip()
        body_start = match.end()
        body_end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[body_start:body_end].strip()
        if body:
            sections.append((heading, body))
    return sections


def split_pages(
    pages: list[Document], max_chars: int = _DEFAULT_MAX_CHARS
) -> list[Document]:
    """Split pages into size-limited Document chunks with source metadata."""
    if max_chars <= 0:
        raise ValueError("max_chars must be a positive integer.")

    chunks: list[Document] = []
    for page in pages:
        file_name = str(page.metadata.get("file", "") or "")
        title = str(page.metadata.get("title", "") or "")
        for heading, body in _page_sections(page):
            source = _section_source(title, heading)
            for piece in _split_text(body, max_chars):
                chunks.append(
                    Document(
                        page_content=piece,
                        metadata={
                            "file": file_name,
                            "title": title,
                            "heading": heading,
                            "source": source,
                        },
                    )
                )
    return chunks


def _embedding_size(
    embeddings: Embeddings, chunks: list[Document]
) -> tuple[list[list[float]], int]:
    """Embed chunks and return vectors plus the actual embedding dimension."""
    if chunks:
        vectors = embeddings.embed_documents(
            [chunk.page_content for chunk in chunks]
        )
        if not vectors:
            raise ValueError("Embedding model returned no vectors.")
        return vectors, len(vectors[0])
    probe = embeddings.embed_query("QuickBasket")
    return [], len(probe)


def build_index(
    client: QdrantClient,
    embeddings: Embeddings,
    collection: str = _DEFAULT_COLLECTION,
    folder: str | Path = _DEFAULT_FOLDER,
) -> dict[str, int]:
    """Rebuild a Qdrant collection with every help-center chunk."""
    pages = load_help_pages(folder)
    chunks = split_pages(pages)
    vectors, dimension = _embedding_size(embeddings, chunks)

    if client.collection_exists(collection):
        client.delete_collection(collection)
    client.create_collection(
        collection_name=collection,
        vectors_config=VectorParams(size=dimension, distance=Distance.COSINE),
    )

    if chunks:
        points = [
            PointStruct(
                id=index,
                vector=[float(value) for value in vectors[index]],
                payload={
                    "text": chunk.page_content,
                    "source": chunk.metadata["source"],
                    "file": chunk.metadata["file"],
                    "title": chunk.metadata["title"],
                    "heading": chunk.metadata["heading"],
                },
            )
            for index, chunk in enumerate(chunks)
        ]
        client.upsert(collection_name=collection, points=points)

    return {"pages": len(pages), "chunks": len(chunks)}


class HelpSearch:
    """Search the indexed QuickBasket help center."""

    def __init__(
        self,
        client: QdrantClient,
        embeddings: Embeddings,
        collection: str = _DEFAULT_COLLECTION,
        min_score: float = _DEFAULT_MIN_SCORE,
    ) -> None:
        self.client = client
        self.embeddings = embeddings
        self.collection = collection
        self.min_score = min_score

    def search(self, query: str) -> dict[str, Any]:
        """Return up to three best matching help chunks or a safe not-found."""
        cleaned = query.strip() if isinstance(query, str) else ""
        if not cleaned:
            return {
                "found": False,
                "results": [],
                "error": "Query is empty.",
            }
        try:
            vector = self.embeddings.embed_query(cleaned)
            response = self.client.query_points(
                collection_name=self.collection,
                query=vector,
                limit=_MAX_RESULTS,
                with_payload=True,
            )
            points = list(response.points)
            results: list[dict[str, Any]] = []
            for point in points:
                payload = point.payload or {}
                results.append(
                    {
                        "text": str(payload.get("text", "")),
                        "source": str(payload.get("source", "")),
                        "file": str(payload.get("file", "")),
                        "score": float(point.score),
                    }
                )
            results.sort(key=lambda item: item["score"], reverse=True)
        except Exception as exc:
            return {
                "found": False,
                "results": [],
                "error": f"Help center search failed: {_safe_error_message(exc)}",
            }

        if not results or results[0]["score"] < self.min_score:
            return {"found": False, "results": [], "error": None}
        return {"found": True, "results": results[:_MAX_RESULTS], "error": None}
