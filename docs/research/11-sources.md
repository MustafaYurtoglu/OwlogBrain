# 11 — Sources

Research date: 2026-12-05. Collected from the public web and the GitHub REST API. No private documentation systems were used. Repository statistics are from `GET /repos/{owner}/{repo}` that day unless noted.

## How to read this list

- **Primary:** specification, official product doc, project README, or the GitHub API.
- **Vendor research:** the vendor measured their own feature. Useful, and not an Owlog result.
- **Secondary:** independent blogs, censuses, and comparisons. Used for leads and for conflicting-number warnings. Not used as the sole basis for a design decision.
- **Not retrieved:** a URL that was identified but not fully fetched, so the report does not invent its contents.

GitHub star counts and `pushed_at` values in [01-existing-solutions.md](01-existing-solutions.md) all come from the API snapshot. They are not repeated here.

A second API pass for `/releases/latest` was rate-limited (HTTP 403) after Mem0, Graphiti, Letta Code, Cognee, Basic Memory, sqlite-vec, and LanceDB. Later release tags in the report are omitted on purpose.

## Standards and registries

| Source | Class | Used for |
| --- | --- | --- |
| https://agentskills.io/specification | Primary | Skill directory layout and frontmatter |
| https://github.com/agentskills/agentskills | Primary | Spec repository, Apache-2.0, maintenance |
| https://agents.md/ | Primary | `AGENTS.md` as the shared briefing format, AAIF stewardship |
| https://modelcontextprotocol.io | Primary | MCP exists and is the tool protocol |
| https://raw.githubusercontent.com/modelcontextprotocol/registry/main/docs/reference/api/official-registry-api.md | Primary | Registry base URL and list/detail API |
| https://registry.modelcontextprotocol.io/openapi.yaml | Primary | Machine-readable registry schema location |
| https://github.com/modelcontextprotocol/registry | Primary | Registry implementation repo |
| https://github.com/modelcontextprotocol/servers | Primary | README: reference servers, not the catalog |
| https://github.com/modelcontextprotocol/python-sdk | Primary | SDK to use if a server is written |

## Agent product docs

| Source | Class | Used for |
| --- | --- | --- |
| https://developers.openai.com/codex/guides/agents-md | Primary | Codex instruction discovery order |
| https://developers.openai.com/codex/mcp | Primary | Codex MCP file location and CLI/IDE sharing |
| https://developers.openai.com/codex/concepts/customization | Primary | Skills paths `$HOME/.agents/skills` and `.agents/skills` |
| https://docs.claude.com/en/docs/claude-code/memory | Primary | `CLAUDE.md` hierarchy, imports, parent walk |
| https://code.claude.com/docs/en/agent-sdk/tool-search.md and https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool | Primary | Tool search behavior and thresholds |
| https://platform.claude.com/docs/en/build-with-claude/prompt-caching | Primary | Cache breakpoints exist on the Anthropic API. Pricing tables not copied |
| https://platform.openai.com/docs/guides/prompt-caching | Primary | OpenAI automatic prompt caching exists. Pricing tables not copied |
| https://cursor.com/docs/context/skills and https://cursor.com/docs/context/rules | Primary | Cursor skill directories and rules |
| https://docs.cursor.com/en/context/mcp | Primary | Cursor `mcp.json` locations |
| https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/skills.md | Primary | Gemini CLI skill tiers and `.agents/skills` precedence |
| https://geminicli.com/docs/cli/creating-skills/ | Primary, with a product notice | Skill shape. Page also said some account tiers moved to Antigravity CLI on 2026-06-18 |
| https://open-code.ai/en/docs/skills | Primary | OpenCode skill paths |
| https://docs.windsurf.com/windsurf/cascade/skills | Primary | Windsurf skill paths and progressive disclosure |
| https://docs.windsurf.com/windsurf/cascade/mcp | Primary | Windsurf MCP transports and the 100-tool cap |
| https://docs.windsurf.com/zh/windsurf/cascade/memories | Primary (Chinese docs mirror) | Memories versus rules versus skills, global rules path |
| https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills | Primary | Copilot CLI skills |
| https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference | Primary | Skill directory list and MCP migration note |
| https://github.blog/changelog/2026-02-25-github-copilot-cli-is-now-generally-available | Primary | Copilot CLI GA and extensibility |
| https://github.blog/changelog/2026-04-16-manage-agent-skills-with-github-cli | Primary | `gh skill` |
| https://github.blog/changelog/2026-07-29-copilot-code-review-agent-skills-and-mcp-now-generally-available | Primary | Skills path `.github/skills` for review |
| https://github.blog/changelog/2026-08-12-agent-plugins-1-0-in-vs-code-copilot-cli-and-the-copilot-app | Primary | Agent Plugins 1.0 packaging |
| https://docs.x.ai/build/features/mcp-servers | Primary | Grok `grok mcp` and `config.toml`. Fetched after `x.ai` redirected to `docs.x.ai` |
| https://aider.chat/docs/repomap.html | Primary | Repo map contents, graph ranking, `--map-tokens` default around 1k |
| https://aider.chat/2023/10/22/repomap.html | Primary | Repo map design article, linked from the docs |
| https://github.com/vercel-labs/skills/blob/main/README.md | Primary | `npx skills` commands and Node 22.20+ |
| https://github.com/vercel-labs/skills/blob/main/docs/agents.md | Primary | Per-agent install paths |
| https://skills.sh and https://vercel.com/docs/agent-resources/skills | Primary | Registry and install docs |
| https://vercel.com/blog/state-of-agent-skills | Vendor | Growth and install-concentration claims |
| https://obsidian.md/ | Primary | Product is a local Markdown app. License is the vendor's proprietary terms |

