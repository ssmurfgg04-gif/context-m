import json
import os
from cortexm.config import Config
from cortexm.api.memory import Memory
from cortexm.mcp.server import MCPServer
from cortexm.trace.consolidate import auto_supersede_contradictions, sweep_expired_kv
from cortexm.bridge.code_index import extract_code_facts
from cortexm.bridge.ingest import extract_document_text


def _mem(tmp_path):
    cfg = Config()
    cfg.db_path = str(tmp_path / "test.db")
    return Memory(cfg)


def test_mcp_merge_no_data_loss(tmp_path):
    m = _mem(tmp_path)
    srv = MCPServer(m)
    m.add("Jack Kimani edited the horror short film v12.", user_id="src_u")
    res = srv.handle({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "contextm_merge", "arguments": {
            "source_user": "src_u", "target_user": "dst_u", "delete_source": True
        }}
    })
    payload = json.loads(res["result"]["content"][0]["text"])
    assert payload["merged"] >= 1
    assert len(m.store.query_facts(user_id="dst_u", active=True)) >= 1
    assert len(m.store.query_facts(user_id="src_u", active=True)) == 0


def test_mcp_temporal_before_after(tmp_path):
    m = _mem(tmp_path)
    srv = MCPServer(m)
    m.add("Project started on 2026-01-01.", user_id="u1")
    for op in ("before", "after", "between"):
        res = srv.handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "contextm_temporal", "arguments": {
                "op": op, "start": "2025-01-01", "end": "2027-01-01", "user_id": "u1"
            }}
        })
        assert not res["result"].get("isError", False)


def test_core_memory_and_profile_filter(tmp_path, monkeypatch):
    m = _mem(tmp_path)
    srv = MCPServer(m)
    srv.handle({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "contextm_core_set", "arguments": {
            "block": "project", "content": "THE REFLECTION 5:00 cut", "user_id": "u1"
        }}
    })
    assert "THE REFLECTION 5:00 cut" in m.preload_context(user_id="u1")
    monkeypatch.setenv("CORTEXM_MCP_PROFILE", "core")
    tools = srv.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/list"})["result"]["tools"]
    assert len(tools) == 12


def test_auto_supersede_and_kv_sweep(tmp_path):
    from datetime import datetime, timezone
    from cortexm.trace.fact import make_fact
    m = _mem(tmp_path)
    now = datetime.now(timezone.utc)
    c = m.store.create_commit("test", n_facts=2)
    f1 = make_fact("Alice", "lives_in", "Nairobi", now=now, user_id="u1")
    f1.tx_from = "2026-01-01T00:00:00+00:00"
    f2 = make_fact("Alice", "lives_in", "Berlin", now=now, user_id="u1")
    f2.tx_from = "2026-01-02T00:00:00+00:00"
    m.store.insert_fact(f1, c)
    m.store.insert_fact(f2, c)
    sup = auto_supersede_contradictions(m.store, user_id="u1")
    assert sup >= 1
    m.store.conn.execute(
        "INSERT INTO kv (k, v) VALUES (?, ?)",
        ("fact:u1:old", json.dumps({"value": "x", "expires_at": "2020-01-01T00:00:00+00:00"}))
    )
    m.store.conn.commit()
    assert sweep_expired_kv(m.store) == 1


def test_code_index_and_ingest(tmp_path):
    pyf = tmp_path / "sample.py"
    pyf.write_text("import os\ndef hello():\n    return 1\n")
    triples = extract_code_facts(str(pyf))
    assert any("hello" in v for _, _, v in triples)
    srt = tmp_path / "clip.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:02,000\nCan you hear that?\n")
    assert "Can you hear that?" in extract_document_text(str(srt))


def test_resources_list_and_read(tmp_path):
    m = _mem(tmp_path)
    srv = MCPServer(m)
    srv.handle({
        "jsonrpc": "2.0", "id": 10, "method": "tools/call",
        "params": {"name": "contextm_core_set", "arguments": {
            "block": "rules", "content": "Always use WAL mode", "user_id": "u1"
        }}
    })
    lst = srv.handle({"jsonrpc": "2.0", "id": 11, "method": "resources/list"})["result"]["resources"]
    uris = [r["uri"] for r in lst]
    assert "contextm://core/u1/rules" in uris
    read_res = srv.handle({
        "jsonrpc": "2.0", "id": 12, "method": "resources/read",
        "params": {"uri": "contextm://core/u1/rules"}
    })["result"]["contents"][0]["text"]
    assert read_res == "Always use WAL mode"


def test_incremental_code_index_and_alias_merge(tmp_path):
    from datetime import datetime, timezone
    from cortexm.bridge.code_index import index_directory
    from cortexm.trace.consolidate import merge_entity_aliases
    from cortexm.trace.fact import make_fact
    m = _mem(tmp_path)
    (tmp_path / "a.py").write_text("def foo():\n    return bar()\n")
    r1 = index_directory(m, str(tmp_path), user_id="code")
    r2 = index_directory(m, str(tmp_path), user_id="code")
    assert r1["files_indexed"] == 1
    assert r2["skipped_unchanged"] == 1
    now = datetime.now(timezone.utc)
    c = m.store.create_commit("alias", n_facts=2)
    m.store.insert_fact(make_fact("Bob", "alias", "Bob Smith", now=now, user_id="u1"), c)
    m.store.insert_fact(make_fact("Bob", "role", "Director", now=now, user_id="u1"), c)
    assert merge_entity_aliases(m.store, user_id="u1") >= 1
