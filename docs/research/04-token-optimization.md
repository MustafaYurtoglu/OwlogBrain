# 04 — Token and context optimization

Research date: 2026-12-05.

This is the central constraint on the design. Owlog Brain can only reduce tokens that it can influence. It cannot see the prompt a subscription agent builds, and a smaller local file does not automatically move a subscription usage meter.

## Token kinds

| Kind | What it is | What Owlog can affect |
| --- | --- | --- |
| Input tokens | Everything the model reads for a request: system prompt, tool definitions, retrieved files, history, user text | Only the portion Owlog caused to be added, or the portion an open client lets Owlog omit |
| Output tokens | Tokens the model writes, including tool-call arguments | Indirectly, by asking for short answers and by reducing retries. The model still decides |
| Cached input tokens | A prefix the provider reused. On metered APIs these are often billed at a discount | Owlog can keep a stable prefix (the same stub every turn). It cannot set Anthropic `cache_control` or OpenAI cache keys inside Claude Code or Codex |
| Reasoning tokens | Hidden or summarized thinking, billed by some models | Not exposed and not a safe optimization target |
| Context window utilization | How full the window is, including cached tokens. Cached does not mean free of context | A shorter prompt leaves more room and can delay compaction |
| Subscription usage | Vendor-specific: message counts, weekly pools, rate limits, or an unpublished score | **Not implied by an input-token reduction.** Record it only when the product shows a number |

Official prompt-caching behavior, for API users:

- Anthropic documents explicit cache breakpoints and discounted cache reads. Cached tokens still count as context. https://platform.claude.com/docs/en/build-with-claude/prompt-caching (pricing tables were not copied; they change).
- OpenAI documents automatic caching of long repeated prefixes on supported models. https://platform.openai.com/docs/guides/prompt-caching (same caveat).

Claude Code and Codex almost certainly use provider caching internally. The user on a subscription plan may see none of the dollar benefit. The context-window benefit of a shorter prompt still exists, because caching does not enlarge the window.

## Two worlds

| World | Examples | Owlog's leverage |
| --- | --- | --- |
| Subscription agent owns the prompt | Claude Code, Codex CLI on a ChatGPT login, Cursor, Windsurf, Copilot, Grok on its own plan, Claude Desktop, ChatGPT | Shorten files those agents choose to load. Reduce the number of tools and skills advertised. Offer a retrieval command so the agent stops reading whole trees. Measure with the product's own UI or logs |
| Caller owns the prompt | OpenCode, Continue, Cline, Aider, Goose, or a small Owlog script, pointed at Ollama or an API key | All of the above, plus compression, cache breakpoints, model routing, and exact token accounting from the HTTP response |

A technique in the second column is not a technique for the first column unless an experiment shows the subscription client actually sends fewer tokens.

## Techniques that can work on subscription agents

### 1. Keep always-on context small

`CLAUDE.md`, `AGENTS.md`, Cursor rules with `alwaysApply: true`, Windsurf always-on rules, and Gemini `GEMINI.md` are loaded because the product is built that way. Every line is an input-token candidate on every turn.

This is the most reliable lever. It does not require the vendor to cooperate beyond the documented loader.

Design rule: Owlog's generated stub has a hard size check. Procedures move into skills. Decisions move into `owlog recall`.

No universal percentage is claimed. The saving equals the tokens of the text that is no longer in the file, minus the tokens of the stub, and only if the agent does not then reread the same text from disk.

### 2. Progressive disclosure through skills

The Agent Skills model, and the docs for Claude Code, Cursor, Gemini CLI, and Windsurf, all describe the same loading pattern: the session sees `name` and `description`; the body is loaded when the skill is selected or invoked.

That reduces tokens **relative to pasting every procedure into `CLAUDE.md`**. It does not reduce tokens relative to having no procedure at all. Each description still costs input tokens on every turn.

Consequence for discovery: installing 200 skills can erase the win. Owlog should cap the number of skills advertised into a project (planning cap: 20 descriptions, revisited after measurement) and leave the rest in the local library, unlinked.

### 3. Fewer MCP tool schemas

Tool definitions are input tokens. Primary evidence:

