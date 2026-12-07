# Evaluation Report

- Dataset: `eval\heldout.json` (23 examples)
- Embedding backend: `hashing`
- Reranking backend: `lexical`
- Retrieval accuracy (Hit@5): **100.0%**
- Retrieval accuracy (Hit@1, top result is correct): **82.6%**
- Answer accuracy: **82.6%**
- Access-control tests are reported separately by `pytest`.

| Case | Team | Retrieval | Answer |
|---|---|---:|---:|
| h-01 | general | pass | pass |
| h-02 | general | pass | pass |
| h-03 | general | pass | fail |
| h-04 | general | pass | pass |
| h-05 | general | pass | pass |
| h-06 | general | pass | pass |
| h-07 | general | pass | pass |
| h-08 | general | pass | fail |
| h-09 | hr | pass | pass |
| h-10 | hr | pass | pass |
| h-11 | hr | pass | pass |
| h-12 | hr | pass | fail |
| h-13 | finance | pass | fail |
| h-14 | finance | pass | pass |
| h-15 | finance | pass | pass |
| h-16 | finance | pass | pass |
| h-17 | finance | pass | pass |
| h-18 | general | pass | pass |
| h-19 | general | pass | pass |
| h-20 | finance | pass | pass |
| h-21 | hr | pass | pass |
| h-22 | general | pass | pass |
| h-23 | general | pass | pass |

Answer accuracy requires the expected outcome, expected terms, and expected citation.
Refusal cases count as retrieval hits when the relevance gate rejects every result.
