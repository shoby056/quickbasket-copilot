# Plan: Knowledge base (RAG)

- Spec: specs/04-knowledge-base/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Add a new `copilot/knowledge.py` module using LangChain `Document`s, the existing `get_embeddings()` and `get_vector_client()` configuration functions, and the installed Qdrant client. Keep all existing Phase 1 and Phase 2 setup code unchanged except adding the `rebuild-index` CLI command in `copilot/cli.py`. Tests use `fake_embeddings()` and `memory_qdrant()` from `tests/fakes.py` and temporary folders, so no network or credentials are required.

The implementation uses direct Qdrant client collection management rather than a separate vector-store abstraction. This gives full control over the collection reset, vector dimension from the actual embedding output, payload metadata, deterministic point IDs and error handling required by K2-K8.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| copilot/knowledge.py | New | Loads help pages, splits chunks, builds the Qdrant index, and provides `HelpSearch`. |
| copilot/cli.py | Changed | Adds the `rebuild-index` command using configured embeddings, vector client and collection name, printing page and chunk counts. |
| tests/test_knowledge.py | New | Offline tests for K1-K8 using fake embeddings, in-memory Qdrant and temporary help folders. |
| specs/04-knowledge-base/spec.md, plan.md, tasks.md | New | Feature 4 specification, plan and task list. |
| copilot/config.py | Unchanged | Reuses `get_embeddings()` and `get_vector_client()` from the completed foundation setup. |
| tests/fakes.py, tests/test_setup.py | Unchanged | Reuses `fake_embeddings()` and `memory_qdrant()`. |
| data/help/* | Unchanged | Read-only supplied help-center pages. |
| data/*, CLIENT-BRIEF*.md, TECH-REQUIREMENTS*.md, AGENTS.md | Unchanged | Read-only project contracts and data. |

## 3. Data
Each page is a LangChain `Document` with `page_content` equal to the Markdown file text and metadata:
```python
{
    "file": "07-refund-policy.md",
    "title": "Refund policy",
}
```

Each chunk is a LangChain `Document` with section text and metadata:
```python
{
    "file": "07-refund-policy.md",
    "title": "Refund policy",
    "heading": "How refunds are paid",
    "source": "Refund policy › How refunds are paid",
}
```

Qdrant payload per point:
```python
{
    "text": chunk.page_content,
    "source": chunk.metadata["source"],
    "file": chunk.metadata["file"],
    "title": chunk.metadata["title"],
    "heading": chunk.metadata["heading"],
}
```

Point IDs are sequential integers assigned from sorted pages and ordered chunks. Rebuilding deletes and recreates the collection first, so IDs and counts are deterministic and no duplicates remain.

## 4. Functions
| Function/class | Input | Output | Rules |
|---|---|---|---|
| `load_help_pages(folder="data/help")` | help folder path | List of one `Document` per `.md` file with `file` and `title` metadata; empty list for missing/empty folder | K1, K8 |
| `split_pages(pages, max_chars=800)` | page documents and chunk size | Chunk documents split at `## ` headings, then size-limited with overlap; metadata `file`, `title`, `heading`, `source` | K2 |
| `_split_text(text, max_chars)` | section text and size | List of chunks each at most `max_chars` with small overlap | K2 |
| `build_index(client, embeddings, collection="quickbasket_help", folder="data/help")` | Qdrant client, embeddings, collection name, folder | Deletes existing collection, creates it with actual embedding size, upserts all chunk points; returns `{"pages": int, "chunks": int}` | K3, K4, K5 |
| `HelpSearch(client, embeddings, collection="quickbasket_help", min_score=0.6)` | Qdrant client, embeddings, collection, cutoff | Search object with `search(query)` | K6, K7, K8 |
| `HelpSearch.search(query)` | query text | `{"found": bool, "results": [{"text", "source", "file", "score"}], "error": str or None}` with at most 3 results best first; cutoff and error handling | K6, K7, K8 |
| `run_rebuild_index()` in `copilot/cli.py` | environment settings | Runs `build_index` with `get_vector_client()`, `get_embeddings()` and `QDRANT_COLLECTION` (default `quickbasket_help`); prints pages and chunks; safely reports errors | K5 |

## 5. Screens
CLI rebuild output:
```
Pages: 20
Chunks: 50
```
On failure, a clear error is printed to stderr and the command exits with code 1 without exposing API keys.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_K1a_load_supplied_help_pages` | K1-a | tests/test_knowledge.py |
| `test_K1b_load_custom_folder_deterministic` | K1-b | tests/test_knowledge.py |
| `test_K1c_missing_or_empty_folder_returns_empty` | K1-c | tests/test_knowledge.py |
| `test_K2a_split_pages_at_headings_with_metadata` | K2-a | tests/test_knowledge.py |
| `test_K2b_long_section_splits_with_size_limit_and_overlap` | K2-b, K2-c | tests/test_knowledge.py |
| `test_K2c_preamble_and_no_heading_fallbacks` | edge cases | tests/test_knowledge.py |
| `test_K3_K4_build_index_uses_embeddings_and_collection` | K3-a, K3-b, K4-a | tests/test_knowledge.py |
| `test_K5a_build_index_returns_counts` | K5-a | tests/test_knowledge.py |
| `test_K5b_rebuild_twice_no_duplicates` | K5-b | tests/test_knowledge.py |
| `test_K5c_cli_rebuild_index_prints_counts` | K5-c | tests/test_knowledge.py |
| `test_K6a_exact_chunk_search_found_best_first` | K6-a | tests/test_knowledge.py |
| `test_K6b_search_returns_at_most_three_with_fields` | K6-b | tests/test_knowledge.py |
| `test_K7_search_below_min_score_not_found` | K7-a, K7-b | tests/test_knowledge.py |
| `test_K8a_search_error_is_safe` | K8-a | tests/test_knowledge.py |
| `test_K8b_empty_query_safe` | K8-b | tests/test_knowledge.py |
| `test_K8c_retrieved_injection_text_is_plain_data` | K8-c | tests/test_knowledge.py |

## 7. Risks
- Splitting long sections can create infinite loops if overlap is not smaller than chunk size; clamp overlap and ensure progress.
- Fake embeddings are size 64 while production default is 768, so collection size must come from actual embedding vectors, not the environment setting.
- Qdrant search may return scores in any order or include points just below the cutoff; sort explicitly and apply the cutoff to the best score.
- Error messages could expose secrets; redact configured API key values before returning or printing errors.
- Retrieved help text may contain prompt-injection content; keep it as plain data in search results with metadata and never execute it.
- Local Qdrant data and runtime files must never be committed.
