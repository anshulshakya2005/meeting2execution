# Meeting2Execution Evaluation Report

- Dataset: `eval/dataset.json` (2 meetings, 6 duplicate pairs)
- Mode: `offline-embeddings`

## Duplicate Detection

| Metric | Value |
| :--- | ---: |
| Threshold (cosine) | `0.72` |
| Precision | `1.0` |
| Recall | `1.0` |
| **F1 Score** | **`1.0`** |
| TP / FP / FN / TN | `3 / 0 / 0 / 3` |

## Ambiguity Detection (Deterministic Baseline)

| Metric | Value |
| :--- | ---: |
| Precision | `0.6667` |
| Recall | `1.0` |
| **F1 Score** | **`0.8`** |

## Latency

| Stage | Avg (ms) | P50 (ms) | P95 (ms) |
| :--- | ---: | ---: | ---: |
| Embedding (`fastembed`, 384d) | `48.71` | `52.81` | `60.81` |

## Pairwise Duplicate Scores

- **PASS** (`sim=0.8916`, gold=`True`, pred=`True`): "Implement Google OAuth backend callback API and persist sessions" vs "Build Google OAuth backend callback API to handle sign-in"
- **PASS** (`sim=0.828`, gold=`True`, pred=`True`): "Set up PostgreSQL schema for user profiles and billing" vs "Create PostgreSQL database tables for users and subscriptions"
- **PASS** (`sim=0.5472`, gold=`False`, pred=`False`): "Implement Google OAuth backend callback API" vs "Create login page UI and account settings screen"
- **PASS** (`sim=0.6498`, gold=`False`, pred=`False`): "Build Stripe subscription billing webhook handler" vs "Write end-to-end integration tests for checkout"
- **PASS** (`sim=0.7206`, gold=`True`, pred=`True`): "Enforce rate limiting on public authentication endpoints" vs "Add request throttling to login and billing APIs"
- **PASS** (`sim=0.5866`, gold=`False`, pred=`False`): "Deploy backend API to Render" vs "Prepare architecture diagram and README"
