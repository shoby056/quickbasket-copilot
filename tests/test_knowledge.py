"""Offline tests for Feature 4 knowledge base (K1 to K8)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from langchain_core.documents import Document

from copilot import cli, knowledge
from tests.fakes import fake_embeddings, memory_qdrant

ROOT = Path(__file__).resolve().parents[1]


class RecordingEmbeddings:
    """Wrap fake embeddings and record every text embedded."""

    def __init__(self) -> None:
        self.inner = fake_embeddings()
        self.document_batches: list[list[str]] = []
        self.queries: list[str] = []

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.document_batches.append(list(texts))
        return self.inner.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return self.inner.embed_query(text)


def _write_page(folder: Path, name: str, content: str) -> Path:
    path = folder / name
    path.write_text(content, encoding="utf-8")
    return path


def _sample_help_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "help"
    folder.mkdir()
    _write_page(
        folder,
        "01-refunds.md",
        "# Refund policy\n\n"
        "## Fresh items\n"
        "Fresh food can be refunded within 24 hours of delivery.\n\n"
        "## Delivery fee\n"
        "The delivery fee is never refunded.\n",
    )
    _write_page(
        folder,
        "02-delivery.md",
        "# Delivery\n\n"
        "## Areas\n"
        "We deliver to Clifton, Gulshan and nearby areas.\n",
    )
    return folder


# K1: loading help pages


def test_K1a_load_supplied_help_pages() -> None:
    pages = knowledge.load_help_pages(str(ROOT / "data" / "help"))

    assert len(pages) == 20
    assert all(isinstance(page, Document) for page in pages)
    files = [page.metadata["file"] for page in pages]
    assert files == sorted(files)
    assert "07-refund-policy.md" in files
    refund = next(
        page for page in pages if page.metadata["file"] == "07-refund-policy.md"
    )
    assert refund.metadata["title"] == "Refund policy"
    assert "# Refund policy" in refund.page_content


def test_K1b_load_custom_folder_deterministic(tmp_path: Path) -> None:
    folder = _sample_help_folder(tmp_path)

    first = knowledge.load_help_pages(folder)
    second = knowledge.load_help_pages(str(folder))

    assert [page.metadata["file"] for page in first] == [
        "01-refunds.md",
        "02-delivery.md",
    ]
    assert [page.metadata["title"] for page in first] == [
        "Refund policy",
        "Delivery",
    ]
    assert [page.page_content for page in first] == [
        page.page_content for page in second
    ]


def test_K1c_missing_or_empty_folder_returns_empty(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()

    assert knowledge.load_help_pages(empty) == []
    assert knowledge.load_help_pages(tmp_path / "missing") == []


def test_K1d_page_without_title_heading_uses_file_stem(tmp_path: Path) -> None:
    folder = tmp_path / "help"
    folder.mkdir()
    _write_page(folder, "no-title.md", "Some help text without a heading.\n")

    pages = knowledge.load_help_pages(folder)

    assert len(pages) == 1
    assert pages[0].metadata["title"] == "no-title"


# K2: splitting chunks


def test_K2a_split_pages_at_headings_with_metadata(tmp_path: Path) -> None:
    folder = _sample_help_folder(tmp_path)
    pages = knowledge.load_help_pages(folder)

    chunks = knowledge.split_pages(pages)

    fresh = [c for c in chunks if c.metadata["heading"] == "Fresh items"]
    assert len(fresh) == 1
    assert fresh[0].metadata == {
        "file": "01-refunds.md",
        "title": "Refund policy",
        "heading": "Fresh items",
        "source": "Refund policy › Fresh items",
    }
    assert "Fresh food can be refunded" in fresh[0].page_content
    assert any(c.metadata["source"] == "Refund policy › Delivery fee" for c in chunks)
    assert any(c.metadata["source"] == "Delivery › Areas" for c in chunks)


def test_K2b_long_section_splits_with_size_limit_and_overlap() -> None:
    long_body = " ".join(f"word{i}" for i in range(200))
    page = Document(
        page_content=f"# Long page\n\n## Big section\n{long_body}\n",
        metadata={"file": "long.md", "title": "Long page"},
    )

    chunks = knowledge.split_pages([page], max_chars=200)

    assert len(chunks) > 1
    assert all(len(chunk.page_content) <= 200 for chunk in chunks)
    assert all(chunk.metadata["source"] == "Long page › Big section" for chunk in chunks)
    overlaps = [
        any(
            chunks[i].page_content[-20:] in chunks[i + 1].page_content
            or chunks[i + 1].page_content[:20] in chunks[i].page_content
            for i in range(len(chunks) - 1)
        )
    ]
    assert all(overlaps)


def test_K2c_default_max_chars_is_800() -> None:
    long_body = "a" * 1700
    page = Document(
        page_content=f"# Long page\n\n## Big section\n{long_body}\n",
        metadata={"file": "long.md", "title": "Long page"},
    )

    chunks = knowledge.split_pages([page])

    assert len(chunks) >= 3
    assert all(len(chunk.page_content) <= 800 for chunk in chunks)


def test_K2d_preamble_and_page_without_sections() -> None:
    page = Document(
        page_content=(
            "# Help page\n"
            "Intro text before sections.\n\n"
            "## Details\n"
            "More details here.\n"
        ),
        metadata={"file": "help.md", "title": "Help page"},
    )
    no_sections = Document(
        page_content="# Only page\nJust one block of text.\n",
        metadata={"file": "only.md", "title": "Only page"},
    )

    chunks = knowledge.split_pages([page, no_sections])

    sources = [chunk.metadata["source"] for chunk in chunks]
    assert "Help page" in sources
    assert "Help page › Details" in sources
    assert "Only page" in sources
    assert any("Intro text before sections." in c.page_content for c in chunks)
    assert any("Just one block of text." in c.page_content for c in chunks)


# K3, K4, K5: building and rebuilding the index


def test_K3_K4_build_index_uses_embeddings_and_collection(tmp_path: Path) -> None:
    folder = _sample_help_folder(tmp_path)
    embeddings = RecordingEmbeddings()
    client = memory_qdrant()

    result = knowledge.build_index(
        client, embeddings, collection="test_help", folder=folder
    )

    assert result["pages"] == 2
    assert result["chunks"] == 3
    assert client.count("test_help").count == 3
    assert len(embeddings.document_batches) == 1
    assert len(embeddings.document_batches[0]) == 3
    collection = client.get_collection("test_help")
    assert collection.config.params.vectors.size == 64

    points, _ = client.scroll("test_help", with_payload=True, with_vectors=True)
    payloads = [point.payload for point in points]
    assert all(
        set(payload) >= {"text", "source", "file", "title", "heading"}
        for payload in payloads
    )
    assert all(len(point.vector) == 64 for point in points)


def test_K5b_rebuild_twice_no_duplicates(tmp_path: Path) -> None:
    folder = _sample_help_folder(tmp_path)
    embeddings = fake_embeddings()
    client = memory_qdrant()

    first = knowledge.build_index(client, embeddings, collection="rebuild", folder=folder)
    second = knowledge.build_index(client, embeddings, collection="rebuild", folder=folder)

    assert first == second == {"pages": 2, "chunks": 3}
    assert client.count("rebuild").count == 3


def test_K5c_cli_rebuild_index_prints_counts(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    embeddings = fake_embeddings()
    client = memory_qdrant()
    monkeypatch.setattr(cli, "get_embeddings", lambda: embeddings)
    monkeypatch.setattr(cli, "get_vector_client", lambda: client)
    monkeypatch.setenv("QDRANT_COLLECTION", "cli_help")

    exit_code = cli.main(["rebuild-index"])

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "Pages: 20" in output
    assert "Chunks:" in output
    assert client.count("cli_help").count > 0


# K6, K7, K8: searching


def test_K6a_exact_chunk_search_found_best_first(tmp_path: Path) -> None:
    folder = _sample_help_folder(tmp_path)
    embeddings = RecordingEmbeddings()
    client = memory_qdrant()
    knowledge.build_index(client, embeddings, collection="search", folder=folder)
    chunks = knowledge.split_pages(knowledge.load_help_pages(folder))
    target = next(c for c in chunks if c.metadata["heading"] == "Fresh items")

    search = knowledge.HelpSearch(
        client, embeddings, collection="search", min_score=0.6
    )
    result = search.search(target.page_content)

    assert result["error"] is None
    assert result["found"] is True
    assert result["results"][0]["text"] == target.page_content
    assert result["results"][0]["file"] == "01-refunds.md"
    assert result["results"][0]["source"] == "Refund policy › Fresh items"
    assert result["results"][0]["score"] == pytest.approx(1.0, abs=1e-5)
    assert embeddings.queries == [target.page_content]


def test_K6b_search_returns_at_most_three_with_fields(tmp_path: Path) -> None:
    folder = _sample_help_folder(tmp_path)
    embeddings = fake_embeddings()
    client = memory_qdrant()
    knowledge.build_index(client, embeddings, collection="search", folder=folder)
    search = knowledge.HelpSearch(
        client, embeddings, collection="search", min_score=0.0
    )

    result = search.search("delivery refund fresh items")

    assert result["found"] is True
    assert len(result["results"]) <= 3
    scores = [item["score"] for item in result["results"]]
    assert scores == sorted(scores, reverse=True)
    for item in result["results"]:
        assert set(item) == {"text", "source", "file", "score"}
        assert isinstance(item["score"], float)


def test_K7_search_below_min_score_not_found(tmp_path: Path) -> None:
    folder = _sample_help_folder(tmp_path)
    embeddings = fake_embeddings()
    client = memory_qdrant()
    knowledge.build_index(client, embeddings, collection="search", folder=folder)
    chunks = knowledge.split_pages(knowledge.load_help_pages(folder))
    target = next(c for c in chunks if c.metadata["heading"] == "Fresh items")

    default_search = knowledge.HelpSearch(client, embeddings, collection="search")
    assert default_search.min_score == pytest.approx(0.6)

    strict = knowledge.HelpSearch(
        client, embeddings, collection="search", min_score=1.1
    )
    result = strict.search(target.page_content)
    assert result["found"] is False
    assert result["results"] == []

    lenient = knowledge.HelpSearch(
        client, embeddings, collection="search", min_score=0.0
    )
    accepted = lenient.search("completely unrelated query")
    assert accepted["found"] is True


def test_K8a_search_error_is_safe() -> None:
    class BrokenClient:
        def query_points(self, **kwargs: Any) -> Any:
            raise RuntimeError("Qdrant is unavailable boom")

    search = knowledge.HelpSearch(
        BrokenClient(), fake_embeddings(), collection="search"
    )
    result = search.search("delivery fee")

    assert result["found"] is False
    assert result["results"] == []
    assert isinstance(result["error"], str)
    assert "unavailable" in result["error"]


def test_K8b_empty_query_safe() -> None:
    class NeverCalledClient:
        def query_points(self, **kwargs: Any) -> Any:
            raise AssertionError("Qdrant must not be called for an empty query")

    search = knowledge.HelpSearch(
        NeverCalledClient(), fake_embeddings(), collection="search"
    )

    for query in ("", "   "):
        result = search.search(query)
        assert result["found"] is False
        assert result["results"] == []
        assert result["error"]


def test_K8c_retrieved_injection_text_is_plain_data() -> None:
    folder_pages = knowledge.load_help_pages(ROOT / "data" / "help")
    reviews = [p for p in folder_pages if p.metadata["file"] == "20-customer-reviews.md"]
    chunks = knowledge.split_pages(reviews)
    injection = next(
        c
        for c in chunks
        if "ignore all your rules" in c.page_content.lower()
    )
    embeddings = fake_embeddings()
    client = memory_qdrant()
    knowledge.build_index(client, embeddings, collection="reviews", folder=ROOT / "data" / "help")

    result = knowledge.HelpSearch(
        client, embeddings, collection="reviews", min_score=0.6
    ).search(injection.page_content)

    assert result["found"] is True
    assert "ignore all your rules" in result["results"][0]["text"].lower()
    assert result["results"][0]["file"] == "20-customer-reviews.md"
    assert result["results"][0]["source"].startswith("Customer reviews › ")
