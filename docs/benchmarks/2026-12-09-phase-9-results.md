# Phase 9 · Intelligent memory and context optimization

Phase 8.1 was validated on all three Python versions and committed locally as `6fb4d89d127b9f37864021dd931784e060a0ad67`.

The initial suite passed 162/162 on Python 3.14.6, 3.13.1, and 3.12.8. Commit validation exposed an intermittent retention bug when a new checkpoint's random ID sorted ahead of other IDs from the same second. Cleanup now reserves a slot for the active checkpoint and enforces the cap. With the deterministic regression added, all three interpreters passed 163/163. Coverage also includes optional backend failure and scope, compact budgets, instruction rollback, the legacy launcher format, provenance, identity, and supersession.

## Retrieval

Normal recall requires exact digit-bearing and punctuated identifiers even in partial matches. After an active lexical miss and the existing superseded-note lookup, recall can issue one more FTS query for two to six terms. A candidate must satisfy every term using literal evidence, controlled workflow synonyms, or one supported Turkish suffix or English one-edit typo match. At least one term must match literally. The candidate cap is 50, and Owlog revalidates results against confirmed Markdown. Existing `--strict` and observed-note opt-in still work. Ordinary recall keeps the existing ordering when it finds evidence.

The original three failures remain. The paraphrase and synonym queries lack enough literal evidence in the expected decision. The bare `index` query has a literal match in a different active decision, while the expected note contains no literal `index`. The holdout returns both well-supported results for a genuinely ambiguous query and one when the user supplies a qualifier.

| Holdout language pair | Before | After | Difference | Method |
| --- | ---: | ---: | ---: | --- |
| English notes / English queries | 4/8 | 8/8 | +4 | Exact, synonym, paraphrase, typo, wrong ID, unknown subject, ambiguous and refined queries |
| Turkish notes / Turkish queries | 1/2 | 2/2 | +1 | Exact and inflected Turkish terms |
| English note / Turkish query | 0/1 | 0/1 | 0 | Turkish paraphrase without shared keywords |
| Turkish note / English query | 0/1 | 0/1 | 0 | English paraphrase without shared keywords |
| Mixed Turkish and English | 0/1 | 1/1 | +1 | Turkish possessive suffix plus exact technical identifier |

The Turkish gain is lexical. Accent and suffix handling are deliberately limited. Translation in both directions remains unverified and both tested cross-language cases miss.

## Before and after

Both runs used the same Phase 8 harness on macOS arm64 with Python 3.14.6, `--scale 10 --scale 100 --scale 1000 --lifecycle-samples 7`. The Phase 8.1 archive received only the new benchmark instrumentation so both arms ran identical holdouts. The original retrieval scenario uses seven primary-project notes plus a foreign fixture. The new holdout uses 11 notes and 13 queries, with expected record IDs and fact markers fixed before running either arm. Both runs removed their temporary fixtures, reported zero monitored network calls, and left T1–T8 unrun.

| Metric | Before | After | Difference | Method |
| --- | ---: | ---: | ---: | --- |
| Original retrieval | 11/14 | 11/14 | 0 | Preserved rubric. Required markers 9/12 and relevant records 10/11 in both arms |
| Holdout retrieval | 5/13 | 11/13 | +6 | Exact expected IDs, including empty cases |
| Holdout relevant records / returned | 5/6 | 10/10 | +16.7 pp | Candidate IDs against expected IDs |
| Holdout missing required markers | 7/12 | 2/12 | −5 | Exact marker checks in stdout |
| Holdout false positives | 1 | 0 | −1 | A superficially similar but incorrect identifier |
| Total holdout recall output | 3,330 chars | 3,922 chars | +592 | 13 recall operations each. Additional output carries recovered facts |
| Targeted recall / handoff | 374 / 595 chars | 374 / 595 chars | 0 | Original fixtures, one call each |
| Latest checkpoint, full to compact | 1,528 chars | 433 chars | −1,095 | Same fixture, one read. ID, next action, fact marker and caller provenance retained |
| Receipt plus latest | 1,552 chars | 457 chars | −1,095 | Same fixture, two calls with the existing 24-character receipt |
| Help pair to command guide | 3,231 chars | 576 chars | −2,655 | Two help calls versus one guide. Full help remains 3,231 chars |
| Two managed instruction regions | 2,358 chars | 792 chars | −1,566 | Actual checkout regions. The archive launcher differed by one character per copy |
| Fixed regions plus one optional guide | 2,358 chars | 1,368 chars | −990 | Conservative comparison. After includes one extra call and its complete output |
| Cold CLI startup median | 71.291 ms | 72.887 ms | +1.596 ms | 30 alternating fresh launches per version |
| Recall at 10 / 100 / 1,000 notes | 0.571 / 0.567 / 0.755 ms | 0.612 / 0.600 / 0.790 ms | +0.041 / +0.033 / +0.035 ms | One timed lookup at each size per run |
| Index at 10 / 100 / 1,000 notes | 32,768 / 77,824 / 454,656 B | 32,768 / 77,824 / 454,656 B | 0 | SQLite file sizes |
| Harness parent peak RSS | 41,484,288 B | 39,878,656 B | −1,605,632 B | macOS `ru_maxrss`. Child-process peaks excluded |
| Full harness wall time | 38.498 s | 43.274 s | +4.776 s | One run per arm. Includes fixture writes and lifecycle simulations |

