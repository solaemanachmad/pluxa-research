"""Academic paper search across OpenAlex, Semantic Scholar, arXiv, and CrossRef + BibTeX export."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

import httpx

from hub.config import get_settings


def _truncate(text: str, max_len: int = 320) -> str:
    clean = " ".join((text or "").split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 3].rstrip() + "..."


def normalize_arxiv_id(raw: str) -> str:
    """Extract canonical arXiv identifier (e.g. '2401.12345' or 'hep-th/9901001') from ID or URL."""
    s = (raw or "").strip()
    s = re.sub(r"^https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/", "", s, flags=re.IGNORECASE)
    s = re.sub(r"^arxiv:", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\.pdf$", "", s, flags=re.IGNORECASE)
    return s.strip().strip("/")


def reconstruct_openalex_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    """Reconstruct plain text abstract from OpenAlex abstract_inverted_index."""
    if not inverted_index or not isinstance(inverted_index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, idxs in inverted_index.items():
        if not isinstance(idxs, list):
            continue
        for pos in idxs:
            if isinstance(pos, int):
                positions.append((pos, word))
    if not positions:
        return ""
    positions.sort(key=lambda item: item[0])
    return " ".join(word for _, word in positions)


async def search_openalex(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Query OpenAlex works API (free, generous rate limit, rich open-access PDF metadata)."""
    settings = get_settings()
    params = {
        "search": query,
        "per-page": max(1, min(limit, 20)),
        "mailto": settings.crossref_email,
    }
    headers = {"User-Agent": f"pluxa-research/0.2 (mailto:{settings.crossref_email})"}
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get("https://api.openalex.org/works", params=params, headers=headers)
        resp.raise_for_status()
        items = resp.json().get("results", [])

    results = []
    for item in items:
        authors = [
            (a.get("author") or {}).get("display_name", "")
            for a in (item.get("authorships") or [])[:4]
        ]
        authors = [a for a in authors if a]
        raw_doi = (item.get("doi") or "").removeprefix("https://doi.org/").removeprefix("http://doi.org/")
        oa = item.get("open_access") or {}
        best_loc = item.get("best_oa_location") or {}
        pdf_url = best_loc.get("pdf_url") or oa.get("oa_url") or ""
        primary_loc = item.get("primary_location") or {}
        landing_url = primary_loc.get("landing_page_url") or item.get("id") or ""
        venue = ((primary_loc.get("source") or {}).get("display_name")) or ""
        abstract = reconstruct_openalex_abstract(item.get("abstract_inverted_index"))
        results.append(
            {
                "source": "openalex",
                "title": item.get("display_name") or item.get("title") or "",
                "authors": ", ".join(authors),
                "year": item.get("publication_year"),
                "venue": venue,
                "citations": item.get("cited_by_count", 0),
                "doi": raw_doi,
                "arxiv_id": "",
                "url": landing_url,
                "pdf_url": pdf_url,
                "abstract": _truncate(abstract),
            }
        )
    return results


