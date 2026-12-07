"""cortexm — the Context-M command line.

    cortexm serve                    # MCP server (stdio JSON-RPC)
    cortexm stats [--db PATH]
    cortexm verify [--db PATH]       # integrity audit (hashes + vectors)
    cortexm consolidate [--db PATH]
    cortexm migrate --from mem0 --path mem0.db [--db PATH]
    cortexm cost --memories 1000000  # μ=0 cost calculator
    cortexm bench --buckets 128k,1m  # BEAM-style benchmark
    cortexm export-schema [--db PATH]
    cortexm git log|branches|diff|blame
    cortexm inspect [--user-id U]    # memory inspection UI (JSON dump)
    cortexm export --markdown OUT    # human-auditable .md files
    cortexm import --markdown IN     # re-import markdown fact files
    cortexm replay [--from-ts T]     # session replay (DSH learn)
    cortexm fork --at-event-id ID    # session fork → new run_id
    cortexm creator [--db PATH]     # developer REPL
    cortexm trajectory-view          # web trajectory viewer (port 8901)
"""

from __future__ import annotations

import argparse
import json
import sys


def _memory(args):
    from cortexm.api.memory import Memory
    from cortexm.config import Config
    cfg = Config.from_env()
    if getattr(args, "db", None):
        cfg.db_path = args.db
    return Memory(cfg)


