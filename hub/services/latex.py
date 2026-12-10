"""Sandboxed LaTeX PDF compilation, reviewer email parsing, and rebuttal export."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any


def compiler_status() -> dict[str, Any]:
    """Report whether local LaTeX compilation binaries are installed."""
    latexmk = shutil.which("latexmk") or ""
    pdflatex = shutil.which("pdflatex") or ""
    bibtex = shutil.which("bibtex") or ""
    available = bool(pdflatex)
    engine = "latexmk+pdflatex" if (latexmk and pdflatex) else ("pdflatex" if pdflatex else "unavailable")
    return {
        "available": available,
        "engine": engine,
        "latexmk": bool(latexmk),
        "pdflatex": bool(pdflatex),
        "bibtex": bool(bibtex),
    }


_FILE_LINE_ERR = re.compile(r"^(?:\./)?[^:\s]+\.tex:\d+:\s*.+")


def extract_latex_errors(log_text: str, max_items: int = 12) -> list[str]:
    """Extract concise human-readable error lines from a pdflatex/latexmk log."""
    lines = log_text.splitlines()
    errors: list[str] = []
    i = 0
    while i < len(lines) and len(errors) < max_items:
        line = lines[i].strip()
        if line.startswith("!"):
            snippet = line
            if i + 1 < len(lines):
                nxt = lines[i + 1].strip()
                if nxt.startswith("l.") or nxt:
                    snippet = f"{line} — {nxt}"
            if snippet not in errors:
                errors.append(snippet)
        elif _FILE_LINE_ERR.match(line):
            if line not in errors:
                errors.append(line)
        elif "LaTeX Error:" in line or "Fatal error occurred" in line or "Emergency stop" in line:
            if line not in errors:
                errors.append(line)
        i += 1
    return errors


async def compile_latex(
    tex_source: str,
    bibtex_source: str = "",
    timeout_sec: int = 45,
) -> dict[str, Any]:
    """Compile LaTeX source into a PDF inside an isolated temp directory with shell-escape disabled."""
    if not tex_source or not tex_source.strip():
        return {"ok": False, "error": "LaTeX source is empty.", "errors": ["LaTeX source is empty."], "log": ""}

    status = compiler_status()
    if not status["available"]:
        return {
            "ok": False,
            "error": "LaTeX compiler (pdflatex) is not installed on this server.",
            "errors": ["pdflatex binary not found."],
            "log": "",
        }

    with tempfile.TemporaryDirectory(prefix="pluxa-tex-") as tmp_dir:
        work = Path(tmp_dir)
        (work / "main.tex").write_text(tex_source, encoding="utf-8")
        has_bib = bool(bibtex_source and bibtex_source.strip())
        (work / "references.bib").write_text(bibtex_source if has_bib else "", encoding="utf-8")
        has_cite = bool(re.search(r"\\(?:cite|nocite|parencite|textcite)[a-zA-Z]*\*?(?:\[[^\]]*\])*\{", tex_source))
        use_bibtex = has_bib and has_cite

        env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": tmp_dir,
            "TEXMFVAR": tmp_dir,
            "openin_any": "p",
            "openout_any": "p",
        }

        if status["latexmk"]:
            cmd = [
                "latexmk",
                "-pdf",
                "-bibtex" if use_bibtex else "-bibtex-",
                "-interaction=nonstopmode",
                "-halt-on-error",
                "-no-shell-escape",
                "-file-line-error",
                "main.tex",
            ]
        else:
            cmd = [
                "pdflatex",
                "-interaction=nonstopmode",
                "-halt-on-error",
                "-no-shell-escape",
                "-file-line-error",
                "main.tex",
            ]

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=tmp_dir,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except Exception:
                pass
            return {
                "ok": False,
                "error": f"LaTeX compilation timed out after {timeout_sec}s.",
                "errors": [f"Compilation exceeded {timeout_sec}s limit."],
                "log": "",
            }
        except Exception as exc:
            return {
                "ok": False,
                "error": f"Failed to execute compiler: {exc}",
                "errors": [str(exc)],
                "log": "",
            }

        stdout = stdout_b.decode("utf-8", errors="replace")
        stderr = stderr_b.decode("utf-8", errors="replace")
        log_path = work / "main.log"
        tex_log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
        combined_log = (tex_log or stdout or stderr)[-12000:]
        pdf_path = work / "main.pdf"

        if proc.returncode == 0 and pdf_path.exists():
            pdf_bytes = pdf_path.read_bytes()
            return {
                "ok": True,
                "pdf_bytes": pdf_bytes,
                "size_bytes": len(pdf_bytes),
                "engine": status["engine"],
                "log": combined_log[-3000:],
            }

        errors = extract_latex_errors(tex_log or stdout or stderr)
        return {
            "ok": False,
            "error": errors[0] if errors else f"LaTeX exited with code {proc.returncode}.",
            "errors": errors or [f"Compiler exited with status {proc.returncode}."],
            "log": combined_log,
        }


# ------------------------------------------------------------------
# Reviewer Email / Decision Letter Parser & Rebuttal Generator
# ------------------------------------------------------------------

_REVIEWER_HEADER = re.compile(
    r"^\s*(?:[-=*#]+\s*)?(?:(reviewer\s*#?\s*\d+|associate\s+editor|editor(?:-in-chief)?|meta[- ]?reviewer|area\s+chair)\b[^\n:]*:?)\s*$",
    re.IGNORECASE,
)

_ITEM_PREFIX = re.compile(
    r"^\s*(?:(?:Q|C|R\d+[.-]|Comment\s*|Point\s*|Major\s*|Minor\s*)?\d+[.):\]]|[-*•])\s+(.+)$",
    re.IGNORECASE,
)

_DEADLINE_ISO = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_DEADLINE_TEXT = re.compile(
    r"\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+20\d{2}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+20\d{2})\b",
    re.IGNORECASE,
)


def _infer_category_and_severity(text: str) -> tuple[str, str]:
    low = text.lower()
    if any(k in low for k in ("ablation", "baseline", "benchmark", "dataset", "experiment", "metric", "table", "evaluation", "compare", "comparison")):
        category = "experiment"
    elif any(k in low for k in ("equation", "proof", "algorithm", "architecture", "method", "formulation", "complexity", "hyperparameter")):
        category = "methodology"
    elif any(k in low for k in ("typo", "grammar", "writing", "figure", "caption", "formatting", "clarity", "notation", "reference", "citation")):
        category = "writing"
    else:
        category = "other"

    if any(k in low for k in ("minor", "typo", "grammar", "formatting", "caption", "polish", "small")):
        severity = "minor"
    elif any(k in low for k in ("suggest", "consider", "could also", "optional", "would be nice")):
        severity = "suggestion"
    else:
        severity = "major"
    return category, severity


def parse_reviewer_email(raw_text: str, default_round: str = "R1") -> dict[str, Any]:
    """Deterministically extract reviewer comments and optional deadline from a journal/conference email."""
    text = (raw_text or "").replace("\r\n", "\n").strip()
    if not text:
        return {"deadline": "", "comments": []}

    deadline = ""
    iso_m = _DEADLINE_ISO.search(text)
    if iso_m:
        deadline = iso_m.group(1)
    else:
        txt_m = _DEADLINE_TEXT.search(text)
        if txt_m:
            deadline = txt_m.group(1)

    has_reviewer_headers = any(_REVIEWER_HEADER.match(ln.strip()) for ln in text.split("\n"))
    seen_reviewer_header = not has_reviewer_headers
    current_reviewer = "Reviewer 1"
    extracted: list[dict[str, Any]] = []
    buffer_lines: list[str] = []

    def flush_buffer() -> None:
        nonlocal buffer_lines
        joined = " ".join(line.strip() for line in buffer_lines if line.strip()).strip()
        buffer_lines = []
        if not seen_reviewer_header or len(joined) < 12:
            return
        low = joined.lower()
        if any(
            skip in low
            for skip in (
                "dear author",
                "sincerely,",
                "kind regards",
                "best regards",
                "thank you for submitting",
                "please submit your",
            )
        ) or low.startswith(("deadline", "due date", "subject:")):
            return
        cat, sev = _infer_category_and_severity(joined)
        extracted.append(
            {
                "round": default_round or "R1",
                "reviewer": current_reviewer,
                "category": cat,
                "severity": sev,
                "comment": joined,
            }
        )

    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line:
            flush_buffer()
            continue

        hdr = _REVIEWER_HEADER.match(line)
        if hdr:
            flush_buffer()
            seen_reviewer_header = True
            label = re.sub(r"\s+", " ", hdr.group(1)).strip().title()
            label = re.sub(r"Reviewer\s*#\s*(\d+)", r"Reviewer \1", label, flags=re.IGNORECASE)
            current_reviewer = label
            continue

        item_m = _ITEM_PREFIX.match(line)
        if item_m:
            flush_buffer()
            buffer_lines.append(item_m.group(1).strip())
            continue

        buffer_lines.append(line)

    flush_buffer()
    return {"deadline": deadline, "comments": extracted}


def _escape_latex_rebuttal(val: str) -> str:
    s = str(val or "")
    for ch, repl in (("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"), ("$", r"\$"), ("#", r"\#"), ("_", r"\_"), ("{", r"\{"), ("}", r"\}")):
        s = s.replace(ch, repl)
    return s


def build_rebuttal(
    manuscript: dict[str, Any],
    comments: list[dict[str, Any]],
    fmt: str = "markdown",
) -> dict[str, Any]:
    """Build a structured Point-by-Point Response to Reviewers document in Markdown or LaTeX."""
    title = manuscript.get("title") or "Untitled Manuscript"
    venue = manuscript.get("venue") or "the journal / conference"
    rnd = manuscript.get("round") or "R1"

    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in comments:
        rev = item.get("reviewer") or "Reviewer 1"
        grouped.setdefault(rev, []).append(item)

    addressed_count = sum(1 for c in comments if (c.get("status") or "").lower() == "addressed")

    if fmt.strip().lower() == "latex":
        lines = [
            r"\documentclass[11pt]{article}",
            r"\usepackage[margin=1in]{geometry}",
            r"\usepackage{enumitem}",
            r"\usepackage{xcolor}",
            r"\usepackage{hyperref}",
            r"\begin{document}",
            f"\\section*{{Response to Reviewers ({_escape_latex_rebuttal(rnd)})}}",
            f"\\textbf{{Manuscript:}} {_escape_latex_rebuttal(title)}\\\\",
            f"\\textbf{{Venue:}} {_escape_latex_rebuttal(venue)}\\\\[1em]",
            "Dear Editor and Reviewers,",
            "",
            "We sincerely thank the editorial board and reviewers for their constructive feedback. "
            "Below we provide a point-by-point response detailing all revisions made to the manuscript.",
            "",
        ]
        for rev, items in grouped.items():
            lines.append(f"\\subsection*{{{_escape_latex_rebuttal(rev)}}}")
            lines.append(r"\begin{enumerate}[leftmargin=*]")
            for c in items:
                lines.append(f"  \\item \\textbf{{Comment:}} {_escape_latex_rebuttal(c.get('comment', ''))}")
                resp = c.get("response") or "(Response pending)"
                lines.append(f"  \\\\\\textbf{{Response:}} {_escape_latex_rebuttal(resp)}")
                if c.get("changes_made"):
                    lines.append(f"  \\\\\\textbf{{Changes Made:}} {_escape_latex_rebuttal(c['changes_made'])}")
                if c.get("evidence_ref"):
                    lines.append(f"  \\\\\\textbf{{Evidence:}} \\texttt{{{_escape_latex_rebuttal(c['evidence_ref'])}}}")
            lines.append(r"\end{enumerate}")
            lines.append("")
        lines.append(r"\end{document}")
        content = "\n".join(lines)
    else:
        lines = [
            f"# Response to Reviewers ({rnd})",
            "",
            f"**Manuscript:** {title}  ",
            f"**Venue:** {venue}  ",
            f"**Progress:** {addressed_count}/{len(comments)} comments addressed",
            "",
            "Dear Editor and Reviewers,",
            "",
            "We sincerely thank the editorial board and reviewers for their insightful comments. "
            "Below is our point-by-point response summarizing the revisions made to the manuscript.",
            "",
        ]
        for rev, items in grouped.items():
            lines.append(f"## {rev}")
            lines.append("")
            for idx, c in enumerate(items, start=1):
                lines.append(f"### Comment {idx}")
                lines.append(f"> {c.get('comment', '')}")
                lines.append("")
                lines.append(f"**Response:** {c.get('response') or '_Pending response_'}")
                if c.get("changes_made"):
                    lines.append(f"\n**Changes made:** {c['changes_made']}")
                if c.get("evidence_ref"):
                    lines.append(f"\n**Evidence:** `{c['evidence_ref']}`")
                lines.append("")
        content = "\n".join(lines)

    return {
        "manuscript_id": manuscript.get("id"),
        "title": title,
        "round": rnd,
        "format": fmt,
        "total_comments": len(comments),
        "addressed_comments": addressed_count,
        "content": content,
    }
