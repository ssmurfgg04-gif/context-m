# Cursor / Windsurf MCP Setup for Context-M (`cortexm`)

Add to `~/.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "cortexm": {
      "command": "cortexm",
      "args": ["serve", "--db", "~/.config/opencode/cortexm.db"],
      "env": {
        "CORTEXM_MCP_PROFILE": "core"
      }
    }
  }
}
```

Or use Streamable HTTP for shared multi-window sessions:

```bash
cortexm serve --db ~/.config/opencode/cortexm.db --transport http --port 8765
```
