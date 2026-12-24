#!/usr/bin/env python3
"""Static site generator for Obsidian Electromagnetism & Control Systems notes."""

import html
import os
import re
import shutil
from pathlib import Path
from urllib.parse import quote

WORKSPACE = Path(__file__).resolve().parent.parent
VAULT_STUDY = WORKSPACE / "聚會筆記" / "讀書"
VAULT_ATTACHMENTS = WORKSPACE / "聚會筆記" / "attachments"
OUT_DIR = Path(__file__).resolve().parent
ASSETS_DIR = OUT_DIR / "assets"

COURSES = [
    {
        "id": "em",
        "name": "電磁學",
        "en": "Electromagnetics",
        "icon": "⚡",
        "accent": "#0d9488",
        "desc": "波動基礎、傳輸線、向量分析、靜電學與靜磁學完整圖文筆記。",
        "chapters": [
            ("ch1", "Ch 1", "波動與電磁學基礎", VAULT_STUDY / "電磁學" / "電磁學 Ch1.md"),
            ("ch2", "Ch 2", "傳輸線", VAULT_STUDY / "電磁學" / "電磁學 Ch2.md"),
            ("ch3", "Ch 3", "向量分析", VAULT_STUDY / "電磁學" / "電磁學 Ch3.md"),
            ("ch4", "Ch 4", "靜電學", VAULT_STUDY / "電磁學" / "電磁學 Ch4.md"),
            ("ch5", "Ch 5", "靜磁學", VAULT_STUDY / "電磁學" / "電磁學 Ch5.md"),
        ],
    },
    {
        "id": "cs",
        "name": "控制系統",
        "en": "Control Systems",
        "icon": "🎛️",
        "accent": "#2563eb",
        "desc": "系統建模、頻域與狀態空間、時域響應與方塊圖系統化簡。",
        "chapters": [
            ("ch1", "Ch 1", "緒論", VAULT_STUDY / "控制系統" / "控制系統 Ch1.md"),
            ("ch2", "Ch 2", "頻域與狀態空間建模", VAULT_STUDY / "控制系統" / "控制系統 Ch2.md"),
            ("ch4", "Ch 4", "時域響應", VAULT_STUDY / "控制系統" / "控制系統 Ch4.md"),
            ("ch5", "Ch 5", "系統化簡", VAULT_STUDY / "控制系統" / "控制系統 Ch5.md"),
        ],
    },
]

CALLOUT_META = {
    "info": ("ℹ️", "callout-info"),
    "tip": ("💡", "callout-tip"),
    "note": ("📝", "callout-note"),
    "warning": ("⚠️", "callout-warning"),
}

HIGHLIGHT_MAP = {
    "🔴": "hl-red",
    "🟢": "hl-green",
    "🟡": "hl-yellow",
    "🔵": "hl-blue",
    "🟠": "hl-orange",
    "🟣": "hl-purple",
}


def convert_inline(text: str, asset_prefix: str, copied_assets: set) -> str:
    """Convert inline Markdown + Obsidian syntax while protecting LaTeX & inline code."""
    placeholders = []

    def store(rendered: str) -> str:
        idx = len(placeholders)
        placeholders.append(rendered)
        return f"\x00PH{idx}\x00"

    # 1. Inline code
    def repl_code(m):
        return store(f"<code>{html.escape(m.group(1))}</code>")

    text = re.sub(r"`([^`]+)`", repl_code, text)

    # 2. Display math inside a line (e.g. inside callouts or lists)
    def repl_dmath(m):
        return store(f'<div class="math-block">$${html.escape(m.group(1))} $$</div>')

    text = re.sub(r"\$\$(.+?)\$\$", repl_dmath, text)

    # 3. Inline math $...$
    def repl_imath(m):
        return store(f"${html.escape(m.group(1))}$")

    text = re.sub(r"(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)", repl_imath, text)

    # 4. Obsidian image embeds ![[file.png]] or ![[file.png|300]]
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

    # 5. Allow <br> tags inside tables before escaping
    text = text.replace("<br>", "\x00BR\x00").replace("<br/>", "\x00BR\x00")
    text = html.escape(text)
    text = text.replace("\x00BR\x00", "<br>")

    # 6. Obsidian highlights ==🔴text== or ==text==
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

    # 7. Bold and italic
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", text)

    # 8. Restore placeholders
    for idx, val in enumerate(placeholders):
        text = text.replace(f"\x00PH{idx}\x00", val)
    return text


