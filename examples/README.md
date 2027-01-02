# Examples

Offline, deterministic scripts demonstrating `cortexm` features without external API keys. Install the package once from the repository root with `pip install -e .`, then run any script with `python examples/<file>.py`.

| Script | What it demonstrates |
| --- | --- |
| `01_quickstart.py` | Basic `add` and `search` workflow (μ=0, offline) |
| `02_mem0_compat.py` | Mem0-compatible drop-in API surface (`add`, `search`, `get_all`) |
| `03_temporal_queries.py` | Bi-temporal queries comparing valid time vs. transaction time |
| `04_provenance_audit.py` | Cryptographic provenance audit chain (query → VSA → dereference → hash → source) |
| `05_contradiction_resolution.py` | Truth maintenance and supersession history |
| `06_injection_defense.py` | InjecMEM defense quarantining poisoned instructions |
| `07_memory_git.py` | Branching, merging, diffing, and blaming agent memory |
| `08_zk_proof.py` | Zero-knowledge-lite proof matching a memory without revealing it |
| `09_self_healing.py` | Detecting injected bit flips and recovering via TMR majority vote |
| `10_edge_federation.py` | Edge binary codec storage profile and federation schema |
| `11_cognition.py` | Cognition Engine hypothesizing inferred relations from kinship facts |
| `12_enrichment_fallback.py` | Async LLM enrichment fallback for zero-signal chunks with provenance cap |
| `13_migration.py` | Migrating an existing local store into neuro-symbolic memory |
| `14_federation.py` | CRDT federation syncing two fabrics with HMAC-signed envelopes |
| `15_scope_sandbox.py` | Agent/user scope sandbox isolation *(renamed from `11_scope_sandbox.py`)* |
| `20_agent_session.py` | 10-turn simulated agent session combining cognition, forgetting, and consolidation |
