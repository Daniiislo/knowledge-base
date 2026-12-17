# Markdown navigation verification

Approved UTF-8 .md only, capped at 256 KiB. The adapter records simple top-level ATX headings and supported inline relative links. Verified simple GitHub-style fragments are optional; duplicate, complex or uncontrolled heading scopes do not supply anchor facts. Plain Unicode heading text is retained, without guessing its renderer-specific fragment. It is not document ingestion, delivery of text, HTML rendering, or a semantic analysis pass. No links are followed externally.

## Evidence

- The six-file synthetic input (five Markdown, one C#) yields 14 nodes, seven exact Markdown links and eight contains edges. Focused coverage checks BOM/CRLF byte locations, multi-line code runs, code fences, HTML/raw closers, images with nested labels, path scope and ambiguous fragments.
- Graphify 0.9.130 in code-only mode on the identical six files explicitly skips the five documents and emits two code nodes and one contains edge. No LLM semantic extraction was run. The Markdown link comparison is about this operating mode; it is not a claim about Graphify document ingestion or semantic capabilities.
- The real project README line 7 at byte columns 15, 50 and 87 links to Installation (heading at 17:4), Product Design and Roadmap. The README title starts at 1:3. ROADMAP.md line 3 at byte columns 18, 65 and 134 links to Product Design, the approved architecture decision, and the Vietnamese companion. Only the five explicitly allowed real documents were read.
- Earlier Git CI/Bash output is byte-for-byte identical to the 63a4f41 base (whole-file SHA-256 23b5627a2a7e01e4b1a82629bef37e7324fe2fcb2a0b181f7d808d99b5d4b58a).

- Final full regression: 134/134 in 53.971 s, including six focused Markdown tests. Independent review passed 15 held-out checks. The five allowed real docs yielded 28 heading nodes and eight links; six specific links and two positioned headings matched exact expectations. Repeated builds were byte-identical with no skips or diagnostics.