## Security

| Source | Class | Used for |
| --- | --- | --- |
| https://invariantlabs.ai/blog/introducing-mcp-scan | Primary | April 2025 tool poisoning, rug pull, and the original scanner |
| https://www.anthropic.com/research/advanced-tool-use | Vendor research | 2025-11-24 tool-definition token example and the stated reduction in that example |
| https://microsoft.github.io/mcp-azure-security-guide/mcp/mcp03-tool-poisoning/ | Primary (OWASP-oriented Microsoft guide) | MCP03 indicators and pinning guidance |
| https://microsoft.github.io/mcp-azure-security-guide/mcp/incidents/ | Primary | Incident list including the Invariant proof of concept and the GitHub MCP demonstration |
| https://github.com/snyk/agent-scan | Primary | Current home of the scanner. API redirected `invariantlabs-ai/mcp-scan` here |
| https://arxiv.org/html/2611.03555 | Paper | Cross-framework tool-poisoning measurements. Not an Owlog forecast |
| https://www.voirlabs.io/insights/mcp-tool-poisoning-pin-tool-descriptions | Secondary | Points at the OX "22% of flagged servers" wording. The OX paper itself was not fetched |

## Token compression and context

| Source | Class | Used for |
| --- | --- | --- |
| https://llmlingua.com/ | Vendor research | 20x, 4x / +17.1%, and LLMLingua-2 speed claims, on their tasks |
| https://arxiv.org/abs/2310.05736 | Paper | LLMLingua |
| https://aclanthology.org/2024.acl-long.91/ | Paper | LongLLMLingua |
| https://aclanthology.org/2024.findings-acl.57/ | Paper | LLMLingua-2 |
| https://arxiv.org/html/2604.02985v1 | Paper | End-to-end compression speedups much smaller than the compression ratio, including an Apple Silicon machine |
| https://github.com/microsoft/LLMLingua | Primary | Implementation, MIT |
| https://github.com/asg017/sqlite-vec | Primary | In-process vector search. Author's release notes also at https://alexgarcia.xyz/blog/2024/sqlite-vec-stable-release/ |
| https://github.com/lancedb/lancedb | Primary | Embedded alternative, not selected |
| https://github.com/qdrant/qdrant | Primary | Server-style vector DB, not selected |
| https://github.com/tree-sitter/tree-sitter | Primary | Parser for a possible future repo map |

Third-party Claude Code token measurements, cited only as setup-specific illustrations:

- https://aiparabellum.com/claude-code-mcp-tool-search-lazy-loading/ (2026-11-13, Claude Code 2.1.322)
- https://pub.towardsai.net/claude-code-tool-search-nearly-halves-your-context-bill-a14defdf42f3 (capture described as Claude Code 2.1.285 on 2026-09-30)