def md_to_html(md_text: str, asset_prefix: str, copied_assets: set) -> tuple[str, str]:
    """Convert an Obsidian Markdown note to (page_title, body_html)."""
    lines = md_text.replace("\r\n", "\n").split("\n")
    page_title = ""
    out = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Blank line
        if not stripped:
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1  # skip closing ```
            cls = f' class="language-{html.escape(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>{html.escape(chr(10).join(code_lines))}</code></pre>")
            continue

        # Multi-line display math $$ ... $$
        if stripped == "$$":
            math_lines = []
            i += 1
            while i < n and lines[i].strip() != "$$":
                math_lines.append(lines[i])
                i += 1
            i += 1
            out.append(f'<div class="math-block">$$\n{html.escape(chr(10).join(math_lines))}\n$$</div>')
            continue

        # Single-line display math $$...$$
        if stripped.startswith("$$") and stripped.endswith("$$") and len(stripped) > 4:
            inner = stripped[2:-2].strip()
            out.append(f'<div class="math-block">$${html.escape(inner)}$$</div>')
            i += 1
            continue

        # Horizontal rule
        if re.fullmatch(r"[-*_]{3,}", stripped):
            out.append("<hr>")
            i += 1
            continue

        # Headings
        m_h = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m_h:
            level = len(m_h.group(1))
            raw_title = m_h.group(2).strip()
            if level == 1 and not page_title:
                page_title = re.sub(r"==[🔴🟢🟡🔵🟠🟣]?(.*?)==", r"\1", raw_title)
            rendered = convert_inline(raw_title, asset_prefix, copied_assets)
            slug = f"sec-{i}"
            out.append(f'<h{level} id="{slug}">{rendered}</h{level}>')
            i += 1
            continue

        # Obsidian Callout or Blockquote
        if stripped.startswith(">"):
            bq_lines = []
            while i < n and lines[i].strip().startswith(">"):
                bq_lines.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            m_call = re.match(r"^\[!([a-zA-Z]+)\][-+]?\s*(.*)$", bq_lines[0])
            if m_call:
                ctype = m_call.group(1).lower()
                ctitle = m_call.group(2).strip() or ctype.capitalize()
                icon, cls = CALLOUT_META.get(ctype, ("📌", "callout-note"))
                _, inner_html = md_to_html("\n".join(bq_lines[1:]), asset_prefix, copied_assets)
                out.append(
                    f'<div class="callout {cls}">'
                    f'<div class="callout-title"><span>{icon}</span> {convert_inline(ctitle, asset_prefix, copied_assets)}</div>'
                    f'<div class="callout-body">{inner_html}</div>'
                    f"</div>"
                )
            else:
                _, inner_html = md_to_html("\n".join(bq_lines), asset_prefix, copied_assets)
                out.append(f"<blockquote>{inner_html}</blockquote>")
            continue

        # Markdown Table
        if "|" in stripped and i + 1 < n and re.match(r"^\|?[\s:\-|]+\|?$", lines[i + 1].strip()) and "-" in lines[i + 1]:
            def split_row(r: str) -> list[str]:
                r = r.strip()
                if r.startswith("|"):
                    r = r[1:]
                if r.endswith("|"):
                    r = r[:-1]
                return [c.strip() for c in r.split("|")]

            headers = split_row(lines[i])
            i += 2  # skip header + separator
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

        # Unordered or Ordered List (with indentation support)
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

        # Standalone image embed line
        if re.fullmatch(r"!\[\[[^\]]+\]\]", stripped):
            out.append(convert_inline(stripped, asset_prefix, copied_assets))
            i += 1
            continue

        # Normal paragraph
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

    return page_title, "\n".join(out)


