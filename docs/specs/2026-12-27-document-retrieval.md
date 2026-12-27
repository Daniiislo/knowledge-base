# Document retrieval for larger collections

Status: proposed and deferred. The owner asked for this design on 2026-12-27, for use when a project has many specifications. Nothing here is approved for implementation. [Vietnamese companion](2026-12-27-document-retrieval.vi.md).

This spec follows the [product architecture](../PRODUCT_DESIGN.md) and the [storage and access decision](../decisions/2026-12-16-kb-build-storage-and-access.md). Both keep vector search optional and ask for a local search helper before new infrastructure.

## Problem and end-user capability

With a few documents, a builder reads the relevant section directly. With many documents, the builder must first find that section, and may miss an exception that sits in another file. A reader may also use words that no reviewed page contains.

**End-user capability:** a maintainer asks for the passages about one capability across all approved documents and gets a short, located list, including passages that use different words. A reader whose question has no reviewed answer can see matching passages, clearly marked as unreviewed.

## Role in the product

- Retrieval finds passages to read. It never decides what is true and never creates a claim.
- Reviewed knowledge pages answer questions first. A passage is shown only when they do not cover the question.
- A result is a document locator, such as `rules#H12P3`, so a claim cites it in the usual way.
- A list of results is not proof of completeness. The builder still reads the whole section around a result.

## When to start

Start a stage only when its trigger is observed and recorded. Agree on the exact numbers before measuring.

| Stage | Trigger | Adds |
| --- | --- | --- |
| 0. Today | A few documents | Section headings, requirement codes and word search |
| 1. Document register | Two versions of one document exist, or a claim cites a replaced document | Which document is current |
| 2. Keyword index | More than about 20 documents, or builders miss passages that contain the searched words | Ranked local full-text search |
| 3. Meaning-based search | Stage 2 still misses passages because of different wording, measured on the question set | Embeddings combined with keywords |

## Stage 1: document register

Record for each document its title, version, effective date, owner, state (`draft`, `current`, `replaced`) and the document that replaces it. Search uses current documents by default and says when a result comes from another state. The register does not guess: a missing date or state stays unknown.

## Stage 2: keyword index

- Build a local index with SQLite full-text search, which ships with Python. A quick check found `hủy gói` from the query `huy goi`, because the tokenizer can ignore Vietnamese diacritics.
- Index the existing blocks, one row per paragraph or table row. Do not cut text by length.
- Store the heading path, document version and requirement codes beside the text. An exact code match ranks first.
- Expand a query with the capability's approved vocabulary, such as a synonym that the maintainer added.
- Return the result with its neighbors, because an exception often follows its rule.
- The index is private, can be rebuilt, and records the hashes of the documents it was built from. A stale index is refused.

## Stage 3: meaning-based search

- Combine keyword and embedding ranks. Never replace keyword search, because embeddings confuse similar codes such as `NB-05` and `NB-06`.
- Embed a block together with its document title and heading path, so a short table row keeps its context.
- Prefer a model that runs locally. Sending text to an external embedding service is a data transfer and needs separate owner approval for that data and destination.
- Record the model and its version. A model change rebuilds the index.
- Start with a local file. A shared vector service needs its own decision.

## Unreviewed passages for readers

This part is optional and off by default. When reviewed pages do not cover a question, `ask` may quote located passages under the label "Not reviewed". It must state the document version and must not combine passages into a rule. Published knowledge for readers without document access never includes passages.

## Measurement

Prepare at least 30 questions before building stage 2, each with the locators that a correct answer needs. Include different wording, requirement codes, exceptions in another file, replaced documents and questions without an answer.

- **Recall:** the share of needed locators among the first 10 results. This is the main number, because a missed exception causes a wrong rule.
- **Noise:** the share of results that no answer needs.
- **No answer:** how often the search returns nothing useful and says so.
- **Cost:** build time, query time and tokens read.

Compare each stage with the one before it on the same questions and documents. Keep the simpler stage when the gain is small.

## Alternatives not chosen

| Option | Reason |
| --- | --- |
| Embeddings first | Weak on codes and names, needs a model, and hides why a result was found. |
| Fixed-size chunks | Separates a rule from its exception and breaks locators. |
| A graph generated by a language model | Produces unreviewed relations that look like facts. |
| Answering directly from retrieved passages | Skips review and cannot show that a source is outdated or contradicted by code. |

## Out of scope

Connectors to document systems, a shared search service, scheduled indexing, images and scanned files, and access control beyond the approved local folder.

## Open decisions for the owner

1. The number of documents that starts stage 2, and the recall that starts stage 3.
2. Whether readers may see unreviewed passages at all.
3. Which embedding model and environment are approved, if stage 3 starts.
