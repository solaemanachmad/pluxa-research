# Pluxa Research

Research domain extension for Pluxa. Aggregates academic paper search, PDF knowledge base retrieval, code and dataset references, cross-client memory notes, and academic writing behind a single MCP endpoint and management API.

Managed through the **Research** workspace in Pluxa Console.

## Capabilities

- **Literature discovery** — Search deduplicated papers across OpenAlex, Semantic Scholar, and arXiv, or verify metadata by DOI via CrossRef.
- **Knowledge base** — Ingest arXiv papers, public PDF URLs, or uploaded PDFs into PostgreSQL and `pgvector` for semantic and keyword search.
- **References & datasets** — Link GitHub repositories, HuggingFace models, Kaggle datasets, and documentation pages to projects and papers.
- **Shared memory** — Maintain persistent project notes synchronized between Pluxa Console and every connected AI client.
- **Academic writing** — Generate literature review matrices, BibTeX bibliographies, experiment tables, and LaTeX manuscripts for IEEE, Springer, and Elsevier.

## MCP Tools

When registered in Pluxa under the `research` slug, tools are exposed with the `research-` prefix:

| Tool | Purpose |
| :--- | :--- |
| `find` | Search OpenAlex, Semantic Scholar, and arXiv, or resolve a DOI |
| `ingest` | Ingest an arXiv paper, public PDF URL, or stored file into the knowledge base |
| `papers` | List, inspect, review, or delete stored papers |
| `kb` | Search ingested PDF chunks semantically or by keyword |
| `refs` | Manage code, model, and dataset references |
| `cite` | Export verified BibTeX for a paper, DOI, arXiv ID, or project |
| `docs` | Fetch current library documentation via Context7 or PyPI |
| `fetch` | Retrieve public web pages and documentation with SSRF protection |
| `notes` | Read and write shared project notes and context |
| `datasets` | Manage the research dataset catalog |
| `write` | Generate literature matrices, tables, LaTeX manuscripts, or run syntax checks |
| `backup` | Export a portable JSON snapshot of a project |

## Management API

Pluxa Core proxies authenticated Console requests to `/api/research/*` using the extension bearer token:

- `GET /api/research/overview`
- `GET / POST / DELETE /api/research/projects`
- `GET / POST / PATCH / DELETE /api/research/papers`, `/papers/search`, `/papers/ingest`, `/papers/upload`, `/papers/{id}/bibtex`
- `POST /api/research/kb/search`
- `GET / POST / DELETE /api/research/refs`
- `GET / POST / DELETE /api/research/datasets`
- `GET / POST / PATCH / DELETE /api/research/notes`
- `POST /api/research/write`

## Deployment

### With Pluxa Core

```bash
cp .env.example .env
docker compose -f compose.pluxa.yml up -d --build
```

Attach the service in Pluxa Core under **Integrations → MCP** using `http://pluxa-research:8000/mcp` or `https://research.pluxa.tech/mcp` with your `HUB_TOKEN`.

### Standalone

```bash
cp .env.example .env
docker compose up -d --build
```

Verify with `GET /health`.

## Development

```bash
pip install -r hub/requirements.txt
python -m unittest discover -s tests -v
```
