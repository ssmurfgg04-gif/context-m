<div align="center">

<img src="assets/banner.svg" width="100%" alt="cortexm — deterministic local-first agent memory" />

**Zero LLM calls. $0/mo. Deterministic, local-first memory for AI agents.**

<a href="https://github.com/ssmurfgg04-gif/context-m/actions/workflows/ci.yml"><img src="https://github.com/ssmurfgg04-gif/context-m/actions/workflows/ci.yml/badge.svg?branch=main" alt="Tests"></a>
<a href="https://pypi.org/project/cortexm/"><img src="https://img.shields.io/pypi/v/cortexm?color=%2334D058&label=pypi" alt="PyPI"></a>
<a href="https://pypi.org/project/cortexm/"><img src="https://img.shields.io/pypi/pyversions/cortexm.svg?color=%2334D058" alt="Python"></a>
<a href="https://github.com/ssmurfgg04-gif/context-m/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-Apache%202.0-blue.svg" alt="License"></a>
<a href="https://www.npmjs.com/package/dsh-cortexm"><img src="https://img.shields.io/npm/v/dsh-cortexm?color=%2334D058&label=npm%20%7Cdsh" alt="npm"></a>
<img src="https://img.shields.io/github/stars/ssmurfgg04-gif/context-m?color=FF9E1B&label=%E2%98%85%20stars&style=flat" alt="stars">

</div>

---

`cortexm` gives your AI agents persistent memory that runs **100% offline** in a single `.db` file you own. No API keys, no monthly bill, no silent hallucinations — every retrieved fact carries a **BLAKE3 hash chain** back to the exact source text.

- **Zero LLM calls** at ingest and retrieval
- **Byte-exact determinism** — same query, same answer, every time
- **Built-in MCP server** (`cortexm serve`) with zero extra dependencies
- **Mem0 drop-in API** — swap `from mem0 import Memory` → `from cortexm import Memory`
- **Single `.db` file** — easy to back up, inspect, and version

<p align="center">
  <img src="assets/demo.gif" width="100%" alt="cortexm demo — offline ingest and BLAKE3-verified recall in milliseconds" />
</p>

---

## Quick Start

Install once:

```bash
pip install cortexm
# or isolated CLI:
pipx install cortexm
```

### 1-Command MCP Setup

Copy-paste into your agent client:

**Claude Code** (1-command CLI):
```bash
claude mcp add cortexm -- cortexm serve
```

**Codex** (1-command CLI):
```bash
codex mcp add cortexm -- cortexm serve
```

**Cursor** (`.cursor/mcp.json` or `~/.cursor/mcp.json`):
```json
{
  "mcpServers": {
    "cortexm": {
      "command": "cortexm",
      "args": ["serve"]
    }
  }
}
```

**Antigravity** (`~/.gemini/antigravity/mcp_config.json`):
```json
{
  "mcpServers": {
    "cortexm": {
      "command": "cortexm",
      "args": ["serve"]
    }
  }
}
```

### Python (Mem0 Drop-In)

```python
from cortexm import Memory

m = Memory()
m.add("I work at Google", user_id="alice")
m.search("Where does Alice work?", user_id="alice")
```

```text
[Memory — Known facts]
- (Alice, works_at, Google) [valid 2026-08-27→∞; conf 0.92;
  id 3f2a91c2; src #a1b2c3d4; "I work at Google"]
```

---

## Benchmarks & Honest Numbers

We run both an independent **LLM judge** (`gemini-3.5-flash-lite`) and our own **rule-based deterministic judge**. They measure very different things — full methodology, failure→fix ladders, and provenance live in [`benchmarks/README.md`](benchmarks/README.md).

| Evaluation | Result | What it actually measures |
|---|---|---|
| **OOD LLM-judge (240 items)** | **22.3%** (`gemini-3.5-flash-lite`) | full-context recall vs 33.5% det judge (82.1% exact agreement) |
| **LongMemEval top-1k chars (n=25)** | **12.0%** (`qwen2.5:3b-instruct`) | strict lower bound on top-1,000-char ranking |
| **LoCoMo top-1k chars (n=25)** | **28.0%** (`qwen2.5:3b-instruct`) | strict lower bound on top-1,000-char ranking |
| **LongMemEval-S CI suite (500-Q)** | 500/500 passing | deterministic regression check (rule-based judge, not leaderboard-comparable) |
| **LoCoMo CI suite (1,444-Q)** | 92.94% (1,342/1,444) | full 10-conv corpus, k=60, rule-based judge |
| **Retrieval latency (p50)** | **~19–50 ms** | 1.6 ms on small corpora |
| **LLM calls / Monthly cost** | **0 / $0** | runs fully offline |

> **Current focus:** ranking. Our deterministic retrieval finds facts reliably inside a `k=60` block, but top-1,000-char precision (12%–28%) shows the next major win is pushing the right fact to the very top of the context budget.

---

## When to Use `cortexm`

- **Use `cortexm`** when you want **$0 queries**, byte-exact determinism, offline privacy, one `.db` file you own, and auditable provenance on every fact.
- **Use Mem0** if you want a cloud-managed setup and don't mind per-query LLM costs or non-deterministic extraction.
- **Use Zep** if you need hosted multi-user graph memory with SaaS pricing.
- **Use Chroma** if you only need a standalone vector database.

---

## Integrations

| Integration | How to use |
|---|---|
| **MCP server** | `cortexm serve` (stdio JSON-RPC, zero extra deps) |
| **REST server** | `cortexm serve-rest` (OpenAPI 3.1, bearer auth, `/metrics`) |
| **Mem0 drop-in** | `from cortexm import Memory` |
| **LangChain** | [`plugins/langchain`](plugins/langchain) (`context-m-langchain`) |
| **LlamaIndex** | [`plugins/llamaindex`](plugins/llamaindex) |
| **OpenAI Agents SDK** | [`plugins/openai_agents`](plugins/openai_agents) |
| **Claude Code** | [`plugins/context-m-claude`](plugins/context-m-claude) |
| **Migrate existing data** | `cortexm migrate --from mem0\|zep\|chroma --path ...` |

---

## Documentation

| Doc | Contents |
|---|---|
| [`benchmarks/README.md`](benchmarks/README.md) | Full LongMemEval & LoCoMo results, failure→fix ladders, comparison |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Symbolic Trace + VSA Palace + μ=0 Bridge |
| [`docs/FAILURE_MODES.md`](docs/FAILURE_MODES.md) | Known boundaries & extractor limits |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Scope sandbox, InjecMEM/MINJA defenses, provenance model |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | SDK / MCP / REST / Docker / K8s / Helm runbooks |
| [`docs/ENTERPRISE.md`](docs/ENTERPRISE.md) | PII firewall, encryption at rest, RBAC, audit, GDPR |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How to contribute |
| [`AGENTS.md`](AGENTS.md) | Guide for AI coding agents working in this repo |

---

## License

Apache 2.0 — see [`LICENSE`](LICENSE).
