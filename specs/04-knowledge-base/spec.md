# Spec: Knowledge base (RAG)

- Feature: 04 Knowledge base
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket customers need accurate answers from the help-center pages in `data/help/`. The help center must be loaded, split into searchable chunks with source information, embedded with the configured embedding model, stored in Qdrant, and searched by meaning with a score cutoff. This is the only source for customer help answers in Phase 2, so weak or failed searches must say so clearly instead of returning unreliable content.

## 2. User stories
- As a customer, I want help answers to come from the official QuickBasket help pages, so that I get accurate store information.
- As a support agent, I want every retrieved chunk to show its page file, page title and section heading, so that I can trust and cite the answer source.
- As a store operator, I want the help index to be rebuildable at any time without duplicates, so that the knowledge base can be refreshed safely.
- As a store operator, I want the search to reject weak matches below the configured cutoff, so that the assistant does not invent answers from unrelated content.
- As a store operator, I want the help center to work with either a local Qdrant folder or Qdrant Cloud, so that development and production use the same code.
- As a developer, I want to run the knowledge-base rebuild and check commands without exposing secrets, so that setup is safe and repeatable.

## 3. Rules
- K1: The Markdown help pages under `data/help/` are the only source for help answers. Each page has a title heading and sections; loading returns one document per `.md` file with its page file name and page title.
- K2: Pages are split into chunks at `## ` section headings. Long sections are split again into chunks of at most 800 characters with a small overlap. Every chunk keeps its page file, page title, section heading and a combined source label in the form `Title › Heading`.
- K3: Every chunk is embedded with the embedding model named in the settings, and searches use the same model. The embedding dimension comes from the configured embedding model/dimension, without setting `task_type`.
- K4: Chunks and their embeddings are stored in the Qdrant collection named in the settings. When a Qdrant Cloud URL is configured the cloud client is used; otherwise the local folder configured in the settings is used.
- K5: A rebuild deletes the existing collection if present, creates it again with the embedding size, and stores every chunk. It returns and prints the number of pages and chunks. Running the rebuild twice produces the same numbers with no duplicates.
- K6: Searching the help center returns at most the 3 best chunks, best first. Each result contains its text, source, file and numeric score.
- K7: When even the best matching chunk scores below the configured cutoff, the search reports not found and returns no results.
- K8: If Qdrant or another dependency is unavailable or fails, search reports a clear error and never crashes. Invalid or missing documents and empty search queries are handled safely without crashing.

## 4. Acceptance criteria
- K1-a: Given the supplied `data/help/` folder, when pages are loaded, then there is one LangChain `Document` per `.md` file with metadata `file` such as `07-refund-policy.md` and `title` taken from the `# ` heading.
- K1-b: Given a temporary folder with Markdown pages, when pages are loaded, then page order is deterministic and each page keeps its own file and title.
- K1-c: Given a missing or empty folder, when pages are loaded, then an empty list is returned without an error.
- K2-a: Given a page with several `## ` headings, when it is split, then each section becomes a chunk with metadata `file`, `title`, `heading` and `source` equal to `Title › Heading`.
- K2-b: Given a section longer than `max_chars`, when it is split, then every chunk is at most `max_chars` characters and consecutive chunks share a small overlap.
- K2-c: Given the default `max_chars`, when `split_pages` is called, then the default is 800 characters.
- K3-a: Given fake embeddings and an in-memory Qdrant client, when the index is built, then the collection vector size equals the embedding size and stored vectors match the embedding model.
- K3-b: Given a search query, when search runs, then the query is embedded with the same embeddings object passed to `HelpSearch`.
- K4-a: Given the configured collection name, when the index is built, then the points are stored in that collection.
- K4-b: Given the supplied configuration functions, when local Qdrant is configured the local path is used, and when a cloud URL is configured the cloud URL and API key are used (covered by the Phase 2 setup tests).
- K5-a: Given a help folder and index, when `build_index` runs, then it returns `{"pages": int, "chunks": int}` matching the loaded pages and chunks.
- K5-b: Given an existing collection, when `build_index` runs twice with the same folder, then the page and chunk counts are the same and the collection contains no duplicate points.
- K5-c: Given the CLI rebuild command, when it succeeds, then it prints the number of pages and chunks.
- K6-a: Given an indexed help center and a query matching a chunk exactly, when searched, then `found` is True and the matching chunk is the best result with a score near 1.
- K6-b: Given a search with several matching chunks, when results are returned, then at most 3 results are present, sorted from highest to lowest score, and each has `text`, `source`, `file` and `score`.
- K7-a: Given a query whose best match is below `min_score`, when searched, then `found` is False and `results` is empty.
- K7-b: Given a configurable `min_score` or default 0.6, when searching at the boundary, then the cutoff uses the configured value.
- K8-a: Given a Qdrant client that raises an exception during search, when `HelpSearch.search` is called, then it returns `found` False with an empty results list and a clear `error`, without raising.
- K8-b: Given an empty or whitespace-only query, when searched, then it returns `found` False with a clear `error` and does not crash.
- K8-c: Given content containing prompt-injection text, when indexed and returned by search, then it is returned as ordinary untrusted text data with its source metadata and is never executed as an instruction.

## 5. Edge cases
- A help page with no `## ` headings is treated as one section using the page title as its heading.
- Text before the first `## ` heading, excluding the page title line, is kept as a section using the page title as its heading.
- A Markdown file with no `# ` heading falls back to the file stem as its title.
- Empty files or empty sections produce no chunks.
- A folder with no `.md` files returns zero pages and zero chunks; the collection is still created/reset safely.
- Long sections split at a whitespace boundary when practical, never exceed `max_chars`, and always make progress even with small values of `max_chars`.
- Missing or unreadable files are skipped safely rather than crashing the whole load.
- Scores below the cutoff mean not found; scores equal to or above the cutoff are accepted.
- Qdrant failures, including a missing collection, are reported as `found=False` with an `error` string.
- Returned help text is treated as untrusted data and never executed.

## 6. Not included
- Feature 5 customer agent, backend or tools.
- Feature 6 tickets, refunds or staff desk.
- Feature 7 web chat.
- Feature 8 guardrails and evaluation runner.
- FastEmbed implementation or backup embedding provider.
- Uploading or editing help pages from an interface.
- Hybrid search, reranking or streaming (bonus features).

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Which embedding provider should be implemented? | Google GenAI embeddings using the settings; FastEmbed is only a documented backup and is not implemented now. |
| Should `task_type` be set on embeddings? | No. LangChain handles page and query embedding roles. |
| What chunk overlap is required? | A small overlap is required; a small fraction of the chunk size (about 100 characters for 800) is sufficient. |
| What should the rebuild CLI print? | The number of pages and chunks. |
| Should search crash when Qdrant fails? | No. K8 requires a clear error and no crash. |

## 8. Change log
- v1 (2026-12-22): first version, written against K1 to K8.
