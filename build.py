#!/usr/bin/env python3
"""Static site generator for Obsidian Electromagnetism & Control Systems notes.
Styled after academic publications (Manubot / Booktabs typography)."""

import argparse
import html
import os
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import quote

WORKSPACE = Path(__file__).resolve().parent.parent
VAULT_STUDY = WORKSPACE / "聚會筆記" / "讀書"
VAULT_ATTACHMENTS = WORKSPACE / "聚會筆記" / "attachments"
OUT_DIR = Path(__file__).resolve().parent
ASSETS_DIR = OUT_DIR / "assets"

# Optional subject-level metadata (chapters are always auto-discovered from filenames & H1 headings)
DEFAULT_SUBJECTS = ["電磁學", "控制系統", "電力電子", "工程數學", "微積分"]
SUBJECT_META = {
    "電磁學": {"id": "em", "en": "Electromagnetics"},
    "控制系統": {"id": "cs", "en": "Control Systems"},
    "電力電子": {"id": "pe", "en": "Power Electronics"},
    "工程數學": {"id": "math", "en": "Engineering Mathematics"},
    "微積分": {"id": "calc", "en": "Calculus"},
}


def parse_chapter_meta(md_path: Path, fallback_idx: int) -> tuple:
    """Extract (sort_key, slug, num_str, zh_title, en_title, md_path) from filename & H1 without YAML."""
    stem = md_path.stem
    lines = md_path.read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    h1_raw = ""
    for line in lines:
        if line.strip().startswith("# "):
            h1_raw = line.strip()[2:].strip()
            break

    h1_clean = re.sub(r"==[🔴🟢🟡🔵🟠🟣]?(.*?)==", r"\1", h1_raw).strip()

    # Detect chapter number from filename (e.g. "電磁學 Ch4" -> 4) or H1 ("Chapter 4：...")
    m_ch = re.search(r"Ch(?:apter)?\s*(\d+)", stem, re.I) or re.search(r"Chapter\s*(\d+)", h1_clean, re.I)
    if m_ch:
        ch_num = int(m_ch.group(1))
        sort_key = (0, ch_num, stem)
        slug = f"ch{ch_num}"
        num_str = f"{ch_num:02d}"
    else:
        sort_key = (1, fallback_idx, stem)
        slug = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-") or f"note-{fallback_idx}"
        num_str = f"{fallback_idx:02d}"

    # Split H1 into Chinese title and English subtitle: "Chapter 4：靜電學 - Electrostatics"
    zh_part, en_part = h1_clean, ""
    if " - " in h1_clean:
        zh_part, en_part = h1_clean.split(" - ", 1)
    zh_part = re.sub(r"^Chapter\s*\d+\s*[：:]\s*", "", zh_part, flags=re.I).strip() or stem
    en_part = en_part.strip()
    return (sort_key, slug, num_str, zh_part, en_part, md_path)


def discover_courses(subject_names: list[str] | None = None) -> list[dict]:
    """Auto-discover subjects and chapters from VAULT_STUDY without hardcoded chapter lists."""
    if not subject_names:
        candidates = [d.name for d in sorted(VAULT_STUDY.iterdir()) if d.is_dir()]
    else:
        candidates = subject_names

    courses = []
    for name in candidates:
        sdir = VAULT_STUDY / name
        if not sdir.is_dir():
            print(f"[WARN] Subject folder not found: {sdir}", file=sys.stderr)
            continue
        md_files = sorted(sdir.glob("*.md"))
        if not md_files:
            continue
        meta = SUBJECT_META.get(name, {})
        cid = meta.get("id") or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or f"course-{len(courses)+1}"
        parsed = [parse_chapter_meta(p, idx) for idx, p in enumerate(md_files, 1)]
        parsed.sort(key=lambda x: x[0])
        chapters = [(slug, num, zh, en, path) for _, slug, num, zh, en, path in parsed]
        courses.append(
            {
                "id": cid,
                "name": name,
                "en": meta.get("en", name),
                "chapters": chapters,
            }
        )
    return courses


def validate_notes(courses: list[dict]) -> list[str]:
    """Verify Vault rules: no YAML frontmatter, H1 on line 1, balanced math, valid image embeds."""
    errors = []
    for c in courses:
        for _, _, _, _, md_path in c["chapters"]:
            text = md_path.read_text(encoding="utf-8")
            lines = text.splitlines()
            if not lines or lines[0].strip() == "---":
                errors.append(f"{md_path.name}: YAML frontmatter is not allowed")
            elif not lines[0].startswith("# "):
                errors.append(f"{md_path.name}: first line must be an H1 heading (# ...)")
            if "\\(" in text or "\\)" in text:
                errors.append(f"{md_path.name}: contains forbidden \\( or \\) math delimiter")
            if "\u200b" in text:
                errors.append(f"{md_path.name}: contains zero-width space (\\u200b)")
            if "＝" in text:
                errors.append(f"{md_path.name}: contains full-width equals sign (＝)")
            blocks = text.split("$$")
            if len(blocks) % 2 != 1:
                errors.append(f"{md_path.name}: unbalanced $$ display math blocks")
            else:
                for idx in range(0, len(blocks), 2):
                    if blocks[idx].count("$") % 2 != 0:
                        errors.append(f"{md_path.name}: unbalanced inline $ math")
                        break
            for m in re.finditer(r"!\[\[([^\]]+)\]\]", text):
                fname = m.group(1).split("|", 1)[0].strip()
                if not (VAULT_ATTACHMENTS / fname).exists():
                    errors.append(f"{md_path.name}: missing attachment '{fname}'")
    return errors

CALLOUT_META = {
    "info": ("", "callout-info"),
    "tip": ("", "callout-tip"),
    "note": ("", "callout-note"),
    "warning": ("", "callout-warning"),
}

HIGHLIGHT_MAP = {
    "🔴": "hl-red",
    "🟢": "hl-green",
    "🟡": "hl-yellow",
    "🔵": "hl-blue",
    "🟠": "hl-orange",
    "🟣": "hl-purple",
}


