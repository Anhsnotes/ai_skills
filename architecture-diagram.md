# Claude Code Architecture — How Everything Connects

```
┌─────────────────────────────────────────────────────────────────────┐
│                        YOU (User)                                   │
│                                                                     │
│   "What were last month's sales?"    "Create a report"              │
│   "Summarize this code"              "/skill-creator"               │
└──────────────────────┬──────────────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    VSCode Extension                                  │
│                   (Host / MCP Client)                                │
│                                                                     │
│  ┌───────────────────────────────────────────────────────────────┐  │
│  │                     Claude (LLM)                              │  │
│  │                                                               │  │
│  │  Reads & follows          Decides which          Generates    │  │
│  │  skill instructions       tools to call          responses    │  │
│  │                                                               │  │
│  └──────┬──────────────────────┬────────────────────┬────────────┘  │
│         │                      │                    │               │
│         ▼                      ▼                    ▼               │
│  ┌─────────────┐   ┌────────────────┐   ┌───────────────────┐      │
│  │   Skills    │   │  Built-in Tools │   │   MCP Prompts     │      │
│  │  (SKILL.md) │   │                │   │   (Templates)     │      │
│  │             │   │  - Read file   │   │                   │      │
│  │  Markdown   │   │  - Edit file   │   │  Pre-built prompt │      │
│  │  instructions│  │  - Bash        │   │  templates from   │      │
│  │  that teach │   │  - Grep        │   │  MCP servers      │      │
│  │  Claude how │   │  - Web search  │   │                   │      │
│  │  to do tasks│   │  - etc.        │   │  e.g. "summarize  │      │
│  │             │   │                │   │   this table"     │      │
│  └─────────────┘   └────────────────┘   └───────────────────┘      │
│                                                                     │
│         ┌───────────────────────────────────────────┐               │
│         │            MCP Clients                     │               │
│         │   (one per connected MCP server)           │               │
│         └──────┬─────────────────┬──────────────────┘               │
└────────────────┼─────────────────┼──────────────────────────────────┘
                 │                 │
            JSON-RPC          JSON-RPC
            (stdio)           (HTTP)
                 │                 │
                 ▼                 ▼
┌────────────────────┐  ┌────────────────────┐
│   MCP Server       │  │   MCP Server       │
│   (Local)          │  │   (Remote)         │
│                    │  │                    │
│  e.g. SQL Server   │  │  e.g. Slack,       │
│  via DAB           │  │  GitHub, etc.      │
│                    │  │                    │
│  Exposes:          │  │  Exposes:          │
│  ┌──────────────┐  │  │  ┌──────────────┐  │
│  │ Tools        │  │  │  │ Tools        │  │
│  │ - query_db   │  │  │  │ - send_msg   │  │
│  │ - list_tables│  │  │  │ - read_channel│ │
│  ├──────────────┤  │  │  ├──────────────┤  │
│  │ Resources    │  │  │  │ Resources    │  │
│  │ - schemas    │  │  │  │ - channels   │  │
│  ├──────────────┤  │  │  ├──────────────┤  │
│  │ Prompts      │  │  │  │ Prompts      │  │
│  │ - templates  │  │  │  │ - templates  │  │
│  └──────────────┘  │  │  └──────────────┘  │
│         │          │  │         │          │
│         ▼          │  │         ▼          │
│  ┌──────────────┐  │  │  ┌──────────────┐  │
│  │  Database    │  │  │  │  External API │  │
│  │  (SQL Server)│  │  │  │  (Slack, etc.)│  │
│  └──────────────┘  │  │  └──────────────┘  │
└────────────────────┘  └────────────────────┘


## Data Flow Example

 User: "What were last month's sales?"
  │
  ├─1─► VSCode sends message + tool definitions to Claude
  │
  ├─2─► Claude reads relevant Skill (if any) for guidance
  │
  ├─3─► Claude decides: "I need to call query_database tool"
  │     (outputs JSON, does NOT execute anything)
  │
  ├─4─► VSCode routes tool call to SQL MCP Server
  │
  ├─5─► MCP Server executes query against database
  │
  ├─6─► Results flow back: DB → MCP Server → VSCode → Claude
  │
  └─7─► Claude generates final answer: "Last month's sales were $142,000"


## Where Things Live

 ~/.claude/
 ├── skills/              # Global skills (SKILL.md files)
 ├── plugins/             # Installed plugins (skills + MCPs)
 └── settings.json        # MCP server configs, permissions

 .claude/                 # Project-level
 ├── skills/              # Project-specific skills
 └── settings.json        # Project-specific MCP configs

 MCP Servers              # Run anywhere
 ├── Local (stdio)        # Claude Code spawns the process
 └── Remote (HTTP)        # You host it, Claude connects via URL
```