def render_list(list_lines: list[str], asset_prefix: str, copied_assets: set) -> str:
    """Render nested ul/ol lists cleanly."""
    stack = []  # list of (indent, tag)
    parts = []

    for raw in list_lines:
        m = re.match(r"^(\s*)([-*+]|\d+\.)\s+(.*)$", raw)
        if not m:
            # Continuation line inside current <li> (e.g. indented $$...$$)
            if parts:
                parts.append(f"<div class='li-cont'>{convert_inline(raw.strip(), asset_prefix, copied_assets)}</div>")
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

    while stack:
        _, old_tag = stack.pop()
        parts.append(f"</li></{old_tag}>")
    return "".join(parts)


def build_sidebar(root_prefix: str, active_course: str = "", active_ch: str = "") -> str:
    items = [
        f'<a class="nav-home {"active" if not active_course else ""}" href="{root_prefix}index.html">🏠 首頁總覽</a>'
    ]
    for c in COURSES:
        items.append(f'<div class="nav-group"><div class="nav-group-title">{c["icon"]} {c["name"]}</div>')
        for slug, num, title, _ in c["chapters"]:
            active = "active" if (c["id"] == active_course and slug == active_ch) else ""
            href = f'{root_prefix}{c["id"]}/{slug}.html'
            items.append(f'<a class="nav-link {active}" href="{href}"><span class="ch-badge">{num}</span>{title}</a>')
        items.append("</div>")
    return "\n".join(items)


def wrap_page(title: str, root_prefix: str, sidebar_html: str, main_html: str, is_home: bool = False) -> str:
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(title)} — 工程學科筆記</title>
  <link rel="stylesheet" href="{root_prefix}style.css">
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
  <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
  <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"
    onload="renderMathInElement(document.body, {{
      delimiters: [
        {{left: '$$', right: '$$', display: true}},
        {{left: '$', right: '$', display: false}}
      ],
      throwOnError: false
    }});"></script>
</head>
<body>
  <header class="topbar">
    <button class="menu-btn" onclick="toggleSidebar()" aria-label="開啟選單">☰</button>
    <a class="brand" href="{root_prefix}index.html">📘 電磁學 &amp; 控制系統筆記</a>
    <button class="theme-btn" onclick="toggleTheme()" id="themeBtn" aria-label="切換深淺色">🌙</button>
  </header>

  <div class="layout">
    <aside class="sidebar" id="sidebar">
      <nav>{sidebar_html}</nav>
    </aside>
    <div class="overlay" id="overlay" onclick="toggleSidebar()"></div>
    <main class="content {'home-content' if is_home else ''}">
      {main_html}
    </main>
  </div>

  <div class="lightbox" id="lightbox" onclick="closeLightbox()">
    <img id="lightboxImg" src="" alt="">
  </div>

  <script>
    (function() {{
      const saved = localStorage.getItem('theme');
      if (saved === 'dark') {{
        document.documentElement.setAttribute('data-theme', 'dark');
        document.getElementById('themeBtn').textContent = '☀️';
      }}
    }})();
    function toggleTheme() {{
      const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
      document.documentElement.setAttribute('data-theme', isDark ? 'light' : 'dark');
      localStorage.setItem('theme', isDark ? 'light' : 'dark');
      document.getElementById('themeBtn').textContent = isDark ? '🌙' : '☀️';
    }}
    function toggleSidebar() {{
      document.getElementById('sidebar').classList.toggle('open');
      document.getElementById('overlay').classList.toggle('show');
    }}
    function openLightbox(img) {{
      document.getElementById('lightboxImg').src = img.src;
      document.getElementById('lightbox').classList.add('open');
    }}
    function closeLightbox() {{
      document.getElementById('lightbox').classList.remove('open');
    }}
    document.addEventListener('keydown', e => {{ if (e.key === 'Escape') closeLightbox(); }});
  </script>