- Anthropic, 2025-11-24, "Introducing advanced tool use": a worked example of many MCP servers consuming on the order of tens of thousands of tokens of definitions before work starts, and a Tool Search design that loads a few tools instead. They describe about an 85% reduction **in that tool-definition example** (their illustration: on the order of 72k tokens of definitions versus a few thousand once only the needed tools are loaded). https://www.anthropic.com/research/advanced-tool-use
- Claude API tool search docs: defer tool definitions and search on demand. https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool
- Windsurf: Cascade can have at most 100 tools enabled at once. https://docs.windsurf.com/windsurf/cascade/mcp

Independent measurements in 2026 are setup-specific and are **not** Owlog results:

- One Claude Code test on 2026-11-13 (v2.1.322, three servers, 58 tools) reported about 32k tokens at session start with tool search on and about 94.7k with it off. https://aiparabellum.com/claude-code-mcp-tool-search-lazy-loading/
- Another wire capture (Claude Code 2.1.285, 65 MCP tools) reported a first request of 9,722 tokens with tool search versus 27,184 without, and a whole task at 29,543 versus 54,422 because the extra search round trip spends tokens too. https://pub.towardsai.net/claude-code-tool-search-nearly-halves-your-context-bill-a14defdf42f3

Use these as existence proofs that tool schemas are large, and that lazy loading's task-level saving is smaller than its first-request saving. Do not quote 85% as the expected Owlog result.

Practical rule: the default Owlog MCP server exposes a few tools. Project configs enable only servers the analyzer marked necessary. Dynamic discovery helps **where the client does not already defer tools**. On current Claude Code, adding a meta-router in front of servers that are already deferred can add a hop without removing tokens. On a client that still inlines every schema, a single search tool can help, and it must be measured on that client.

### 4. Selective reading and a repo map

Aider's repository map is the best documented open implementation. It uses a structural summary of symbols, ranks files by a dependency graph, and fits the result to a token budget. The default `--map-tokens` is about 1,000, expanded when the chat has no files yet. https://aider.chat/docs/repomap.html and https://aider.chat/2023/10/22/repomap.html

That reduces tokens only when the alternative was "read many whole files". Subscription agents already have file search. Giving them a second index helps when they are instructed to consult it **before** broad reads, and when the benchmark counts repeated file reads. It hurts when they read the map and then read the same files anyway.