async def search_semantic(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Query Semantic Scholar Graph API and return compact paper metadata."""
    settings = get_settings()
    headers = {"User-Agent": f"pluxa-research/0.2 (mailto:{settings.crossref_email})"}
    if settings.semantic_scholar_key:
        headers["x-api-key"] = settings.semantic_scholar_key

    params = {
        "query": query,
        "limit": max(1, min(limit, 20)),
        "fields": "title,authors,year,venue,citationCount,externalIds,url,openAccessPdf,abstract",
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(
            "https://api.semanticscholar.org/graph/v1/paper/search",
            params=params,
            headers=headers,
        )
        resp.raise_for_status()
        data = resp.json().get("data", [])

    results = []
    for item in data:
        authors = [a.get("name", "") for a in item.get("authors", [])[:4]]
        ext = item.get("externalIds") or {}
        arxiv_id = normalize_arxiv_id(ext.get("ArXiv", ""))
        oa_pdf = (item.get("openAccessPdf") or {}).get("url") or ""
        if not oa_pdf and arxiv_id:
            oa_pdf = f"https://arxiv.org/pdf/{arxiv_id}.pdf"
        results.append(
            {
                "source": "semantic_scholar",
                "title": item.get("title", ""),
                "authors": ", ".join(authors),
                "year": item.get("year"),
                "venue": item.get("venue", ""),
                "citations": item.get("citationCount", 0),
                "doi": ext.get("DOI", ""),
                "arxiv_id": arxiv_id,
                "url": item.get("url", ""),
                "pdf_url": oa_pdf,
                "abstract": _truncate(item.get("abstract", "")),
            }
        )
    return results


def _parse_arxiv_atom(xml_text: str) -> list[dict[str, Any]]:
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(xml_text)
    results = []
    for entry in root.findall("atom:entry", ns):
        title = " ".join((entry.findtext("atom:title", "", ns)).split())
        summary = _truncate(entry.findtext("atom:summary", "", ns))
        published = entry.findtext("atom:published", "", ns)
        year = int(published[:4]) if len(published) >= 4 and published[:4].isdigit() else None
        url = entry.findtext("atom:id", "", ns).strip()
        arxiv_id = normalize_arxiv_id(url)
        pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf" if arxiv_id else ""
        authors = [
            (a.findtext("atom:name", "", ns) or "").strip()
            for a in entry.findall("atom:author", ns)[:6]
        ]
        results.append(
            {
                "source": "arxiv",
                "title": title,
                "authors": ", ".join(authors),
                "year": year,
                "venue": "arXiv",
                "citations": None,
                "doi": "",
                "arxiv_id": arxiv_id,
                "url": url,
                "pdf_url": pdf_url,
                "abstract": summary,
            }
        )
    return results


async def search_arxiv(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Query arXiv Atom API and return compact paper metadata including direct PDF URLs."""
    params = {
        "search_query": f"all:{query}",
        "start": 0,
        "max_results": max(1, min(limit, 20)),
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get("https://export.arxiv.org/api/query", params=params)
        resp.raise_for_status()
    return _parse_arxiv_atom(resp.text)


async def fetch_arxiv_metadata(arxiv_id: str) -> dict[str, Any]:
    """Fetch verified metadata and direct PDF URL for a single arXiv ID."""
    clean_id = normalize_arxiv_id(arxiv_id)
    if not clean_id:
        raise ValueError("Invalid arXiv ID.")
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(
            "https://export.arxiv.org/api/query",
            params={"id_list": clean_id},
        )
        resp.raise_for_status()
    entries = _parse_arxiv_atom(resp.text)
    if not entries or not entries[0].get("title"):
        raise ValueError(f"arXiv paper '{clean_id}' not found.")
    return entries[0]


def deduplicate_papers(papers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate search results across providers by DOI, arXiv ID, or normalized title."""
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for p in papers:
        doi = (p.get("doi") or "").strip().lower()
        arxiv_id = normalize_arxiv_id(p.get("arxiv_id") or "").lower()
        title_key = re.sub(r"[^a-z0-9]+", "", (p.get("title") or "").lower())
        keys = [k for k in (f"doi:{doi}" if doi else "", f"arxiv:{arxiv_id}" if arxiv_id else "", f"title:{title_key}" if title_key else "") if k]
        if any(k in seen for k in keys):
            continue
        seen.update(keys)
        unique.append(p)
    return unique


async def search_papers(query: str, limit: int = 5, source: str = "all") -> dict[str, Any]:
    """Search papers across OpenAlex, Semantic Scholar, and arXiv with graceful fallback and dedup."""
    results: list[dict[str, Any]] = []
    errors: list[str] = []

    if source in ("all", "openalex"):
        try:
            results.extend(await search_openalex(query, limit))
        except Exception as exc:
            errors.append(f"openalex: {exc}")

    if source in ("all", "semantic_scholar"):
        try:
            results.extend(await search_semantic(query, limit))
        except Exception as exc:
            errors.append(f"semantic_scholar: {exc}")

    if source in ("all", "arxiv") or (source == "all" and not results):
        try:
            results.extend(await search_arxiv(query, limit))
        except Exception as exc:
            errors.append(f"arxiv: {exc}")

    deduped = deduplicate_papers(results)
    return {
        "query": query,
        "count": len(deduped[: limit * 2]),
        "papers": deduped[: limit * 2],
        "warnings": errors,
    }


async def lookup_doi(doi: str) -> dict[str, Any]:
    """Fetch verified bibliographic metadata from CrossRef by DOI."""
    settings = get_settings()
    clean_doi = doi.strip().removeprefix("https://doi.org/").removeprefix("http://doi.org/")
    headers = {"User-Agent": f"pluxa-research/0.2 (mailto:{settings.crossref_email})"}
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(f"https://api.crossref.org/works/{clean_doi}", headers=headers)
        resp.raise_for_status()
        msg = resp.json().get("message", {})

    titles = msg.get("title") or [""]
    authors = [
        f"{a.get('given', '')} {a.get('family', '')}".strip()
        for a in msg.get("author", [])[:6]
    ]
    issued = msg.get("issued", {}).get("date-parts", [[None]])
    year = issued[0][0] if issued and issued[0] else None
    venue = (msg.get("container-title") or [""])[0]

    return {
        "doi": clean_doi,
        "title": titles[0],
        "authors": ", ".join(authors),
        "year": year,
        "venue": venue,
        "citations": msg.get("is-referenced-by-count", 0),
        "url": msg.get("URL", f"https://doi.org/{clean_doi}"),
    }


def format_bibtex(
    *,
    title: str,
    authors: str = "",
    year: int | None = None,
    venue: str = "",
    doi: str = "",
    url: str = "",
    arxiv_id: str = "",
    cite_key: str = "",
) -> str:
    """Format verified paper metadata into a clean BibTeX entry."""
    clean_title = " ".join((title or "Untitled").split())
    author_list = [a.strip() for a in (authors or "").split(",") if a.strip()]
    bib_authors = " and ".join(author_list) if author_list else "Unknown"
    if not cite_key:
        first_last = re.sub(r"[^a-z0-9]", "", (author_list[0].split()[-1] if author_list else "paper").lower()) or "paper"
        first_word = re.sub(r"[^a-z0-9]", "", (clean_title.split()[0] if clean_title.split() else "ref").lower()) or "ref"
        cite_key = f"{first_last}{year or 'nd'}{first_word}"

    entry_type = "article" if (venue and venue.lower() != "arxiv") else "misc"
    fields: list[tuple[str, str]] = [
        ("title", f"{{{clean_title}}}"),
        ("author", bib_authors),
    ]
    if year:
        fields.append(("year", str(year)))
    if venue and entry_type == "article":
        fields.append(("journal", venue))
    if doi:
        fields.append(("doi", doi))
    if arxiv_id:
        fields.append(("eprint", arxiv_id))
        fields.append(("archivePrefix", "arXiv"))
    if url:
        fields.append(("url", url))

    lines = [f"@{entry_type}{{{cite_key},"]
    for idx, (k, v) in enumerate(fields):
        comma = "," if idx < len(fields) - 1 else ""
        lines.append(f"  {k} = {{{v}}}{comma}")
    lines.append("}")
    return "\n".join(lines)