</body>
</html>
"""


CSS = """/* Clean academic light-mode default + dark-mode toggle */
:root {
  --bg: #f4f6f9;
  --surface: #ffffff;
  --surface-alt: #f8fafc;
  --navy: #1b314b;
  --text: #1e293b;
  --muted: #64748b;
  --border: #e2e8f0;
  --accent: #0d9488;
  --accent-soft: #e0f2f1;
  --shadow: 0 2px 10px rgba(15, 23, 42, 0.06);
}
[data-theme="dark"] {
  --bg: #0f172a;
  --surface: #1e293b;
  --surface-alt: #162032;
  --navy: #0b1524;
  --text: #e2e8f0;
  --muted: #94a3b8;
  --border: #334155;
  --accent: #2dd4bf;
  --accent-soft: rgba(45, 212, 191, 0.14);
  --shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.75;
}
.topbar {
  position: sticky; top: 0; z-index: 40;
  height: 56px; padding: 0 18px;
  background: var(--navy); color: #fff;
  display: flex; align-items: center; gap: 12px;
  box-shadow: 0 2px 8px rgba(0,0,0,0.18);
}
.brand { color: #fff; text-decoration: none; font-weight: 700; font-size: 1.05rem; flex: 1; }
.menu-btn, .theme-btn {
  background: rgba(255,255,255,0.12); color: #fff; border: none;
  border-radius: 8px; width: 38px; height: 38px; cursor: pointer; font-size: 1.1rem;
}
.menu-btn { display: none; }
.layout { display: flex; min-height: calc(100vh - 56px); }
.sidebar {
  width: 268px; flex-shrink: 0;
  background: var(--surface); border-right: 1px solid var(--border);
  padding: 18px 14px; position: sticky; top: 56px; height: calc(100vh - 56px);
  overflow-y: auto;
}
.nav-home, .nav-link {
  display: flex; align-items: center; gap: 8px;
  padding: 8px 10px; border-radius: 8px; text-decoration: none;
  color: var(--text); font-size: 0.93rem; margin-bottom: 3px;
  transition: background 0.15s;
}
.nav-home:hover, .nav-link:hover { background: var(--surface-alt); }
.nav-home.active, .nav-link.active {
  background: var(--accent-soft); color: var(--accent); font-weight: 700;
}
.nav-group { margin-top: 16px; }
.nav-group-title {
  font-size: 0.82rem; font-weight: 700; text-transform: uppercase;
  color: var(--muted); padding: 4px 10px; letter-spacing: 0.04em;
}
.ch-badge {
  font-size: 0.75rem; font-weight: 700; padding: 1px 7px; border-radius: 6px;
  background: var(--surface-alt); border: 1px solid var(--border); color: var(--muted);
}
.nav-link.active .ch-badge { border-color: var(--accent); color: var(--accent); }
.content {
  flex: 1; max-width: 960px; margin: 28px auto; padding: 36px 42px;
  background: var(--surface); border-radius: 16px; box-shadow: var(--shadow);
  border: 1px solid var(--border); min-width: 0;
}
.home-content { background: transparent; border: none; box-shadow: none; padding: 10px 24px; }
.hero {
  background: linear-gradient(135deg, #1b314b 0%, #0f4c5c 100%);
  color: #fff; padding: 40px 36px; border-radius: 18px; margin-bottom: 28px;
  box-shadow: var(--shadow);
}
.hero h1 { margin: 0 0 10px; font-size: 1.9rem; border: none; color: #fff; }
.hero p { margin: 0; opacity: 0.9; font-size: 1.02rem; }
.course-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 22px; }
.course-card {
  background: var(--surface); border: 1px solid var(--border);
  border-radius: 16px; padding: 24px; box-shadow: var(--shadow);
}
.course-card h2 { margin: 0 0 6px; font-size: 1.35rem; border: none; padding: 0; }
.course-en { color: var(--muted); font-size: 0.9rem; margin-bottom: 12px; }
.course-desc { color: var(--muted); font-size: 0.93rem; margin-bottom: 16px; }
.ch-list { display: flex; flex-direction: column; gap: 8px; }
.ch-item {
  display: flex; align-items: center; gap: 10px;
  padding: 10px 14px; border-radius: 10px; text-decoration: none;
  background: var(--surface-alt); border: 1px solid var(--border); color: var(--text);
  transition: transform 0.12s, border-color 0.15s;
}
.ch-item:hover { transform: translateX(3px); border-color: var(--accent); }
.ch-item .ch-num { font-weight: 700; color: var(--accent); min-width: 46px; }
h1 { font-size: 1.85rem; margin-top: 0; padding-bottom: 12px; border-bottom: 2px solid var(--border); }
h2 { font-size: 1.4rem; margin-top: 2.2rem; padding-bottom: 6px; border-bottom: 1px solid var(--border); color: var(--text); }
h3 { font-size: 1.15rem; margin-top: 1.5rem; }
h4 { font-size: 1.03rem; margin-top: 1.2rem; }
hr { border: none; border-top: 1px solid var(--border); margin: 28px 0; }
.note-figure { margin: 20px 0; text-align: center; }
.note-figure img {
  max-width: 100%; height: auto; border-radius: 12px;
  border: 1px solid var(--border); box-shadow: var(--shadow); cursor: zoom-in;
}
.math-block { overflow-x: auto; padding: 6px 0; text-align: center; }
.table-wrap { overflow-x: auto; margin: 16px 0; }
table { width: 100%; border-collapse: collapse; font-size: 0.94rem; }
th, td { border: 1px solid var(--border); padding: 10px 12px; text-align: left; }
th { background: var(--surface-alt); font-weight: 700; }
pre {
  background: var(--surface-alt); border: 1px solid var(--border);
  padding: 14px 16px; border-radius: 10px; overflow-x: auto;
}
code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.9em; }
p code, li code { background: var(--surface-alt); padding: 2px 6px; border-radius: 5px; }
.callout {
  border-left: 4px solid var(--accent); background: var(--surface-alt);
  border-radius: 0 10px 10px 0; padding: 14px 18px; margin: 18px 0;
}
.callout-title { font-weight: 700; margin-bottom: 6px; display: flex; align-items: center; gap: 6px; }
.callout-info { border-left-color: #2563eb; }
.callout-tip { border-left-color: #0d9488; }
.callout-note { border-left-color: #6d28d9; }
.callout-warning { border-left-color: #ea580c; }
.callout-body > :first-child { margin-top: 0; }
.callout-body > :last-child { margin-bottom: 0; }
mark { padding: 1px 5px; border-radius: 4px; color: inherit; }
.hl-red { background: rgba(239, 68, 68, 0.18); }
.hl-green { background: rgba(16, 185, 129, 0.2); }
.hl-yellow, .hl-default { background: rgba(245, 158, 11, 0.24); }
.hl-blue { background: rgba(59, 130, 246, 0.2); }
.hl-orange { background: rgba(249, 115, 22, 0.22); }
.hl-purple { background: rgba(168, 85, 247, 0.2); }
.pager {
  display: flex; justify-content: space-between; gap: 12px;
  margin-top: 40px; padding-top: 20px; border-top: 1px solid var(--border);
}
.pager a {
  padding: 10px 16px; border-radius: 10px; text-decoration: none;
  background: var(--surface-alt); border: 1px solid var(--border); color: var(--text); font-weight: 600;
}
.pager a:hover { border-color: var(--accent); color: var(--accent); }
.lightbox {
  display: none; position: fixed; inset: 0; z-index: 100;
  background: rgba(0,0,0,0.86); align-items: center; justify-content: center; padding: 20px; cursor: zoom-out;
}
.lightbox.open { display: flex; }
.lightbox img { max-width: 96vw; max-height: 94vh; border-radius: 10px; }
.overlay { display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.45); z-index: 25; }
@media (max-width: 900px) {
  .menu-btn { display: inline-flex; align-items: center; justify-content: center; }
  .sidebar { position: fixed; left: -280px; top: 56px; z-index: 30; transition: left 0.2s; }
  .sidebar.open { left: 0; }
  .overlay.show { display: block; }
  .content { margin: 12px; padding: 20px 18px; }
}
"""


def main():
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    copied_assets: set[str] = set()

    # Write CSS & .nojekyll
    (OUT_DIR / "style.css").write_text(CSS, encoding="utf-8")
    (OUT_DIR / ".nojekyll").write_text("", encoding="utf-8")

    # Build chapter pages
    for c in COURSES:
        cdir = OUT_DIR / c["id"]
        cdir.mkdir(parents=True, exist_ok=True)
        chapters = c["chapters"]
        for idx, (slug, num, short_title, md_path) in enumerate(chapters):
            md_text = md_path.read_text(encoding="utf-8")
            page_title, body_html = md_to_html(md_text, "../assets/", copied_assets)

            prev_link = ""
            if idx > 0:
                pslug, pnum, ptitle, _ = chapters[idx - 1]
                prev_link = f'<a href="{pslug}.html">← {pnum} {ptitle}</a>'
            next_link = ""
            if idx + 1 < len(chapters):
                nslug, nnum, ntitle, _ = chapters[idx + 1]
                next_link = f'<a href="{nslug}.html">{nnum} {ntitle} →</a>'
            pager = f'<div class="pager"><div>{prev_link}</div><div>{next_link}</div></div>'

            sidebar = build_sidebar("../", c["id"], slug)
            full_html = wrap_page(f'{c["name"]} {num} {short_title}', "../", sidebar, body_html + pager)
            (cdir / f"{slug}.html").write_text(full_html, encoding="utf-8")

    # Copy referenced images
    for fname in sorted(copied_assets):
        shutil.copy2(VAULT_ATTACHMENTS / fname, ASSETS_DIR / fname)

    # Build index.html
    cards = []
    for c in COURSES:
        ch_links = "\n".join(
            f'<a class="ch-item" href="{c["id"]}/{slug}.html"><span class="ch-num">{num}</span><span>{title}</span></a>'
            for slug, num, title, _ in c["chapters"]
        )
        cards.append(
            f'<section class="course-card">'
            f'<h2>{c["icon"]} {c["name"]}</h2>'
            f'<div class="course-en">{c["en"]} · 共 {len(c["chapters"])} 章</div>'
            f'<p class="course-desc">{c["desc"]}</p>'
            f'<div class="ch-list">{ch_links}</div>'
            f"</section>"
        )
    home_html = (
        '<div class="hero">'
        "<h1>📘 電磁學 &amp; 控制系統筆記</h1>"
        "<p>收錄大學核心課程重點整理、數學公式推導與精繪觀念圖卡，支援深淺色切換與點擊圖片放大檢視。</p>"
        "</div>"
        f'<div class="course-grid">{"".join(cards)}</div>'
    )
    (OUT_DIR / "index.html").write_text(
        wrap_page("首頁", "", build_sidebar(""), home_html, is_home=True), encoding="utf-8"
    )
    print(f"Built site in {OUT_DIR}: {sum(len(c['chapters']) for c in COURSES)} chapters, {len(copied_assets)} assets.")


if __name__ == "__main__":
    main()
