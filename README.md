# Pluxa Research MCP (`v0.3.0`)

Official **Research Domain Hub** MCP extension for **Pluxa Core** (and standalone MCP clients).  
Instead of spinning up separate MCP servers for arXiv, OpenAlex, Semantic Scholar, CrossRef, Context7, PDF RAG, and BibTeX, **Pluxa Research** aggregates mature upstream research APIs behind **1 unified Streamable HTTP MCP endpoint (`/mcp`)** with **12 concise, single-word tools**.

## Flexible Extension Modes

- `EXTENSION_MODE=research` *(default)* — loads only the research domain plugins (`research`, `web`, `memory`, `dataset`, `writer`, `prompts`) so Pluxa Core owns machines, files, GitHub, and Kaggle compute without overlap.
- `EXTENSION_MODE=full` — loads all legacy standalone modules (`ai`, `exp`, `kaggle`, `agent`, `notify`, plus research).
- `ENABLED_PLUGINS=research,web,memory` — explicit comma-separated allowlist for custom deployments.

## Concise Single-Word MCP Tools (`research` mode)

When attached to Pluxa Core with slug `research`, each tool is exposed as `research-<tool>`:

| Tool | Public name in Pluxa | Purpose |
| :--- | :--- | :--- |
| `find` | `research-find` | Search papers across OpenAlex + Semantic Scholar + arXiv (deduplicated) or verify a DOI via CrossRef |
| `ingest` | `research-ingest` | Auto-ingest an arXiv ID/URL, public PDF URL, or storage key into PostgreSQL + `pgvector` RAG |
| `papers` | `research-papers` | Manage stored papers (`list`, `get`, `review`, `delete`) |
| `kb` | `research-kb` | Semantic RAG search over ingested PDFs |
| `refs` | `research-refs` | Save/list/delete verified code, model, and dataset references linked to papers & projects |
| `cite` | `research-cite` | Export verified BibTeX for a `paper_id`, `doi`, `arxiv_id`, or whole `project` |
| `docs` | `research-docs` | Query up-to-date library/framework docs (Context7 / PyPI) |
| `fetch` | `research-fetch` | Fetch public documentation pages or JSON APIs (with SSRF guard) |
| `notes` | `research-notes` | Persistent cross-client research notes & project context (`context`, `save`, `list`, `delete`) |
| `datasets` | `research-datasets` | Manage research dataset registry (`list`, `save`, `delete`) |
| `write` | `research-write` | Generate/validate academic outputs (`matrix`, `table`, `manuscript`, `check`) |
| `backup` | `research-backup` | Export a portable JSON snapshot of an entire project |

## Quick Start

1. Copy `.env.example` to `.env` and configure `HUB_TOKEN`, `POSTGRES_PASSWORD`, `AI_API_KEY`, and optionally `EXTENSION_MODE=research`.
2. Start the server (`docker compose up -d` or `uvicorn hub.main:app --host 0.0.0.0 --port 8080`).
3. Verify `GET /health` returns `"version": "0.3.0"` and `"mode": "research"`.
4. Connect in **Pluxa Core → Integrations → MCP → Add → Pluxa Research** using `https://<your-host>/mcp` and your Bearer token.
5. See [docs/setup.md](docs/setup.md), [docs/clients.md](docs/clients.md), and [docs/api.md](docs/api.md) for deployment details.
