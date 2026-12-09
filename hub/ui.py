"""Minimal public status page at / and /dashboard linking into Pluxa Console."""

from __future__ import annotations

import html
from typing import Any

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse

from hub.config import get_settings
from hub.server import LOADED_PLUGINS

router = APIRouter(tags=["status"])


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""))


@router.get("/dashboard")
async def redirect_dashboard() -> RedirectResponse:
    """Redirect legacy /dashboard visits to the minimal status landing page."""
    return RedirectResponse(url="/", status_code=302)


@router.get("/", response_class=HTMLResponse)
async def render_status() -> HTMLResponse:
    """Render a minimal status card linking directly to Pluxa Console."""
    settings = get_settings()
    console_url = _esc(settings.pluxa_console_url)
    mode = _esc(settings.extension_mode)
    plugins = ", ".join(LOADED_PLUGINS) or "none"

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pluxa Research</title>
<style>
  :root {{
    --bg: #0a0a0c;
    --surface: #121216;
    --border: rgba(255, 255, 255, 0.09);
    --text: #f4f4f5;
    --muted: #a1a1aa;
    --accent: #f4f4f5;
    --emerald: #34d399;
  }}
  @media (prefers-color-scheme: light) {{
    :root {{
      --bg: #fafafa;
      --surface: #ffffff;
      --border: rgba(15, 23, 42, 0.1);
      --text: #0f172a;
      --muted: #52525b;
      --accent: #0f172a;
      --emerald: #059669;
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    min-height: 100vh;
    display: grid;
    place-items: center;
    padding: 24px;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  .card {{
    width: 100%;
    max-width: 440px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 28px;
  }}
  .top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 12px;
  }}
  h1 {{
    margin: 0;
    font-size: 18px;
    font-weight: 600;
    letter-spacing: -0.02em;
  }}
  .status {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    color: var(--emerald);
    font-weight: 500;
  }}
  .dot {{
    width: 7px;
    height: 7px;
    border-radius: 999px;
    background: var(--emerald);
  }}
  p {{
    margin: 0 0 20px;
    font-size: 13.5px;
    line-height: 1.55;
    color: var(--muted);
  }}
  .meta {{
    display: grid;
    gap: 10px;
    padding: 14px 0;
    border-top: 1px solid var(--border);
    border-bottom: 1px solid var(--border);
    margin-bottom: 20px;
    font-size: 12.5px;
  }}
  .row {{
    display: flex;
    justify-content: space-between;
    gap: 16px;
  }}
  .label {{ color: var(--muted); }}
  code {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 12px;
    color: var(--text);
  }}
  .btn {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 100%;
    height: 38px;
    border-radius: 9px;
    background: var(--accent);
    color: var(--bg);
    text-decoration: none;
    font-size: 13.5px;
    font-weight: 500;
    transition: opacity 0.15s ease;
  }}
  .btn:hover {{ opacity: 0.88; }}
</style>
</head>
<body>
  <main class="card">
    <div class="top">
      <h1>Pluxa Research</h1>
      <span class="status"><span class="dot"></span>Online</span>
    </div>
    <p>Research MCP service for papers, knowledge base, references, shared notes, and academic writing. Managed through Pluxa Console.</p>
    <div class="meta">
      <div class="row"><span class="label">MCP endpoint</span><code>/mcp</code></div>
      <div class="row"><span class="label">Mode</span><code>{mode}</code></div>
      <div class="row"><span class="label">Modules</span><code>{_esc(plugins)}</code></div>
    </div>
    <a class="btn" href="{console_url}">Open in Pluxa Console</a>
  </main>
</body>
</html>"""
    return HTMLResponse(content=page)