def strip_obsidian_markup(text: str) -> str:
    text = re.sub(r"==[🔴🟢🟡🔵🟠🟣]?(.*?)==", r"\1", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    return text.strip()


def convert_inline(text: str, asset_prefix: str, copied_assets: set) -> str:
    """Convert inline Markdown + Obsidian syntax while protecting LaTeX & inline code."""
    placeholders = []

    def store(rendered: str) -> str:
        idx = len(placeholders)
        placeholders.append(rendered)
        return f"\x00PH{idx}\x00"

    def repl_code(m):
        return store(f"<code>{html.escape(m.group(1))}</code>")

    text = re.sub(r"`([^`]+)`", repl_code, text)

    def repl_dmath(m):
        return store(f'<div class="math-block">$${html.escape(m.group(1))} $$</div>')

    text = re.sub(r"\$\$(.+?)\$\$", repl_dmath, text)

    def repl_imath(m):
        return store(f"${html.escape(m.group(1))}$")

    text = re.sub(r"(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)", repl_imath, text)

    def repl_img(m):
        raw = m.group(1)
        parts = raw.split("|", 1)
        fname = parts[0].strip()
        width_attr = ""
        if len(parts) == 2 and parts[1].strip().isdigit():
            width_attr = f' style="max-width:{parts[1].strip()}px"'
        src_path = VAULT_ATTACHMENTS / fname
        if src_path.exists():
            copied_assets.add(fname)
        url = f"{asset_prefix}{quote(fname)}"
        return store(
            f'<figure class="note-figure">'
            f'<img src="{url}" alt="{html.escape(fname)}" loading="lazy"{width_attr} onclick="openLightbox(this)">'
            f"</figure>"
        )

    text = re.sub(r"!\[\[([^\]]+)\]\]", repl_img, text)

    text = text.replace("<br>", "\x00BR\x00").replace("<br/>", "\x00BR\x00")
    text = html.escape(text)
    text = text.replace("\x00BR\x00", "<br>")

    def repl_hl(m):
        body = m.group(1)
        cls = "hl-default"
        for emoji, c in HIGHLIGHT_MAP.items():
            if body.startswith(emoji):
                cls = c
                body = body[len(emoji) :]
                break
        return f'<mark class="{cls}">{body}</mark>'

    text = re.sub(r"==(.+?)==", repl_hl, text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"(?<![A-Za-z0-9_])_([^_\n]+)_(?![A-Za-z0-9_])", r"<em>\1</em>", text)

    # Style pure-English parenthetical terms e.g. （Transient Response）
    text = re.sub(
        r"（([A-Za-z][A-Za-z0-9\s\-'/&.,]+)）",
        r'<span class="term-en">（\1）</span>',
        text,
    )

    for idx, val in enumerate(placeholders):
        text = text.replace(f"\x00PH{idx}\x00", val)
    return text


def md_to_html(md_text: str, asset_prefix: str, copied_assets: set, collect_toc: bool = True):
    """Convert an Obsidian Markdown note to (page_title, body_html, toc_items)."""
    lines = md_text.replace("\r\n", "\n").split("\n")
    page_title = ""
    toc_items = []
    out = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            if lang.lower() == "mermaid":
                out.append(
                    f'<div class="mermaid-wrap"><pre class="mermaid">{html.escape(chr(10).join(code_lines))}</pre></div>'
                )
            else:
                cls = f' class="language-{html.escape(lang)}"' if lang else ""
                out.append(f"<pre><code{cls}>{html.escape(chr(10).join(code_lines))}</code></pre>")
            continue

        if stripped == "$$":
            math_lines = []
            i += 1
            while i < n and lines[i].strip() != "$$":
                math_lines.append(lines[i])
                i += 1
            i += 1
            out.append(f'<div class="math-block">$$\n{html.escape(chr(10).join(math_lines))}\n$$</div>')
            continue

        if stripped.startswith("$$") and stripped.endswith("$$") and len(stripped) > 4:
            inner = stripped[2:-2].strip()
            out.append(f'<div class="math-block">$${html.escape(inner)}$$</div>')
            i += 1
            continue

        if re.fullmatch(r"[-*_]{3,}", stripped):
            out.append("<hr>")
            i += 1
            continue

        m_h = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m_h:
            level = len(m_h.group(1))
            raw_title = m_h.group(2).strip()
            plain = strip_obsidian_markup(raw_title)
            if level == 1 and not page_title:
                page_title = plain
                # H1 is rendered in the academic article header, skip duplicate H1 in body
                i += 1
                continue
            rendered = convert_inline(raw_title, asset_prefix, copied_assets)
            # Render trailing " - English" in headings as an understated academic serif subtitle
            rendered = re.sub(
                r"\s+-\s+([A-Za-z][A-Za-z0-9\s\-'/&.,:()]+)(</mark>)?$",
                lambda m: f' <span class="heading-en">{m.group(1)}</span>{m.group(2) or ""}',
                rendered,
            )
            slug = f"sec-{i}"
            if collect_toc and level in (2, 3, 4):
                short_label = plain.split(" - ")[0].strip()
                toc_items.append((level, slug, short_label))
            out.append(f'<h{level} id="{slug}">{rendered}</h{level}>')
            i += 1
            continue

        if stripped.startswith(">"):
            bq_lines = []
            while i < n and lines[i].strip().startswith(">"):
                bq_lines.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            m_call = re.match(r"^\[!([a-zA-Z]+)\][-+]?\s*(.*)$", bq_lines[0])
            if m_call:
                ctype = m_call.group(1).lower()
                ctitle = m_call.group(2).strip()
                kicker, cls = CALLOUT_META.get(ctype, ("", "callout-note"))
                _, inner_html, _ = md_to_html("\n".join(bq_lines[1:]), asset_prefix, copied_assets, collect_toc=False)
                kicker_part = f'<span class="callout-kicker">{kicker}</span>' if kicker else ""
                title_part = (
                    f'<span class="callout-heading">{convert_inline(ctitle, asset_prefix, copied_assets)}</span>'
                    if ctitle
                    else ""
                )
                sep = " " if kicker_part and title_part else ""
                out.append(
                    f'<aside class="callout {cls}">'
                    f'<div class="callout-header">{kicker_part}{sep}{title_part}</div>'
                    f'<div class="callout-body">{inner_html}</div>'
                    f"</aside>"
                )
            else:
                _, inner_html, _ = md_to_html("\n".join(bq_lines), asset_prefix, copied_assets, collect_toc=False)
                out.append(f"<blockquote>{inner_html}</blockquote>")
            continue

        if "|" in stripped and i + 1 < n and re.match(r"^\|?[\s:\-|]+\|?$", lines[i + 1].strip()) and "-" in lines[i + 1]:
            def split_row(r: str) -> list[str]:
                r = r.strip()
                if r.startswith("|"):
                    r = r[1:]
                if r.endswith("|"):
                    r = r[:-1]
                cells = []
                buf = []
                in_math = False
                in_code = False
                in_embed = False
                k = 0
                length = len(r)
                while k < length:
                    ch = r[k]
                    if not in_code and not in_embed and ch == "\\" and k + 1 < length:
                        nxt = r[k + 1]
                        if nxt == "|":
                            if in_math:
                                buf.append(r"\|")
                            else:
                                buf.append("|")
                            k += 2
                            continue
                        buf.append(ch)
                        buf.append(nxt)
                        k += 2
                        continue
                    if not in_math and not in_embed and ch == "`":
                        in_code = not in_code
                        buf.append(ch)
                        k += 1
                        continue
                    if not in_code and not in_embed and ch == "$":
                        if k + 1 < length and r[k + 1] == "$":
                            buf.append("$$")
                            k += 2
                            continue
                        in_math = not in_math
                        buf.append(ch)
                        k += 1
                        continue
                    if not in_code and not in_math and r[k : k + 3] == "![[":
                        in_embed = True
                        buf.append("![[")
                        k += 3
                        continue
                    if in_embed and r[k : k + 2] == "]]":
                        in_embed = False
                        buf.append("]]")
                        k += 2
                        continue
                    if ch == "|" and not in_math and not in_code and not in_embed:
                        cells.append("".join(buf).strip())
                        buf = []
                        k += 1
                        continue
                    buf.append(ch)
                    k += 1
                cells.append("".join(buf).strip())
                return cells

            headers = split_row(lines[i])
            i += 2
            rows = []
            while i < n and "|" in lines[i] and lines[i].strip():
                rows.append(split_row(lines[i]))
                i += 1
            th_html = "".join(f"<th>{convert_inline(h, asset_prefix, copied_assets)}</th>" for h in headers)
            tr_html = []
            for r in rows:
                tds = "".join(f"<td>{convert_inline(c, asset_prefix, copied_assets)}</td>" for c in r)
                tr_html.append(f"<tr>{tds}</tr>")
            out.append(
                f'<div class="table-wrap"><table><thead><tr>{th_html}</tr></thead>'
                f'<tbody>{"".join(tr_html)}</tbody></table></div>'
            )
            continue

        if re.match(r"^(\s*)([-*+]|\d+\.)\s+", line):
            list_lines = []
            while i < n and (
                re.match(r"^(\s*)([-*+]|\d+\.)\s+", lines[i])
                or (lines[i].startswith("  ") and lines[i].strip())
            ):
                list_lines.append(lines[i])
                i += 1
            out.append(render_list(list_lines, asset_prefix, copied_assets))
            continue

        if re.fullmatch(r"!\[\[[^\]]+\]\]", stripped):
            out.append(convert_inline(stripped, asset_prefix, copied_assets))
            i += 1
            continue

        para_lines = [stripped]
        i += 1
        while i < n and lines[i].strip() and not (
            lines[i].strip().startswith(("#", ">", "```", "$$", "![["))
            or re.fullmatch(r"[-*_]{3,}", lines[i].strip())
            or re.match(r"^(\s*)([-*+]|\d+\.)\s+", lines[i])
            or ("|" in lines[i] and i + 1 < n and "-" in lines[i + 1] and "|" in lines[i + 1])
        ):
            para_lines.append(lines[i].strip())
            i += 1
        out.append(f"<p>{convert_inline(' '.join(para_lines), asset_prefix, copied_assets)}</p>")

    return page_title, "\n".join(out), toc_items


def render_list(list_lines: list[str], asset_prefix: str, copied_assets: set) -> str:
    stack = []
    parts = []
    j = 0
    total = len(list_lines)
    while j < total:
        raw = list_lines[j]
        m = re.match(r"^(\s*)([-*+]|\d+\.)\s+(.*)$", raw)
        if not m:
            if parts:
                s = raw.strip()
                if s == "$$":
                    math_lines = []
                    j += 1
                    while j < total and list_lines[j].strip() != "$$":
                        math_lines.append(list_lines[j].strip())
                        j += 1
                    parts.append(
                        f'<div class="math-block">$$\n{html.escape(chr(10).join(math_lines))}\n$$</div>'
                    )
                else:
                    parts.append(f"<div class='li-cont'>{convert_inline(s, asset_prefix, copied_assets)}</div>")
            j += 1
            continue
        indent = len(m.group(1).replace("\t", "    "))
        marker = m.group(2)
        tag = "ol" if marker.endswith(".") else "ul"
        content = convert_inline(m.group(3).strip(), asset_prefix, copied_assets)

        if not stack:
            stack.append((indent, tag))
            parts.append(f"<{tag}><li>{content}")
        elif indent > stack[-1][0]:
            stack.append((indent, tag))
            parts.append(f"<{tag}><li>{content}")
        else:
            parts.append("</li>")
            while len(stack) > 1 and indent < stack[-1][0]:
                _, old_tag = stack.pop()
                parts.append(f"</{old_tag}></li>")
            if stack[-1][1] != tag:
                _, old_tag = stack.pop()
                parts.append(f"</{old_tag}><{tag}>")
                stack.append((indent, tag))
            parts.append(f"<li>{content}")
        j += 1

    while stack:
        _, old_tag = stack.pop()
        parts.append(f"</li></{old_tag}>")
    return "".join(parts)


def build_sidebar(courses: list[dict], root_prefix: str, active_course: str = "", active_ch: str = "") -> str:
    items = [
        f'<a class="nav-home {"active" if not active_course else ""}" href="{root_prefix}index.html">目錄總覽</a>'
    ]
    visible_courses = [c for c in courses if c["id"] == active_course] if active_course else courses
    for c in visible_courses:
        items.append(
            f'<div class="nav-group">'
            f'<div class="nav-group-title">{c["name"]}</div>'
        )
        for slug, num, title, _, _ in c["chapters"]:
            active = "active" if (c["id"] == active_course and slug == active_ch) else ""
            href = f'{root_prefix}{c["id"]}/{slug}.html'
            items.append(f'<a class="nav-link {active}" href="{href}"><span class="ch-num">{num}</span><span>{title}</span></a>')
        items.append("</div>")
    return "\n".join(items)


def build_toc(toc_items: list[tuple[int, str, str]]) -> str:
    if not toc_items:
        return ""
    min_lvl = min(lvl for lvl, _, _ in toc_items)
    links = []
    for lvl, slug, label in toc_items:
        depth = min(lvl - min_lvl, 2)
        links.append(f'<a class="toc-link toc-d{depth}" href="#{slug}">{html.escape(label)}</a>')
    return (
        '<aside class="toc" aria-label="本頁目錄">'
        '<div class="toc-title">On this page</div>'
        f'<nav class="toc-nav">{"".join(links)}</nav>'
        "</aside>"
    )


SIDEBAR_SVG = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><line class="sb-divider" x1="9" y1="4" x2="9" y2="20"/></svg>'
CLOSE_SVG = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="6" y1="6" x2="18" y2="18"/><line x1="18" y1="6" x2="6" y2="18"/></svg>'
THEME_SVG = '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32l1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32l1.41-1.41"/></svg>'


def wrap_page(title: str, root_prefix: str, sidebar_html: str, main_html: str, toc_html: str = "") -> str:
    has_sidebar = bool(sidebar_html)
    has_toc = bool(toc_html)
    menu_btn_html = (
        f'<button class="icon-btn menu-btn" id="sidebarToggle" onclick="toggleSidebar()" aria-label="切換側邊欄" aria-controls="sidebar" aria-expanded="true" title="切換側邊欄 ([)">{SIDEBAR_SVG}</button>'
        if has_sidebar else ""
    )
    sidebar_block = (
        f'<aside class="sidebar" id="sidebar" aria-label="章節目錄">'
        f'<div class="sidebar-inner">'
        f'<div class="sidebar-drawer-head">'
        f'<span class="sidebar-drawer-title">章節目錄</span>'
        f'<button class="icon-btn sidebar-close-btn" onclick="closeSidebarDrawer()" aria-label="關閉目錄" title="關閉目錄">{CLOSE_SVG}</button>'
        f'</div>'
        f'<nav>{sidebar_html}</nav>'
        f'</div>'
        f'</aside>'
        f'<div class="overlay" id="overlay" onclick="closeSidebarDrawer()" aria-hidden="true"></div>'
        if has_sidebar else ""
    )
    has_mermaid = 'class="mermaid"' in main_html
    mermaid_script = """  <script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>
  <script>
    (function() {
      const blocks = Array.from(document.querySelectorAll('pre.mermaid'));
      blocks.forEach(el => { el.dataset.mermaidSrc = el.textContent; });
      async function renderMermaid() {
        if (!window.mermaid) return;
        const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
        window.mermaid.initialize({
          startOnLoad: false,
          theme: isDark ? 'dark' : 'neutral',
          fontFamily: '"Inter", "Noto Sans TC", sans-serif'
        });
        for (const el of blocks) {
          el.removeAttribute('data-processed');
          el.textContent = el.dataset.mermaidSrc;
        }
        await window.mermaid.run({ nodes: blocks });
      }
      window.rerenderMermaid = renderMermaid;
      renderMermaid();
    })();
  </script>""" if has_mermaid else ""
    shell_classes = ["shell"]
    if not has_sidebar:
        shell_classes.append("no-sidebar")
    if not has_toc:
        shell_classes.append("no-toc")
    shell_cls = " ".join(shell_classes)
    return f"""<!DOCTYPE html>
<html lang="zh-Hant" class="no-transition">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
  <title>{html.escape(title)} — 電機工程筆記</title>
  <script>
    (function() {{
      const root = document.documentElement;
      if (localStorage.getItem('theme') === 'dark') {{
        root.setAttribute('data-theme', 'dark');
      }}
      if (localStorage.getItem('sidebar') === 'collapsed') {{
        root.setAttribute('data-sidebar', 'collapsed');
      }}
    }})();
  </script>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&family=Noto+Sans+TC:wght@400;500;700&family=Noto+Serif+TC:wght@600;700&family=Source+Serif+4:ital,wght@0,400;0,600;0,700;1,400&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="{root_prefix}style.css">
  <script>
    window.MathJax = {{
      tex: {{
        inlineMath: [['$', '$']],
        displayMath: [['$$', '$$']],
        processEscapes: true
      }},
      chtml: {{
        scale: 0.95,
        matchFontHeight: true
      }},
      options: {{
        skipHtmlTags: ['script', 'noscript', 'style', 'textarea', 'pre', 'code']
      }}
    }};
  </script>
  <script async src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-chtml.js"></script>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      {menu_btn_html}
      <a class="brand" href="{root_prefix}index.html">
        <span class="brand-main">電機工程筆記</span>
        <span class="brand-sep">/</span>
        <span class="brand-sub">Electrical Engineering Notes</span>
      </a>
      <button class="icon-btn" onclick="toggleTheme()" id="themeBtn" aria-label="切換深淺色主題" title="切換深淺色主題">{THEME_SVG}</button>
    </div>
  </header>

  <div class="{shell_cls}">
    {sidebar_block}

    <main class="manuscript">
      {main_html}
    </main>

    {toc_html}
  </div>

  <div class="lightbox" id="lightbox" onclick="closeLightbox()">
    <img id="lightboxImg" src="" alt="">
  </div>

  <script>
    (function() {{
      const root = document.documentElement;
      const drawerMq = window.matchMedia('(max-width: 1024px)');
      const toggleBtn = document.getElementById('sidebarToggle');

      function isDrawerMode() {{
        return drawerMq.matches;
      }}

      function syncSidebarUI() {{
        if (!toggleBtn) return;
        const expanded = isDrawerMode()
          ? root.getAttribute('data-sidebar-drawer') === 'open'
          : root.getAttribute('data-sidebar') !== 'collapsed';
        toggleBtn.setAttribute('aria-expanded', expanded ? 'true' : 'false');
        toggleBtn.classList.toggle('is-active', expanded);
      }}

      window.closeSidebarDrawer = function() {{
        root.removeAttribute('data-sidebar-drawer');
        syncSidebarUI();
      }};

      window.toggleSidebar = function() {{
        if (isDrawerMode()) {{
          const isOpen = root.getAttribute('data-sidebar-drawer') === 'open';
          if (isOpen) {{
            root.removeAttribute('data-sidebar-drawer');
          }} else {{
            root.setAttribute('data-sidebar-drawer', 'open');
          }}
        }} else {{
          const isCollapsed = root.getAttribute('data-sidebar') === 'collapsed';
          if (isCollapsed) {{
            root.removeAttribute('data-sidebar');
            localStorage.setItem('sidebar', 'open');
          }} else {{
            root.setAttribute('data-sidebar', 'collapsed');
            localStorage.setItem('sidebar', 'collapsed');
          }}
        }}
        syncSidebarUI();
      }};

      const handleMediaChange = () => {{
        if (!isDrawerMode()) {{
          root.removeAttribute('data-sidebar-drawer');
        }}
        syncSidebarUI();
      }};
      if (drawerMq.addEventListener) {{
        drawerMq.addEventListener('change', handleMediaChange);
      }} else if (drawerMq.addListener) {{
        drawerMq.addListener(handleMediaChange);
      }}

      syncSidebarUI();
      requestAnimationFrame(() => {{
        requestAnimationFrame(() => {{
          root.classList.remove('no-transition');
        }});
      }});
    }})();

    function toggleTheme() {{
      const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
      document.documentElement.setAttribute('data-theme', isDark ? 'light' : 'dark');
      localStorage.setItem('theme', isDark ? 'light' : 'dark');
      if (window.rerenderMermaid) window.rerenderMermaid();
    }}
    function openLightbox(img) {{
      document.getElementById('lightboxImg').src = img.src;
      document.getElementById('lightbox').classList.add('open');
    }}
    function closeLightbox() {{
      document.getElementById('lightbox').classList.remove('open');
    }}
    document.addEventListener('keydown', e => {{
      if (e.key === 'Escape') {{
        closeLightbox();
        if (window.closeSidebarDrawer) window.closeSidebarDrawer();
        return;
      }}
      const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : '';
      const isEditable = tag === 'input' || tag === 'textarea' || (e.target && e.target.isContentEditable);
      if (isEditable || !document.getElementById('sidebarToggle')) return;
      if ((e.key === '[' && !e.ctrlKey && !e.metaKey && !e.altKey) || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b')) {{
        e.preventDefault();
        window.toggleSidebar();
      }}
    }});

    // Subtle scrollspy for On This Page TOC
    (function() {{
      const links = Array.from(document.querySelectorAll('.toc-link'));
      if (!links.length) return;
      const targets = links.map(l => document.querySelector(l.getAttribute('href'))).filter(Boolean);
      const onScroll = () => {{
        const y = window.scrollY + 110;
        let current = targets[0];
        for (const el of targets) {{ if (el.offsetTop <= y) current = el; }}
        links.forEach(l => l.classList.toggle('active', current && l.getAttribute('href') === '#' + current.id));
      }};
      window.addEventListener('scroll', onScroll, {{ passive: true }});
      onScroll();
    }})();
  </script>
{mermaid_script}
</body>
</html>
"""


CSS = """/* Manubot-inspired academic publication typography & clean paper layout */
:root {
  --bg: #ffffff;
  --sidebar-bg: #fafafa;
  --surface-tint: #f7f8fa;
  --text: #1c2026;
  --text-strong: #0f1419;
  --muted: #5c6672;
  --rule: #e4e7ec;
  --rule-strong: #1c2026;
  --accent: #1d4ed8;
  --accent-muted: #1e40af;
  --font-serif: "Source Serif 4", "Noto Serif TC", Georgia, "Times New Roman", serif;
  --font-sans: "Inter", "Noto Sans TC", -apple-system, BlinkMacSystemFont, "PingFang TC", sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
  --topbar-h: 58px;
  --sidebar-w: 300px;
  --sidebar-col: var(--sidebar-w);
  --toc-w: 208px;
  --sidebar-dur: 0.32s;
  --ease-sidebar: cubic-bezier(0.22, 1, 0.36, 1);
}

html[data-sidebar="collapsed"] {
  --sidebar-col: 0px;
}

html.no-transition *,
html.no-transition *::before,
html.no-transition *::after {
  transition: none !important;
}

[data-theme="dark"] {
  --bg: #12151a;
  --sidebar-bg: #171b22;
  --surface-tint: #1b2029;
  --text: #dde2ea;
  --text-strong: #f4f6f9;
  --muted: #939eac;
  --rule: #2a313d;
  --rule-strong: #cbd5e1;
  --accent: #60a5fa;
  --accent-muted: #93c5fd;
}

* { box-sizing: border-box; }
html { scroll-behavior: smooth; font-size: 20px; }

body {
  margin: 0;
  font-family: var(--font-sans);
  font-size: 1rem;
  line-height: 1.85;
  color: var(--text);
  background: var(--bg);
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;
}

/* Minimal academic header */
.topbar {
  position: sticky; top: 0; z-index: 40;
  height: var(--topbar-h);
  background: color-mix(in srgb, var(--bg) 92%, transparent);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--rule);
}
.topbar-inner {
  height: 100%;
  padding: 0 max(20px, env(safe-area-inset-right)) 0 max(20px, env(safe-area-inset-left));
  display: flex; align-items: center; gap: 12px;
}
.brand {
  display: flex; align-items: baseline; gap: 10px; flex: 1;
  text-decoration: none; color: var(--text-strong);
  min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis;
}
.brand-main { font-family: var(--font-serif); font-weight: 700; font-size: 1.05rem; letter-spacing: -0.01em; }
.brand-sep { color: var(--rule); font-weight: 400; }
.brand-sub { color: var(--muted); font-size: 0.88rem; font-weight: 500; }

.icon-btn {
  display: inline-flex; align-items: center; justify-content: center;
  width: 36px; height: 36px; border-radius: 7px; flex-shrink: 0;
  background: transparent; border: 1px solid transparent;
  color: var(--muted); cursor: pointer;
  transition: color 0.18s ease, border-color 0.18s ease, background 0.18s ease, transform 0.14s ease;
}
.icon-btn:hover { color: var(--text-strong); border-color: var(--rule); background: var(--surface-tint); }
.icon-btn:active { transform: scale(0.94); }
.icon-btn:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.menu-btn { display: inline-flex; }
.menu-btn .sb-divider { transition: transform 0.25s var(--ease-sidebar); transform-origin: center; }
.menu-btn.is-active { color: var(--text-strong); background: var(--surface-tint); border-color: var(--rule); }
.menu-btn:not(.is-active) .sb-divider { transform: translateX(-2.5px); }

/* Three-column editorial shell */
.shell {
  display: grid;
  grid-template-columns: var(--sidebar-col) minmax(0, 1fr) var(--toc-w);
  min-height: calc(100vh - var(--topbar-h));
  transition: grid-template-columns var(--sidebar-dur) var(--ease-sidebar);
}
.shell.no-toc {
  grid-template-columns: var(--sidebar-col) minmax(0, 1fr);
}
.shell.no-sidebar {
  grid-template-columns: minmax(0, 1fr);
}

/* Left navigation sidebar */
.sidebar {
  background: var(--sidebar-bg);
  border-right: 1px solid var(--rule);
  position: sticky; top: var(--topbar-h);
  height: calc(100vh - var(--topbar-h));
  overflow: hidden;
  min-width: 0;
  transition: border-color var(--sidebar-dur) ease, background var(--sidebar-dur) ease;
}
.sidebar-inner {
  width: var(--sidebar-w);
  height: 100%;
  overflow-y: auto;
  overscroll-behavior: contain;
  -webkit-overflow-scrolling: touch;
  padding: 24px 18px 40px;
  transform: translateX(0);
  opacity: 1;
  transition: transform var(--sidebar-dur) var(--ease-sidebar), opacity 0.22s ease;
}
html[data-sidebar="collapsed"] .sidebar {
  border-right-color: transparent;
}
html[data-sidebar="collapsed"] .sidebar-inner {
  transform: translateX(-24px);
  opacity: 0;
  pointer-events: none;
}
.sidebar-drawer-head {
  display: none;
  align-items: center;
  justify-content: space-between;
  padding: 0 6px 14px 12px;
  margin-bottom: 12px;
  border-bottom: 1px solid var(--rule);
}
.sidebar-drawer-title {
  font-family: var(--font-serif);
  font-size: 0.96rem;
  font-weight: 700;
  color: var(--text-strong);
}
.nav-home {
  display: block; padding: 7px 12px; margin-bottom: 14px;
  font-size: 0.88rem; font-weight: 600; text-decoration: none;
  color: var(--muted); border-left: 2px solid transparent;
}
.nav-home:hover { color: var(--text-strong); }
.nav-home.active { color: var(--accent); border-left-color: var(--accent); }

.nav-group { margin-top: 22px; }
.nav-group-title {
  display: flex; align-items: baseline; justify-content: space-between;
  flex-wrap: wrap; gap: 2px 10px;
  padding: 0 12px 8px; margin-bottom: 6px;
  font-size: 0.82rem; font-weight: 700; color: var(--text-strong);
  border-bottom: 1px solid var(--rule);
}
.nav-group-en {
  font-family: var(--font-sans); font-size: 0.68rem; font-weight: 500;
  text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted);
  line-height: 1.3; text-align: right;
}
.nav-link {
  display: flex; align-items: baseline; gap: 10px;
  padding: 7px 12px; margin: 2px 0;
  font-size: 0.86rem; line-height: 1.45; text-decoration: none;
  color: var(--muted); border-left: 2px solid transparent;
  transition: color 0.15s, border-color 0.15s;
}
.nav-link:hover { color: var(--text-strong); }
.nav-link.active { color: var(--accent); font-weight: 600; border-left-color: var(--accent); }
.ch-num {
  font-family: var(--font-mono); font-size: 0.74rem; color: var(--muted);
  font-variant-numeric: tabular-nums; flex-shrink: 0;
}
.nav-link.active .ch-num { color: var(--accent); }

/* Main manuscript column */
.manuscript {
  max-width: 1040px; width: 100%;
  margin: 0 auto;
  padding: 48px 48px 84px;
  min-width: 0;
}

/* Academic article header */
.article-header {
  margin-bottom: 36px;
  padding-bottom: 24px;
  border-bottom: 1px solid var(--rule);
}
.article-kicker {
  font-family: var(--font-mono); font-size: 0.74rem; font-weight: 500;
  text-transform: uppercase; letter-spacing: 0.08em;
  color: var(--accent); margin-bottom: 10px;
}
.article-header h1 {
  font-family: var(--font-serif); font-size: 2.1rem; font-weight: 700;
  line-height: 1.3; letter-spacing: -0.015em;
  color: var(--text-strong); margin: 0 0 10px;
}
.article-subtitle {
  font-family: var(--font-serif); font-style: italic;
  font-size: 1.05rem; color: var(--muted); margin: 0 0 14px;
}
.article-meta {
  display: flex; flex-wrap: wrap; gap: 18px;
  font-size: 0.8rem; color: var(--muted);
}

/* Home editorial layout */
.home-header {
  margin-bottom: 32px; padding-bottom: 16px;
  border-bottom: 2px solid var(--rule-strong);
}
.home-header h1 {
  font-family: var(--font-serif); font-size: 2rem; font-weight: 700;
  line-height: 1.25; color: var(--text-strong); margin: 0;
}
.course-section { margin-bottom: 32px; }
.course-section-head {
  padding-bottom: 8px; margin-bottom: 14px;
  border-bottom: 1px solid var(--rule);
}
.course-section-head h2 {
  font-family: var(--font-serif); font-size: 1.25rem;
  margin: 0; padding: 0; border: none; color: var(--text-strong);
}
.chapter-index {
  list-style: none; padding: 0; margin: 0;
  display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}
.chapter-index a {
  display: flex; align-items: baseline; gap: 10px;
  padding: 12px 14px; text-decoration: none; color: var(--text);
  border: 1px solid var(--rule); border-radius: 6px;
  transition: background 0.12s, border-color 0.12s, color 0.12s;
}
.chapter-index a:hover {
  background: var(--surface-tint); border-color: var(--accent); color: var(--accent);
}
.chapter-index .idx-num {
  font-family: var(--font-mono); font-size: 0.82rem; color: var(--muted); flex-shrink: 0;
}
.chapter-index .idx-zh { font-weight: 600; font-size: 0.96rem; }

/* Prose typography */
h2 {
  font-family: var(--font-serif); font-size: 1.48rem; font-weight: 700;
  line-height: 1.35; color: var(--text-strong);
  margin: 2.5rem 0 0.9rem; padding-bottom: 0.35rem;
  border-bottom: 1px solid var(--rule);
  scroll-margin-top: 76px;
}
h3 {
  font-family: var(--font-serif); font-size: 1.2rem; font-weight: 700;
  line-height: 1.4; color: var(--text-strong);
  margin: 1.8rem 0 0.6rem;
  scroll-margin-top: 76px;
}
h4 {
  font-size: 1.05rem; font-weight: 700; color: var(--text-strong);
  margin: 1.4rem 0 0.5rem;
  scroll-margin-top: 76px;
}
p { margin: 0 0 1.15rem; }
ul, ol { margin: 0 0 1.2rem; padding-left: 1.55rem; }
li { margin-bottom: 0.45rem; }
li > ul, li > ol { margin-top: 0.4rem; margin-bottom: 0.4rem; }
strong { color: var(--text-strong); font-weight: 700; }
hr { border: none; border-top: 1px solid var(--rule); margin: 2.4rem 0; }

/* Bilingual typography refinements */
.heading-en {
  font-family: var(--font-serif);
  font-style: italic;
  font-weight: 400;
  font-size: 0.78em;
  color: var(--muted);
  margin-left: 0.35em;
  letter-spacing: 0.01em;
}
.term-en {
  font-family: var(--font-serif);
  font-style: italic;
  font-weight: 400;
  font-size: 0.94em;
  color: var(--muted);
}

/* MathJax (same engine as Obsidian) harmonized with 20px CJK */
mjx-container { outline: none; }
mjx-container[jax="CHTML"][display="true"] {
  margin: 1.1rem 0 !important;
  overflow-x: auto;
  overflow-y: hidden;
  padding: 0.25rem 0;
}
.math-block { overflow-x: auto; padding: 0.2rem 0; margin: 0.9rem 0; text-align: center; }

/* Booktabs-style academic tables */
.table-wrap { overflow-x: auto; margin: 1.6rem 0; }
table {
  width: 100%; border-collapse: collapse;
  font-size: 0.92rem; line-height: 1.65;
  border-top: 2px solid var(--rule-strong);
  border-bottom: 2px solid var(--rule-strong);
}
thead th {
  font-weight: 700; color: var(--text-strong);
  text-align: left; padding: 11px 14px;
  border-bottom: 1px solid var(--rule-strong);
  background: transparent;
}
tbody td {
  padding: 10px 14px; vertical-align: top;
  border-bottom: 1px solid var(--rule);
}
tbody tr:last-child td { border-bottom: none; }

/* Academic callout / theorem-style blocks */
.callout {
  margin: 1.6rem 0; padding: 16px 20px;
  background: var(--surface-tint);
  border-left: 3px solid var(--muted);
  border-radius: 0 4px 4px 0;
}
.callout-info { border-left-color: #1d4ed8; }
.callout-tip { border-left-color: #0f766e; }
.callout-note { border-left-color: #475569; }
.callout-warning { border-left-color: #b45309; }
.callout-header {
  display: flex; align-items: baseline; gap: 10px;
  margin-bottom: 8px;
}
.callout-kicker {
  font-family: var(--font-mono); font-size: 0.7rem; font-weight: 600;
  letter-spacing: 0.08em; color: var(--muted);
}
.callout-heading { font-weight: 700; font-size: 0.95rem; color: var(--text-strong); }
.callout-body { font-size: 0.94rem; }
.callout-body > :first-child { margin-top: 0; }
.callout-body > :last-child { margin-bottom: 0; }

blockquote {
  margin: 1.4rem 0; padding: 4px 0 4px 18px;
  border-left: 2px solid var(--rule-strong);
  color: var(--muted);
}

/* Understated academic highlights */
mark { padding: 1px 4px; border-radius: 2px; color: inherit; }
.hl-red { background: rgba(185, 28, 28, 0.11); border-bottom: 1.5px solid rgba(185, 28, 28, 0.45); }
.hl-green { background: rgba(15, 118, 110, 0.11); border-bottom: 1.5px solid rgba(15, 118, 110, 0.45); }
.hl-yellow, .hl-default { background: rgba(202, 138, 4, 0.16); }
.hl-blue { background: rgba(29, 78, 216, 0.11); }
.hl-orange { background: rgba(194, 65, 12, 0.12); }
.hl-purple { background: rgba(109, 40, 217, 0.11); }

/* Styled MathJax \boxed{...} final results */
mjx-container mjx-mpadded[style*="border"],
mjx-container mjx-menclose[style*="border"],
mjx-container mjx-menclose > mjx-box[style*="border"] {
  border: 1.5px solid #2563eb !important;
  border-radius: 5px;
  background-color: rgba(37, 99, 235, 0.08);
}
[data-theme="dark"] mjx-container mjx-mpadded[style*="border"],
[data-theme="dark"] mjx-container mjx-menclose[style*="border"],
[data-theme="dark"] mjx-container mjx-menclose > mjx-box[style*="border"] {
  border-color: #60a5fa !important;
  background-color: rgba(96, 165, 250, 0.15);
}

/* Code blocks */
pre {
  background: var(--surface-tint); border: 1px solid var(--rule);
  padding: 16px 18px; border-radius: 6px; overflow-x: auto;
  font-size: 0.85rem; line-height: 1.6;
}
code { font-family: var(--font-mono); font-size: 0.86em; }
p code, li code {
  background: var(--surface-tint); border: 1px solid var(--rule);
  padding: 1px 5px; border-radius: 4px;
}

/* Figures & Mermaid diagrams */
.note-figure { margin: 1.8rem 0; text-align: center; }
.note-figure img {
  max-width: 100%; height: auto;
  border: 1px solid var(--rule); border-radius: 6px;
  cursor: zoom-in;
}
.mermaid-wrap {
  margin: 1.6rem 0;
  padding: 18px 16px;
  background: var(--surface-tint);
  border: 1px solid var(--rule);
  border-radius: 6px;
  overflow-x: auto;
  text-align: center;
}
pre.mermaid {
  margin: 0; padding: 0;
  background: transparent; border: none;
  display: flex; justify-content: center;
}
pre.mermaid svg { max-width: 100%; height: auto; }

/* Right-side On This Page TOC */
.toc {
  position: sticky; top: 58px; height: calc(100vh - 58px);
  overflow-y: auto; padding: 36px 20px 40px 10px;
}
.toc-title {
  font-family: var(--font-mono); font-size: 0.7rem; font-weight: 600;
  text-transform: uppercase; letter-spacing: 0.08em;
  color: var(--muted); margin-bottom: 12px; padding-left: 10px;
}
.toc-nav { display: flex; flex-direction: column; border-left: 1px solid var(--rule); }
.toc-link {
  font-size: 0.78rem; line-height: 1.45; text-decoration: none;
  color: var(--muted); padding: 4px 0 4px 12px;
  border-left: 2px solid transparent; margin-left: -1px;
}
.toc-link:hover { color: var(--text-strong); }
.toc-link.active { color: var(--accent); border-left-color: var(--accent); font-weight: 600; }
.toc-d1 { padding-left: 22px; font-size: 0.75rem; }
.toc-d2 { padding-left: 32px; font-size: 0.73rem; }

/* Chapter Pager */
.pager {
  display: grid; grid-template-columns: 1fr 1fr; gap: 16px;
  margin-top: 56px; padding-top: 24px; border-top: 1px solid var(--rule);
}
.pager a {
  display: flex; flex-direction: column; gap: 3px;
  padding: 12px 16px; border: 1px solid var(--rule); border-radius: 6px;
  text-decoration: none; color: var(--text-strong);
  transition: border-color 0.15s, background 0.15s;
}
.pager a:hover { border-color: var(--accent); background: var(--surface-tint); }
.pager-next { text-align: right; }
.pager-lbl {
  font-family: var(--font-mono); font-size: 0.7rem;
  text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted);
}
.pager-title { font-size: 0.92rem; font-weight: 600; }

/* Lightbox */
.lightbox {
  display: none; position: fixed; inset: 0; z-index: 100;
  background: rgba(15, 20, 25, 0.9); align-items: center; justify-content: center;
  padding: 24px; cursor: zoom-out;
}
.lightbox.open { display: flex; }
.lightbox img { max-width: 96vw; max-height: 94vh; border-radius: 4px; }

/* Drawer overlay */
.overlay {
  position: fixed; inset: 0; z-index: 50;
  background: rgba(15, 20, 25, 0.42);
  backdrop-filter: blur(2px);
  -webkit-backdrop-filter: blur(2px);
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
  transition: opacity var(--sidebar-dur) ease, visibility var(--sidebar-dur) ease;
}

/* Smooth touch scrolling for wide blocks */
.table-wrap, .math-block, pre, .mermaid-wrap {
  -webkit-overflow-scrolling: touch;
}

/* Responsive breakpoints */
/* Medium desktop / large tablet landscape (1025px - 1320px) */
@media (max-width: 1320px) {
  :root {
    --sidebar-w: 264px;
  }
  .shell { grid-template-columns: var(--sidebar-col) minmax(0, 1fr); }
  .shell.no-sidebar { grid-template-columns: minmax(0, 1fr); }
  .toc { display: none; }
  .manuscript { padding: 40px 36px 76px; }
}

/* Tablet portrait & landscape (<= 1024px): slide-over drawer sidebar */
@media (max-width: 1024px) {
  html { font-size: 19px; }
  .shell,
  .shell.no-toc,
  .shell.no-sidebar {
    grid-template-columns: minmax(0, 1fr);
    transition: none;
  }
  .sidebar {
    position: fixed;
    top: 0;
    left: 0;
    bottom: 0;
    width: min(320px, 84vw);
    height: 100vh;
    height: 100dvh;
    z-index: 60;
    border-right: 1px solid var(--rule);
    transform: translateX(-100%);
    visibility: hidden;
    box-shadow: none;
    transition: transform var(--sidebar-dur) var(--ease-sidebar),
                visibility var(--sidebar-dur) ease,
                box-shadow var(--sidebar-dur) ease;
  }
  .sidebar-inner {
    width: 100%;
    padding: calc(16px + env(safe-area-inset-top)) 16px calc(32px + env(safe-area-inset-bottom));
    transform: none !important;
    opacity: 1 !important;
    pointer-events: auto !important;
    transition: none;
  }
  .sidebar-drawer-head {
    display: flex;
  }
  html[data-sidebar-drawer="open"] body {
    overflow: hidden;
  }
  html[data-sidebar-drawer="open"] .sidebar {
    transform: translateX(0);
    visibility: visible;
    border-right-color: var(--rule);
    box-shadow: 16px 0 40px rgba(15, 20, 25, 0.22);
  }
  html[data-sidebar-drawer="open"] .overlay {
    opacity: 1;
    visibility: visible;
    pointer-events: auto;
  }
  .manuscript {
    padding: 34px 32px 72px;
  }
  .article-header h1 {
    font-size: 1.92rem;
  }
}

/* Mobile (<= 640px) */
@media (max-width: 640px) {
  html { font-size: 17.5px; }
  .topbar-inner {
    padding: 0 max(14px, env(safe-area-inset-right)) 0 max(14px, env(safe-area-inset-left));
    gap: 10px;
  }
  .brand-sep, .brand-sub { display: none; }
  .manuscript { padding: 24px 18px 56px; }
  .article-header { margin-bottom: 28px; padding-bottom: 18px; }
  .article-header h1 { font-size: 1.65rem; }
  .home-header h1 { font-size: 1.65rem; }
  h2 { font-size: 1.32rem; margin-top: 2rem; }
  h3 { font-size: 1.12rem; }
  .callout { padding: 14px 16px; }
  .chapter-index { grid-template-columns: 1fr; }
  .pager { grid-template-columns: 1fr; gap: 12px; margin-top: 40px; }
  .pager-next { text-align: left; }
}

/* Comfortable touch targets on tablets & phones */
@media (hover: none) and (pointer: coarse) {
  .icon-btn { width: 42px; height: 42px; }
  .nav-home { padding: 10px 12px; }
  .nav-link { padding: 10px 12px; }
}

/* Respect reduced motion preference */
@media (prefers-reduced-motion: reduce) {
  html { scroll-behavior: auto; }
  .shell, .sidebar, .sidebar-inner, .overlay, .icon-btn, .menu-btn .sb-divider {
    transition-duration: 0.01ms !important;
  }
}
"""


def main():
    parser = argparse.ArgumentParser(description="Auto-discover Obsidian study notes and build static site.")
    parser.add_argument("--subjects", nargs="+", default=None, help="Subjects to publish (default: 電磁學 控制系統)")
    parser.add_argument("--all", action="store_true", help="Publish all subject folders under 讀書/")
    parser.add_argument("--check", action="store_true", help="Only validate notes without writing HTML")
    args = parser.parse_args()

    subject_filter = None if args.all else (args.subjects or DEFAULT_SUBJECTS)
    courses = discover_courses(subject_filter)
    if not courses:
        print("[ERROR] No courses discovered.", file=sys.stderr)
        sys.exit(1)

    errors = validate_notes(courses)
    if errors:
        print("[ERROR] Note validation failed:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        sys.exit(1)
    if args.check:
        total = sum(len(c["chapters"]) for c in courses)
        print(f"Validation passed: {len(courses)} subjects, {total} chapters.")
        return

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    copied_assets: set[str] = set()

    (OUT_DIR / "style.css").write_text(CSS, encoding="utf-8")
    (OUT_DIR / ".nojekyll").write_text("", encoding="utf-8")

    for c in courses:
        cdir = OUT_DIR / c["id"]
        cdir.mkdir(parents=True, exist_ok=True)
        expected_htmls = set()
        chapters = c["chapters"]
        for idx, (slug, num, short_title, en_title, md_path) in enumerate(chapters):
            md_text = md_path.read_text(encoding="utf-8")
            page_title, body_html, toc_items = md_to_html(md_text, "../assets/", copied_assets)

            subtitle_html = f'<p class="article-subtitle">{html.escape(en_title)}</p>' if en_title else ""
            is_ch = slug.startswith("ch")
            kicker_text = f'{c["en"]} · Chapter {int(num)}' if is_ch else f'{c["en"]} · Notes'
            header_html = (
                '<header class="article-header">'
                f'<div class="article-kicker">{kicker_text}</div>'
                f'<h1>{html.escape(short_title)}</h1>'
                f"{subtitle_html}"
                "</header>"
            )

            prev_link = "<div></div>"
            if idx > 0:
                pslug, pnum, ptitle, _, _ = chapters[idx - 1]
                prev_link = (
                    f'<a href="{pslug}.html"><span class="pager-lbl">Previous · Ch {int(pnum)}</span>'
                    f'<span class="pager-title">{ptitle}</span></a>'
                )
            next_link = "<div></div>"
            if idx + 1 < len(chapters):
                nslug, nnum, ntitle, _, _ = chapters[idx + 1]
                next_link = (
                    f'<a class="pager-next" href="{nslug}.html"><span class="pager-lbl">Next · Ch {int(nnum)}</span>'
                    f'<span class="pager-title">{ntitle}</span></a>'
                )
            pager = f'<nav class="pager" aria-label="章節切換">{prev_link}{next_link}</nav>'

            sidebar = build_sidebar(courses, "../", c["id"], slug)
            toc_html = build_toc(toc_items)
            page_title_tab = f'{c["name"]} Ch {int(num)} — {short_title}' if is_ch else f'{c["name"]} — {short_title}'
            full_html = wrap_page(
                page_title_tab,
                "../",
                sidebar,
                header_html + body_html + pager,
                toc_html=toc_html,
            )
            out_file = cdir / f"{slug}.html"
            out_file.write_text(full_html, encoding="utf-8")
            expected_htmls.add(out_file.name)

        # Remove stale HTML pages in this course directory
        for existing in cdir.glob("*.html"):
            if existing.name not in expected_htmls:
                existing.unlink()

    # Copy referenced images and clean unused stale assets
    for fname in sorted(copied_assets):
        shutil.copy2(VAULT_ATTACHMENTS / fname, ASSETS_DIR / fname)
    for existing in ASSETS_DIR.iterdir():
        if existing.is_file() and existing.name not in copied_assets:
            existing.unlink()

    sections = []
    for c in courses:
        rows = "\n".join(
            f'<li><a href="{c["id"]}/{slug}.html">'
            f'<span class="idx-num">{num}</span>'
            f'<span class="idx-zh">{title}</span>'
            f"</a></li>"
            for slug, num, title, _, _ in c["chapters"]
        )
        sections.append(
            f'<section class="course-section">'
            f'<div class="course-section-head"><h2>{c["name"]}</h2></div>'
            f'<ul class="chapter-index">{rows}</ul>'
            f"</section>"
        )

    home_html = (
        '<header class="home-header">'
        "<h1>電機工程筆記</h1>"
        "</header>"
        + "".join(sections)
    )
    (OUT_DIR / "index.html").write_text(
        wrap_page("目錄總覽", "", "", home_html), encoding="utf-8"
    )
    print(f"Auto-built site: {len(courses)} subjects, {sum(len(c['chapters']) for c in courses)} chapters, {len(copied_assets)} assets.")


if __name__ == "__main__":
    main()
