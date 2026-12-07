# Evaluation Report

- Dataset: `data\documents\test_questions_all.md` (44 examples)
- Embedding backend: `hashing`
- Reranking backend: `lexical`
- Retrieval accuracy (Hit@5): **100.0%**
- Retrieval accuracy (Hit@1, top result is correct): **88.6%**
- Answer accuracy: **100.0%**
- Access-control tests are reported separately by `pytest`.

| Case | Team | Retrieval | Answer |
|---|---|---:|---:|
| question-1 | hr | pass | pass |
| question-2 | hr | pass | pass |
| question-3 | hr | pass | pass |
| question-4 | hr | pass | pass |
| question-5 | hr | pass | pass |
| question-6 | finance | pass | pass |
| question-7 | finance | pass | pass |
| question-8 | finance | pass | pass |
| question-9 | finance | pass | pass |
| question-10 | finance | pass | pass |
| question-11 | general | pass | pass |
| question-12 | general | pass | pass |
| question-13 | general | pass | pass |
| question-14 | general | pass | pass |
| question-15 | general | pass | pass |
| question-16 | general | pass | pass |
| question-17 | general | pass | pass |
| question-18 | general | pass | pass |
| question-19 | general | pass | pass |
| question-20 | general | pass | pass |
| question-21 | general | pass | pass |
| question-22 | general | pass | pass |
| question-23 | general | pass | pass |
| question-24 | general | pass | pass |
| question-25 | general | pass | pass |
| question-26 | general | pass | pass |
| question-27 | general | pass | pass |
| question-28 | general | pass | pass |
| question-29 | general | pass | pass |
| question-30 | general | pass | pass |
| question-31 | general | pass | pass |
| question-32 | general | pass | pass |
| question-33 | general | pass | pass |
| question-34 | general | pass | pass |
| question-35 | general | pass | pass |
| question-36 | general | pass | pass |
| question-37 | general | pass | pass |
| question-38 | general | pass | pass |
| question-39 | general | pass | pass |
| question-40 | finance | pass | pass |
| question-41 | general | pass | pass |
| question-42 | general | pass | pass |
| question-43 | hr | pass | pass |
| question-44 | general | pass | pass |

Answer accuracy requires the expected outcome, expected terms, and expected citation.
Refusal cases count as retrieval hits when the relevance gate rejects every result.