## Memory products

GitHub URLs are primary for license, stars, and push time. Behavior beyond the README is marked in the solutions doc when it rests on secondary comparisons.

| Source | Class |
| --- | --- |
| https://github.com/mem0ai/mem0 | Primary metadata. Archived MCP companion: https://github.com/mem0ai/mem0-mcp |
| https://github.com/getzep/graphiti and https://help.getzep.com/graphiti | Primary |
| https://github.com/getzep/zep | Primary metadata. Community Edition status taken from secondary 2026 articles, not re-derived from a deployment guide |
| https://github.com/letta-ai/letta and https://github.com/letta-ai/letta-code | Primary metadata. MemFS description is secondary |
| https://github.com/topoteretes/cognee | Primary |
| https://github.com/basicmachines-co/basic-memory | Primary metadata, AGPL-3.0 |
| https://github.com/hindsightai/hindsight | Primary metadata. Docker-shaped install is secondary |
| https://github.com/supermemoryai/supermemory | Primary metadata |
| https://github.com/langchain-ai/langmem | Primary metadata |
| https://ollama.com | Product page. License of `ollama/ollama` was not re-fetched |

Secondary comparisons that **disagreed** on stars and benchmark scores, and were therefore not used as evidence of accuracy: AgentsCamp, The GeniOS, Hindsight's own comparison blog, lowob, NomadX, and a December 2026 Hashnode post. They were useful as a map of names.

## Other repositories checked

| URL | Note |
| --- | --- |
| https://github.com/openai/codex | Apache-2.0, active 2026-12-05 |
| https://github.com/anomalyco/opencode | MIT. `sst/opencode` resolved here |
| https://github.com/google-gemini/gemini-cli | Apache-2.0, active |
| https://github.com/aaif-goose/goose | Apache-2.0. `block/goose` resolved here |
| https://github.com/cline/cline | Apache-2.0 |
| https://github.com/continuedev/continue | Apache-2.0 |
| https://github.com/Aider-AI/aider | Apache-2.0, last push 2026-05-22 |
| https://github.com/OpenHands/OpenHands | MIT. `All-Hands-AI/OpenHands` resolved here |
| https://github.com/oraios/serena | License SPDX `NOASSERTION` |
| https://github.com/anthropics/skills | No SPDX id from the API |
| https://github.com/openai/skills | No SPDX id from the API |
| https://github.com/github/github-mcp-server | MIT |
| https://github.com/upstash/context7 | MIT |
| https://github.com/punkpeye/awesome-mcp-servers | MIT |
| https://github.com/wong2/awesome-mcp-servers | MIT |
| https://github.com/microsoft/vscode | MIT |
| https://github.com/obsidianmd/obsidian-releases | Releases list, not the app source |
| https://github.com/cursor/cursor | Not the Cursor application source. Last push 2026-05-12. No SPDX id |
| https://github.com/supabase/pgvector | Archived stub. Not the real pgvector project |
| https://github.com/pgvector/pgvector | Canonical project. Stars not retrieved because of the rate limit |
| https://github.com/sourcegraph/cody | API returned 404 |

## Secondary material used only as leads

These informed where to look and are not authority for a path or a percentage:

- Quartermaster's Claude Code path table, Collabnix, Multiplist, and ivgraph articles on Claude memory. The 200-line / 25 KB auto-memory cap is from this class of source, not from the official excerpt used here.
- mcp.so's Codex desktop config claim (October 2026). Not verified in OpenAI docs.
- geminiskill.org and similar pages on the Gemini CLI to Antigravity move.
- MCP toplists and "Agent Almanac" registry censuses. Their server totals disagreed.
- Vercel community guides on skills.sh telemetry.

## Limits of this pass

- No skill, MCP server, scanner, or embedding model was installed.
- No repository was code-reviewed line by line. "Verified" means the documented capability and the GitHub metadata, not a full audit.
- Product paths change. Adapters in a future implementation have to be checked against the binaries on this Mac.
- ChatGPT memory and Claude.ai cloud memory have no local write API that this pass could find.
- Token savings for Owlog were not measured, because the software does not exist yet. The benchmark doc is the method for measuring them later.