def main(argv=None) -> int:
    from cortexm import __version__
    ap = argparse.ArgumentParser(prog="cortexm",
                                 description="Context-M memory fabric CLI")
    ap.add_argument("--version", action="version",
                    version=f"cortexm {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("serve", help="run the MCP server (stdio or http)")
    p.add_argument("--db", default=None)
    p.add_argument("--transport", default="stdio", choices=["stdio", "http"])
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)

    p = sub.add_parser("serve-rest", help="run the REST API server (HTTP)")
    p.add_argument("--db", default=None)
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8900)
    p.add_argument("--pii", default=None, choices=[None, "off", "redact",
                                                    "block", "tag"])
    p.add_argument("--admin-key", default=None,
                   help="mint an admin API key at boot (printed once)")
    p.add_argument("--sparql-port", type=int, default=None,
                   help="co-host a SPARQL endpoint on this port "
                        "(shares one Memory instance with the REST API)")
    p.add_argument("--sparql-host", default="0.0.0.0",
                   help="bind SPARQL endpoint to this host")
    p.add_argument("--sparql-user-id", default=None,
                   help="scope SPARQL queries to a single user")

    for name, help_ in (("stats", "memory statistics"),
                        ("verify", "integrity audit"),
                        ("consolidate", "lifecycle consolidation"),
                        ("export-schema", "federation schema report")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("--db", default=None)

    # extend consolidate with toggles for each pass
    # (the loop above already created 'consolidate'; we fetch it
    # by name and add extra flags)
    con = [a for a in sub.choices.values() if a.prog.endswith("consolidate")][0]
    con.add_argument("--dry-run", action="store_true",
                     help="don't commit changes — just report what would happen")
    con.add_argument("--no-lifecycle", action="store_true",
                     help="skip the lifecycle pass (short→long promotion / decay)")
    con.add_argument("--no-dreaming", action="store_true",
                     help="skip the Aeon dreaming pass (merge triples, retire stale, "
                          "defrag palace, retrain prefetcher)")
    con.add_argument("--no-cognition", action="store_true",
                     help="skip the HMS cognition pass (PatternScanner + "
                          "AbstractionEngine + GapDetector + HypothesisEngine + "
                          "AnalogyDetector). Default ON — `cortexm consolidate` "
                          "fires cognition so HYPOTHESIZED_BY edges (confidence "
                          "< 0.5) are produced on every consolidate. Use this "
                          "flag to opt out for sensitive use cases.")
    con.add_argument("--user-id", default=None,
                     help="scope the dreaming pass to one user")

    p = sub.add_parser("keys", help="API key management (RBAC)")
    p.add_argument("op", choices=["create", "list", "revoke"])
    p.add_argument("--db", default=None)
    p.add_argument("--role", default="reader",
                   choices=["admin", "operator", "reader", "auditor"])
    p.add_argument("--label", default="")
    p.add_argument("--id", default=None, help="key id to revoke")

    p = sub.add_parser("audit", help="audit log tail / verify / export")
    p.add_argument("op", choices=["tail", "verify", "export"])
    p.add_argument("--db", default=None)
    p.add_argument("-n", type=int, default=30)
    p.add_argument("--out", default="audit.jsonl",
                   help="export path (op=export)")

    p = sub.add_parser("snapshot", help="atomic backup with manifest")
    p.add_argument("--db", default=None)
    p.add_argument("--path", required=True)

    p = sub.add_parser("erase", help="GDPR right-to-erasure")
    p.add_argument("--db", default=None)
    p.add_argument("--user-id", required=True)

    p = sub.add_parser("governance", help="governance ops")
    p.add_argument("op", choices=["retention", "state-at"])
    p.add_argument("--db", default=None)
    p.add_argument("--days", type=int, default=365)
    p.add_argument("--when", default=None,
                   help="ISO datetime for state-at")
    p.add_argument("--user-id", default=None)

    p = sub.add_parser("migrate", help="import from mem0/zep/chroma")
    p.add_argument("--from", dest="source", required=True,
                   choices=["mem0", "zep", "chroma"])
    p.add_argument("--path", required=True)
    p.add_argument("--db", default=None)
    p.add_argument("--user-id", default="migrated")

    p = sub.add_parser("cost", help="μ=0 cost calculator")
    p.add_argument("--memories", type=int, default=1_000_000)
    p.add_argument("--ingest-per-memory", type=float, default=0.001,
                   help="competitor LLM-extract cost per memory (USD)")

    p = sub.add_parser("bench", help="BEAM-style benchmark")
    p.add_argument("--buckets", default="128k")
    p.add_argument("--micro", action="store_true")

    p = sub.add_parser("git", help="Memory Git operations")
    p.add_argument("op", choices=["log", "branches", "diff", "blame"])
    p.add_argument("rest", nargs="*")
    p.add_argument("--db", default=None)

    # Reddit deep-dive (2026-08-29): "UI" / "dashboard" / "viewer" /
    # "inspect" appeared ≥10 times across r/LocalLLaMA + r/LangChain
    # + r/agi + r/ClaudeCode. Users want a way to inspect what's in
    # memory without writing code. `cortexm inspect` is the lean,
    # CLI-native answer: dump facts / chunks / recent audit events
    # for a (user_id, agent_id, run_id) scope as pretty JSON.
    p = sub.add_parser("inspect", help="inspect memory contents (facts, "
                                        "chunks, audit tail) for a scope")
    p.add_argument("--db", default=None)
    p.add_argument("--user-id", default="default",
                   help="scope to this user (default: 'default')")
    p.add_argument("--agent-id", default=None,
                   help="scope to this agent (default: all agents)")
    p.add_argument("--run-id", default=None,
                   help="scope to this run (default: all runs)")
    p.add_argument("--limit", type=int, default=50,
                   help="cap on facts / chunks returned (default 50)")
    p.add_argument("--format", choices=["json", "text"], default="json",
                   help="output format (default json)")
    p.add_argument("--what", choices=["facts", "chunks", "audit", "all"],
                   default="all", help="what to dump (default all)")

    # ---- Reddit-driven P0+P1 surface (2026-08-29 deep dive) ----
    # export --markdown (sqlite-memory learn) — 46 mentions of "provenance"
    # / "audit" / "human-readable storage" on Reddit.
    p = sub.add_parser("export", help="export memory in a portable format")
    p.add_argument("--db", default=None)
    p.add_argument("--format", choices=["markdown"], default="markdown")
    p.add_argument("--out", required=True,
                   help="output directory (will be created if absent)")
    p.add_argument("--user-id", default="default")
    p.add_argument("--include-inactive", action="store_true",
                   help="also export superseded / faded facts")
    p.add_argument("--no-chunks", action="store_true",
                   help="skip the chunks/ subdir (raw source text)")

    # import --markdown (round-trip back into the Trace)
    p = sub.add_parser("import", help="import memory from a portable format")
    p.add_argument("--db", default=None)
    p.add_argument("--format", choices=["markdown"], default="markdown")
    p.add_argument("--in", dest="in_dir", required=True,
                   help="input directory (the one `export --markdown` made)")
    p.add_argument("--user-id", default="default")
    p.add_argument("--strategy", choices=["upsert", "verify"],
                   default="upsert",
                   help="upsert=write; verify=dry-run hash check only")

    # replay (DSH learn — session branching)
    p = sub.add_parser("replay", help="re-emit audit-log events in order "
                                       "(DSH session replay)")
    p.add_argument("--db", default=None)
    p.add_argument("--user-id", default="default")
    p.add_argument("--from-ts", default=None,
                   help="ISO datetime lower bound (inclusive)")
    p.add_argument("--to-ts", default=None,
                   help="ISO datetime upper bound (inclusive)")
    p.add_argument("-n", type=int, default=10_000,
                   help="cap on events fetched (default 10000)")

    # fork (DSH learn)
    p = sub.add_parser("fork", help="fork the session at an audit-log event "
                                     "and continue with a new run_id")
    p.add_argument("--db", default=None)
    p.add_argument("--user-id", default="default")
    p.add_argument("--at-event-id", default=None,
                   help="audit-log event id to fork at (omit = fork from "
                        "the beginning)")
    p.add_argument("--new-run-id", default=None,
                   help="explicit new run_id (default: auto-generated)")

    # creator REPL (DX ask, 22 Reddit mentions)
    p = sub.add_parser("creator", help="interactive developer REPL for "
                                       "inspecting / tweaking memory")
    p.add_argument("--db", default=None)
    p.add_argument("--eval", default=None,
                   help="one-shot: evaluate this Python expression and exit")
    p.add_argument("--user-id", default="default")

    # trajectory-view (UI/dashboard ask, 40 Reddit mentions)
    p = sub.add_parser("trajectory-view",
                       help="web viewer for the audit-log timeline")
    p.add_argument("--db", default=None)
    p.add_argument("--host", default="127.0.0.1",
                   help="bind host (default 127.0.0.1; use 0.0.0.0 for LAN)")
    p.add_argument("--port", type=int, default=8901)

    # preload (memori learn — Claude Code native adapter)
    p = sub.add_parser("preload",
                       help="dump a markdown context block for the most "
                            "recent N facts (paste into the LLM system "
                            "prompt at session start)")
    p.add_argument("--db", default=None)
    p.add_argument("--user-id", default="default")
    p.add_argument("-n", type=int, default=20,
                   help="how many recent facts to preload (default 20)")

    # recall-step (the killer feature — "memory past 20 steps")
    p = sub.add_parser("recall-step",
                       help="asymmetric retrieval — top-k facts RELEVANT to "
                            "the query AND in danger of scrolling out of "
                            "the LLM's context window")
    p.add_argument("--db", default=None)
    p.add_argument("--user-id", default="default")
    p.add_argument("query", nargs="?", default="",
                   help="the query (positional; defaults to '')")
    p.add_argument("--current-step", type=int, default=30)
    p.add_argument("--window", type=int, default=20)
    p.add_argument("-k", type=int, default=12)

    p = sub.add_parser("add", help="store one memory (CLI shortcut for "
                                   "MCP contextm_add)")
    p.add_argument("text", help="the text to remember")
    p.add_argument("--db", default=None)
    p.add_argument("--user-id", default="default")
    p.add_argument("--agent-id", default=None)
    p.add_argument("--run-id", default=None)

    # session lifecycle (v0.6.8 — hook-callable auto-capture surface:
    # session.created -> session-start, session.idle -> session-end)
    p = sub.add_parser("session-start", help="open a memory session: mint "
                       "a run_id and print a briefing block")
    p.add_argument("--db", default=None)
    p.add_argument("--user-id", default="default")
    p.add_argument("--run-id", default=None)
    p.add_argument("-n", type=int, default=20)

    p = sub.add_parser("session-note", help="append a session observation "
                       "(decision, lesson, progress) under a run_id")
    p.add_argument("text", nargs="?", default="",
                   help="the note (omit to read from stdin, e.g. in hooks)")
    p.add_argument("--db", default=None)
    p.add_argument("--user-id", default="default")
    p.add_argument("--run-id", default=None)
    p.add_argument("--kind", default="observation",
                   choices=["observation", "decision", "lesson", "progress"])

    p = sub.add_parser("session-end", help="close a memory session: print "
                       "a handoff markdown brief the next agent resumes from")
    p.add_argument("--db", default=None)
    p.add_argument("--user-id", default="default")
    p.add_argument("--run-id", default=None)

    p = sub.add_parser("watch-md", help="two-way live polling sync with a markdown dir")
    p.add_argument("dir", help="markdown directory to watch")
    p.add_argument("--db", default=None)
    p.add_argument("--user-id", default="default")
    p.add_argument("--interval", type=float, default=2.0)

    p = sub.add_parser("ingest", help="ingest a document, PDF, or transcript (.txt/.md/.pdf/.srt/.vtt)")
    p.add_argument("path", help="file or directory to ingest")
    p.add_argument("--db", default=None)
    p.add_argument("--user-id", default="default")

    p = sub.add_parser("hooks-install", help="install zero-config session hooks for opencode|claude|cursor")
    p.add_argument("--target", required=True, choices=["opencode", "claude", "cursor"])

    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 0

    if args.cmd == "serve":
        if getattr(args, "transport", "stdio") == "http":
            from cortexm.mcp.server import serve_http
            serve_http(args.db, host=args.host, port=args.port)
        else:
            from cortexm.mcp.server import serve
            serve(args.db)
        return 0

    if args.cmd == "watch-md":
        from cortexm.api.memory import Memory
        from cortexm.markdown_io import watch_markdown
        m = Memory(_cfg_from_args(args))
        watch_markdown(m, args.dir, user_id=args.user_id, interval_s=args.interval)
        return 0

    if args.cmd == "ingest":
        from cortexm.api.memory import Memory
        from cortexm.bridge.ingest import ingest_path
        m = Memory(_cfg_from_args(args))
        print(json.dumps(ingest_path(m, args.path, user_id=args.user_id), indent=2))
        return 0

    if args.cmd == "hooks-install":
        from pathlib import Path as _P
        import shutil as _sh
        src_dir = _P(__file__).resolve().parent.parent / "examples" / "hooks"
        if args.target == "opencode":
            dst = _P.home() / ".config" / "opencode" / "cortexm-hooks.json"
            dst.parent.mkdir(parents=True, exist_ok=True)
            _sh.copy2(src_dir / "opencode-hooks.json", dst)
            print(f"Installed OpenCode hooks -> {dst}")
        elif args.target == "claude":
            dst = _P.home() / ".claude" / "cortexm-hooks.json"
            dst.parent.mkdir(parents=True, exist_ok=True)
            _sh.copy2(src_dir / "claude-code-hooks.json", dst)
            print(f"Installed Claude Code hooks -> {dst}")
        else:
            print((src_dir / "cursor-hooks.md").read_text())
        return 0

    if args.cmd == "serve-rest":
        from cortexm.server.rest import main as rest_main
        # argparse passthrough for the REST server
        rest_argv = ["--db", args.db, "--host", args.host,
                     "--port", str(args.port)]
        if args.pii:
            rest_argv += ["--pii", args.pii]
        if args.admin_key:
            rest_argv += ["--admin-key", args.admin_key]
        if getattr(args, "sparql_port", None):
            rest_argv += ["--sparql-port", str(args.sparql_port),
                          "--sparql-host", args.sparql_host]
            if args.sparql_user_id:
                rest_argv += ["--sparql-user-id", args.sparql_user_id]
        import sys as _sys
        _sys.argv = ["contextm-serve"] + rest_argv
        rest_main()
        return 0

    if args.cmd == "keys":
        m = _memory(args)
        try:
            if args.op == "create":
                out = m.keys.create(args.role, label=args.label)
                print(json.dumps(out, indent=2))
            elif args.op == "list":
                print(json.dumps({"keys": m.keys.list_keys()}, indent=2))
            elif args.op == "revoke":
                print(json.dumps({"revoked": m.keys.revoke(args.id or "")}))
        finally:
            m.close()
        return 0

    if args.cmd == "audit":
        m = _memory(args)
        try:
            if args.op == "verify":
                print(json.dumps(m.audit_log.verify(), indent=2))
            elif args.op == "export":
                n = m.audit_log.export_jsonl(args.out)
                print(json.dumps({"exported": n, "path": args.out}))
            else:
                print(json.dumps({"events": m.audit_log.tail(args.n)}, indent=2))
        finally:
            m.close()
        return 0

    if args.cmd == "snapshot":
        m = _memory(args)
        try:
            print(json.dumps(m.governance.snapshot(args.path), indent=2))
        finally:
            m.close()
        return 0

    if args.cmd == "erase":
        m = _memory(args)
        try:
            print(json.dumps(m.governance.erase_user(args.user_id), indent=2))
        finally:
            m.close()
        return 0

    if args.cmd == "governance":
        m = _memory(args)
        try:
            if args.op == "retention":
                out = m.governance.apply_retention(args.days,
                                                    user_id=args.user_id)
            else:
                out = {"facts": m.governance.state_at(args.when or "",
                                                       user_id=args.user_id)}
            print(json.dumps(out, indent=2, default=str))
        finally:
            m.close()
        return 0

    if args.cmd == "cost":
        print(cost_report(args.memories, args.ingest_per_memory))
        return 0

    if args.cmd == "bench":
        from cortexm.bench.run import main as bench_main
        argv = ["--buckets", args.buckets]
        if args.micro:
            argv.append("--micro")
        bench_main()
        return 0

    if args.cmd == "inspect":
        return _inspect(args)

    if args.cmd == "export":
        m = _memory(args)
        try:
            if args.format == "markdown":
                out = m.export_markdown(
                    args.out, user_id=args.user_id,
                    include_inactive=args.include_inactive,
                    include_chunks=not args.no_chunks)
                print(json.dumps(out, indent=2))
        finally:
            m.close()
        return 0

    if args.cmd == "import":
        m = _memory(args)
        try:
            if args.format == "markdown":
                out = m.import_markdown(
                    args.in_dir, user_id=args.user_id,
                    strategy=args.strategy)
                print(json.dumps(out, indent=2, default=str))
        finally:
            m.close()
        return 0

    if args.cmd == "replay":
        m = _memory(args)
        try:
            out = m.replay(user_id=args.user_id, from_ts=args.from_ts,
                           to_ts=args.to_ts, n=args.n)
            print(json.dumps(out, indent=2, default=str))
        finally:
            m.close()
        return 0

    if args.cmd == "fork":
        m = _memory(args)
        try:
            out = m.fork(at_event_id=args.at_event_id,
                         new_run_id=args.new_run_id,
                         user_id=args.user_id)
            print(json.dumps({
                "new_run_id": out["new_run_id"],
                "forked_at": out["forked_at"],
                "prefix_events": out["prefix_events"],
            }, indent=2, default=str))
        finally:
            m.close()
        return 0

    if args.cmd == "creator":
        from cortexm.creator import main as creator_main
        argv = ["--db", args.db, "--user-id", args.user_id]
        if args.eval:
            argv += ["--eval", args.eval]
        return creator_main(argv)

    if args.cmd == "trajectory-view":
        from cortexm.trajectory_view import main as tv_main
        return tv_main(["--db", args.db, "--host", args.host,
                        "--port", str(args.port)])

    if args.cmd == "preload":
        m = _memory(args)
        try:
            block = m.preload_context(n=args.n, user_id=args.user_id)
            print(block)
        finally:
            m.close()
        return 0

    if args.cmd == "recall-step":
        m = _memory(args)
        try:
            out = m.recall_step(args.query, user_id=args.user_id,
                                current_step=args.current_step,
                                window=args.window, k=args.k)
            print(json.dumps(out, indent=2, default=str))
        finally:
            m.close()
        return 0

    if args.cmd == "add":
        m = _memory(args)
        try:
            out = m.add(args.text, user_id=args.user_id,
                        agent_id=args.agent_id, run_id=args.run_id)
            print(json.dumps({
                "stored": out.get("stats", {}).get("facts_inserted", 0),
                "stats": out.get("stats")}, indent=2, default=str))
        finally:
            m.close()
        return 0

    if args.cmd == "session-start":
        m = _memory(args)
        try:
            out = m.session_start(user_id=args.user_id,
                                  run_id=args.run_id, n=args.n)
            print(json.dumps(out, indent=2, default=str))
        finally:
            m.close()
        return 0

    if args.cmd == "session-note":
        text = args.text
        if not text and not sys.stdin.isatty():
            text = sys.stdin.read()
        m = _memory(args)
        try:
            out = m.session_note(text, user_id=args.user_id,
                                 run_id=args.run_id, kind=args.kind)
            print(json.dumps(out, indent=2, default=str))
        finally:
            m.close()
        return 0

    if args.cmd == "session-end":
        m = _memory(args)
        try:
            print(m.session_end(user_id=args.user_id,
                                run_id=args.run_id)["handoff"])
        finally:
            m.close()
        return 0

    m = _memory(args)
    try:
        if args.cmd == "stats":
            print(json.dumps(m.stats(), indent=2, default=str))
        elif args.cmd == "verify":
            print(json.dumps(m.verify_integrity(), indent=2, default=str))
        elif args.cmd == "consolidate":
            print(json.dumps(m.consolidate(
                dry_run=getattr(args, "dry_run", False),
                lifecycle=not getattr(args, "no_lifecycle", False),
                dreaming=not getattr(args, "no_dreaming", False),
                run_cognition=not getattr(args, "no_cognition", False),
                user_id=getattr(args, "user_id", None),
            ), indent=2, default=str))
        elif args.cmd == "export-schema":
            print(json.dumps(m.export_schema_report(), indent=2, default=str))
        elif args.cmd == "migrate":
            from cortexm.migrate.importers import MIGRATORS
            out = MIGRATORS[args.source](m, args.path, user_id=args.user_id)
            print(json.dumps(out, indent=2))
        elif args.cmd == "git":
            if args.op == "log":
                for c in m.log():
                    print(f"{c['id'][:8]} {c['ts']} {c['message']} "
                          f"({json.loads(c['parents'])})")
            elif args.op == "branches":
                for b in m.branches():
                    print(f"{b['name']}: {b['head'][:8]}")
            elif args.op == "diff":
                if len(args.rest) < 2:
                    print("usage: cortexm git diff <commitA> <commitB>")
                    return 2
                print(json.dumps(m.diff(args.rest[0], args.rest[1]),
                                 indent=2))
            elif args.op == "blame":
                if not args.rest:
                    print("usage: cortexm git blame <subject> [relation]")
                    return 2
                rel = args.rest[1] if len(args.rest) > 1 else None
                for row in m.blame(args.rest[0], rel):
                    print(f"{row['commit'][:8] if row['commit'] else '--------'} "
                          f"{row['recorded_at'][:10]} {row['fact']} "
                          f"{'[active]' if row['active'] else '[retired]'}")
        return 0
    finally:
        m.close()


def cost_report(memories: int, competitor_per_memory: float) -> str:
    """The μ=0 cost asymmetry (Section: MOAT 6)."""
    ours = memories * 0.00001      # deterministic CPU-only ingest
    theirs = memories * competitor_per_memory
    lines = [
        "Context-M μ=0 Cost Calculator",
        "============================",
        f"memories:                 {memories:,}",
        f"cortex-m ingest (CPU):    ${ours:,.2f}",
        f"LLM-in-loop ingest:       ${theirs:,.2f}",
        f"cost advantage:           {theirs / max(ours, 1e-9):,.0f}x",
        "",
        "storage tiers (per million memories):",
        "  int8   770 MB  baseline",
        "  binary  96 MB  edge (Raspberry Pi 5 → 10M memories)",
        "  rabitq  96 MB  ultra-edge",
        "  pq       8 MB  cloud",
    ]
    return "\n".join(lines)


def _inspect(args) -> int:
    """`cortexm inspect` — memory inspection UI (Reddit ≥10 mentions
    for "UI"/"dashboard"/"viewer"/"inspect" across r/LocalLLaMA +
    r/LangChain + r/agi + r/ClaudeCode, 2026-08-29 deep dive).

    Dumps facts, chunks, and the recent audit tail for a given
    (user_id, agent_id, run_id) scope as pretty JSON. Lean, no
    external deps, no web server. Power users can pipe to `jq` or
    a TUI viewer; non-power users get a readable dump.

    Output sections:
      - summary: counts of facts/chunks/events
      - facts: list of fact dicts (subject, relation, value, valid_from,
              valid_to, learned_at, confidence, source_id, source_snippet)
      - chunks: list of chunk dicts (id, text[:200], created_at, n_facts)
      - audit: list of recent audit events (id, ts, kind, payload summary)
    """
    from cortexm.api.memory import Memory
    from cortexm.config import Config
    cfg = Config.from_env()
    if getattr(args, "db", None):
        cfg.db_path = args.db
    m = Memory(cfg)
    try:
        store = m.store
        user_id = args.user_id
        agent_id = args.agent_id
        run_id = args.run_id
        limit = max(1, min(args.limit, 1000))

        # 1. facts
        facts: list[dict] = []
        if args.what in ("facts", "all"):
            for f in store.query_facts(user_id=user_id,
                                       agent_id=agent_id,
                                       run_id=run_id,
                                       active=True):
                snippet = ""
                if f.source_id:
                    chunk = store.get_chunk(f.source_id)
                    if chunk and chunk.get("text"):
                        snippet = chunk["text"][:160]
                facts.append({
                    "id": f.id,
                    "subject": f.subject,
                    "relation": f.relation,
                    "value": f.value,
                    "valid_from": str(f.valid_from),
                    "valid_to": str(f.valid_to) if f.valid_to else None,
                    "learned_at": str(getattr(f, "learned_at", "") or ""),
                    "confidence": float(getattr(f, "confidence", 0.0) or 0.0),
                    "source_id": f.source_id or "",
                    "source_snippet": snippet,
                })
                if len(facts) >= limit:
                    break

        # 2. chunks
        chunks: list[dict] = []
        if args.what in ("chunks", "all"):
            try:
                for c in store.chunks_for_scope(user_id=user_id,
                                                agent_id=agent_id,
                                                run_id=run_id):
                    c_facts = store.facts_for_chunk(c["id"],
                                                    active_only=True)
                    chunks.append({
                        "id": c["id"],
                        "text": (c.get("text") or "")[:200],
                        "created_at": str(c.get("created_at", "") or ""),
                        "agent_id": c.get("agent_id"),
                        "run_id": c.get("run_id"),
                        "n_facts": len(c_facts),
                    })
                    if len(chunks) >= limit:
                        break
            except Exception as e:
                chunks.append({"error": f"chunks_for_scope failed: {e}"})

        # 3. audit tail
        audit: list[dict] = []
        if args.what in ("audit", "all"):
            try:
                for ev in m.audit_log.tail(limit):
                    # payload may be JSON string or dict
                    payload = ev.get("meta") or ev.get("payload")
                    if isinstance(payload, str):
                        try:
                            payload = json.loads(payload)
                        except Exception:
                            pass
                    audit.append({
                        "id": ev.get("seq", ev.get("id", "")),
                        "ts": ev.get("ts", ""),
                        "kind": ev.get("action", ev.get("kind", "")),
                        "user_id": ev.get("resource", ev.get("user_id", "")),
                        "payload_summary": (str(payload)[:200]
                                             if payload else ""),
                    })
            except Exception as e:
                audit.append({"error": f"audit_log.tail failed: {e}"})

        out = {
            "scope": {
                "user_id": user_id,
                "agent_id": agent_id,
                "run_id": run_id,
            },
            "summary": {
                "facts": len(facts),
                "chunks": len(chunks),
                "audit_events": len(audit),
                "limit": limit,
            },
            "facts": facts,
            "chunks": chunks,
            "audit": audit,
        }

        if args.format == "text":
            print(f"=== cortexm inspect ===")
            print(f"scope: user={user_id} agent={agent_id} run={run_id}")
            print(f"facts: {len(facts)}  chunks: {len(chunks)}  "
                  f"audit: {len(audit)}")
            print("\n--- facts ---")
            for f in facts:
                print(f"  [{f['id'][:8]}] ({f['subject']} {f['relation']} "
                      f"{f['value']}) conf={f['confidence']:.2f} "
                      f"src={f['source_id'][:8]}")
                if f["source_snippet"]:
                    print(f"      …{f['source_snippet'][:120]}")
            print("\n--- chunks ---")
            for c in chunks:
                print(f"  [{c['id'][:8]}] n_facts={c['n_facts']} "
                      f"{c['text'][:120]}")
            print("\n--- audit (recent) ---")
            for ev in audit:
                print(f"  [{ev['id'][:8]}] {ev['ts']} {ev['kind']} "
                      f"user={ev['user_id']}")
        else:
            print(json.dumps(out, indent=2, default=str))
        return 0
    finally:
        m.close()


if __name__ == "__main__":
    sys.exit(main())