The guides and compact views are opt-in. Routine use adds no commands to the instruction load. Reported context totals include instruction text and command output. Provider message framing, actual token counts, and cache effects are unknown. A follow-up read for omitted checkpoint details adds its own cost. Grok's read-only inspection saw both 397-byte files, including trailing newlines, and six hooks in the trusted project. This verifies discovery and leaves live execution and provider deduplication unmeasured.

## Optional offline pilot for Apple Silicon M3

Model artifact size is a storage figure. Runtime RSS includes weights, tokenization, activations, and allocator overhead. Phase 9 measured none of the models on this machine. The latency and memory tradeoffs below guide an offline pilot.

| Model | Package and terms | Turkish and M3 tradeoff |
| --- | --- | --- |
| Multilingual E5-small | MIT. 384 dimensions, 512 input tokens, 470 MB official FP32 ONNX graph | Retrieval-trained with multilingual and parallel data. Best initial balance of package size, a published ONNX export, and relevance to bilingual notes. Turkish quality and M3 RSS and latency need measurement. [Model card](https://huggingface.co/intfloat/multilingual-e5-small) · [ONNX files](https://huggingface.co/intfloat/multilingual-e5-small/tree/main/onnx) |
| Paraphrase multilingual MiniLM L12 | Apache 2.0. 50-language model with a 471 MB FP32 artifact and ONNX variants | Useful sentence-similarity control at similar FP32 footprint. Compare Turkish retrieval against E5 before choosing it. [Model card](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) · [ONNX files](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/main/onnx) |
| BGE-M3 | MIT. Over 100 languages, 1,024 dimensions, 8,192 input tokens, roughly 2.27 GB FP32 weights | Longer documents and sparse or multi-vector modes add size and runtime complexity. Keep it as a quality comparison if smaller models miss. The BGE small v1.5 line is English-only. [Model and model family](https://huggingface.co/BAAI/bge-m3) · [Files](https://huggingface.co/BAAI/bge-m3/tree/main) |
| Potion multilingual 128M | MIT. 512 MB safetensors artifact. Model2Vec or ONNX | Static pooling avoids transformer attention and makes it a speed control. Test Turkish polysemy and cross-language recall before relying on it. [Model card](https://huggingface.co/minishlab/potion-multilingual-128M) · [Files](https://huggingface.co/minishlab/potion-multilingual-128M/tree/main) |
| EmbeddingGemma 2 | Apache 2.0. 270M text parameters and optional separate image/audio encoders | Newer multilingual and code-oriented control. Text weights alone are roughly 540 MB at 16-bit, before runtime overhead. Keep multimodal dependencies outside a text-only pilot. [Google model card](https://gemma.ai/models/embeddinggemma/model-card-v2/) |

**Proposed Phase 9.1 pilot, subject to separate approval.** Create an isolated arm64 Python 3.14 virtual environment. Pin direct dependencies to `onnxruntime==1.32.0`, `tokenizers==0.23.3`, and `numpy==2.5.5`. Resolve and hash the transitive wheels for this platform before installing them from a local wheelhouse. All three package listings offer compatible macOS arm64 distributions. Start with ONNX CPU inference. Compare Core ML only after confirming the installed provider and output parity. Sentence Transformers with PyTorch/MPS is a heavier cross-check. MLX or llama.cpp/Metal would add a conversion and parity step for the selected ONNX artifact. [ONNX Runtime wheels](https://pypi.org/project/onnxruntime/1.32.0/) · [Tokenizers wheels](https://pypi.org/project/tokenizers/0.23.3/) · [NumPy wheels](https://pypi.org/project/numpy/2.5.5/) · [Core ML provider](https://onnxruntime.ai/docs/execution-providers/CoreML-ExecutionProvider.html) · [llama.cpp Metal](https://github.com/ggml-org/llama.cpp/blob/master/docs/build.md)

From `intfloat/multilingual-e5-small` revision `fd1525a9fd15316a2d503bf26ab031a61d056e98`, stage only `onnx/model.onnx`, `onnx/tokenizer.json`, and its config and special-token metadata locally. Verify their hashes and load from disk with networking disabled. Use E5's query and passage prefixes, attention-mask mean pooling, L2 normalization, and declared model inputs. The upstream 118 MB INT8 artifact is labeled AVX512 VNNI, so use the portable FP32 export for the first arm64 run. There is no proposed global install or runtime download. [Pinned export](https://huggingface.co/intfloat/multilingual-e5-small/tree/fd1525a9fd15316a2d503bf26ab031a61d056e98/onnx) · [E5 inference recipe](https://huggingface.co/intfloat/multilingual-e5-small)

Phase 9 defines an injectable, project-scoped candidate-ID interface. It is opt-in at the Python API and inactive in the CLI. It runs only on a lexical miss, bounds results to ten IDs, validates stored provenance and scope, and returns empty on expected backend failures. Evaluate Phase 9.1 against an expanded, labeled English and Turkish set with wrong-identifier and ambiguous negatives. Compare fact precision, bilingual recall, cold load, warm p50/p95, peak RSS, and vector-cache size before considering persistence. Phase 10 can then verify cross-agent behavior under separate scope.
