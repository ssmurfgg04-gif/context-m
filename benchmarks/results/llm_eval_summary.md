# LLM-judge evaluation

_backend: `gemini` — generated 2026-12-30 04:18 UTC_

### OOD judge cross-check

- items scored: **240/240**
- LLM judge mean: **0.2229** vs det judge mean: **0.3354**
- exact agreement: **82.1%**, within 0.5: **87.1%**
- judge model(s): `['gemini:gemini-3.5-flash-lite']`
- LLM judge mean 0.223 vs deterministic judge mean 0.335; exact agreement 82.1%. Two independent graders — the offline judge is not silently inflating scores (it grades higher here)
- protocol: BEAM-style context-sufficiency rubric replicated with the recorded judge model(s); canonical BEAM uses gpt-5 — numbers are NOT directly comparable across judge models.

### Real-GitHub track — μ=0 extractor vs LLM reference extractor

- threads: **5**, comments: **150**
- μ=0: **25 facts**, 2.26 ms/comment, $0.0 cost
- LLM reference: **0 facts**, 1031.58 ms/comment, 0 tokens, model `None`
- recall vs LLM reference: **0.0**
- precision vs LLM reference: **0.0**

### Real-GitHub track — retrieval graded by the LLM judge

- questions: **0**
- overall: **None**
- answerable: **None** | abstention: **None**
- judge model(s): `[]`