Serena (https://github.com/oraios/serena) exposes symbol tools over MCP. It can replace whole-file reads for clients that call those tools. Language servers have a RAM cost. License on GitHub is `NOASSERTION`. Treat it as an optional profile, not a default.

tree-sitter (https://github.com/tree-sitter/tree-sitter) is the right parser family if Owlog later builds a small map. It does not itself save tokens.

### 5. Do not reread the same file in one session

Owlog cannot see most agents' read caches. It can:

- put file paths and content hashes in checkpoint records so a resumed session is told "already read, hash H"
- log, in open agents, repeated reads of the same path
- refuse to put the same memory record in the stub and in the recall result

Duplicate detection inside a closed agent's prompt is not available.

### 6. Tool-result discipline

Large command outputs dominate coding sessions. Owlog does not sit in the tool loop of Claude Code or Codex. A skill can tell the agent to pipe through `head`, to prefer test names over full logs, and to write long logs to a file. Whether the agent obeys is a benchmark item (size of tool results is visible in some transcripts, not in all).

### 7. Local summarization of Owlog's own records

Summarizing a memory file with a local model can make retrieval shorter. It can also drop the detail the next session needed. Default is to return the original record until the budget cuts whole records. Summaries are a separate, labeled artifact.

## Techniques that need API access

| Technique | Why it does not apply to subscription agents by default | Evidence worth keeping |
| --- | --- | --- |
| LLMLingua, LongLLMLingua, LLMLingua-2 | The compressor must rewrite the prompt before the provider sees it. Claude Code and Codex do not offer that hook. The compressor is itself a model | Microsoft's project page states up to **20x** compression with minimal performance loss on their LLMLingua tasks, a **17.1%** quality gain at **4x** for LongLLMLingua on their long-context tests, and **3–6x** faster compression for LLMLingua-2 versus LLMLingua. https://llmlingua.com/ Papers: https://arxiv.org/abs/2310.05736 , https://aclanthology.org/2024.acl-long.91/ , https://aclanthology.org/2024.findings-acl.57/ |
| Prompt-cache breakpoints | Only the API client can place them | Anthropic and OpenAI docs above |
| Model routing | Only if the client lets the caller pick the model per request | OpenCode, Continue, Cline, Aider, Goose, and Grok's custom-model config can. Cursor and Copilot model pickers are user gestures, not an Owlog API |
| KV-cache tricks, MInference, speculative decoding | Provider or local-runtime internals | Out of scope. Microsoft also published MInference and SCBench; they target inference engines, not subscription UIs |

A 2026 study, "Prompt Compression in the Wild" (https://arxiv.org/html/2604.02985v1), reported that LLMLingua's paper compression ratios do not turn into the same end-to-end speedups. In their setup, across thousands of runs, end-to-end speedups topped out around **18%** when prompt length, ratio, and hardware matched, with quality statistically unchanged on the tasks they measured. They also ran on an Apple M1 Pro. That paper is a warning against quoting 20x as a latency or a bill reduction. It is not a measurement of Claude Code.

Running a compressor on a 16 GB laptop, next to a coding agent, competes for the same unified memory. That is a second reason it stays off the default path.

## Retrieval stack, judged by token effect

| Component | Token effect | Laptop fit | Recommendation |
| --- | --- | --- | --- |
| SQLite FTS5 | Can cut injection size if recall is budgeted. Zero effect if the agent ignores it and reads the vault | Negligible RAM | v1 |
| sqlite-vec | Same, for paraphrased queries. Embedding the query costs a local model call, not provider tokens, if Ollama or MLX does it | Small model on demand | Later, gated by a recall test |
| LanceDB | Same class of effect, separate storage engine | Heavier than SQLite, still embedded | Only if sqlite-vec is too slow |
| Qdrant | Same class of effect | Server | No |
| Ollama embeddings | Moves query embedding off the paid API | `nomic-embed-text` is the usual small model. Confirm size on the installed version. Do not keep a 7B+ model loaded beside the agent | Optional |
| MLX embeddings | Same, in-process | Good on M3, extra code | Later |
| Codebase-wide embeddings | Often **increases** tokens, because the agent receives chunks plus still reads files | Hundreds of MB for a large tree | Not a default |

Hybrid search (FTS5 union vector) is a quality technique. It saves tokens only when it prevents a second, larger read. The benchmark must count both the retrieved tokens and the following file reads.

## Context budgeting

Every Owlog output that an agent is expected to paste or load carries a budget:

| Output | Planning budget | Counts as |
| --- | --- | --- |
| Always-on stub | 400 tokens | Input, every turn, if the agent loads it |
| Skill descriptions, all advertised skills | 1,500 tokens | Input, every turn, if the agent lists them |
| One skill body | 2,000 tokens | Input, only when opened |
| `owlog recall` result | 800 tokens default, flag to override | Input, once per call |
| MCP tool list for Owlog's server | 4 tools, short descriptions | Input according to the client's loader |
| Repo map, if built | 1,000 tokens, matching Aider's documented default | Input, when attached |

These numbers are **caps to enforce**, not measured savings. `owlog status` exits non-zero when a generated artifact exceeds its cap. The implementation must name the tokenizer used to enforce the cap. A character-based approximation is acceptable in v1 if the log says so.

## Intelligent routing

Routing a task to a smaller model can reduce subscription burn or API price. It can also increase turns, tool calls, and total tokens when the small model fails. Owlog should not route in v1.

When an open client is under test, the benchmark records the model id. Comparing models is a separate experiment from comparing "with Owlog" and "without Owlog". Mixing them makes the result unreadable.

## What would be a false saving

- Compressing text that is never sent.
- Adding a vector database the agent does not query.
- Caching a prefix while also appending a new 10k-token memory dump.
- Counting a first-request tool-search drop as the saving on a 30-turn task.
- Treating Anthropic's 85% tool-definition example as Owlog's product claim.
- Assuming fewer input tokens raised a Claude Max, Codex, Cursor, or Copilot quota.
- Disabling reasoning on a model whose quality then falls, and scoring only the token column.

## Measurement rule

For subscription agents, the honest metrics are the ones in [09-benchmarking.md](09-benchmarking.md): size of files Owlog wrote, tool-call counts where logs exist, repeated file reads where logs exist, task success, wall time, and RAM. Token totals are recorded only from a product surface that actually prints them.

For API-owned runs, record input, output, cached, and reasoning tokens from the provider response, per request, and sum them. Report median and range across repeats. Do not report a single percentage from one run.
