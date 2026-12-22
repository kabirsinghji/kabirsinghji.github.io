#!/usr/bin/env python3
"""Build the CV PDF source and the homepage from one data file.

    data/cv.json  ──►  cv/cv.tex, cv/cv.docx, cv/cv.txt   (cv.tex compiled to cv/cv.pdf by the GitHub Action)
                  ├─►  cv/cv-ID.*   (one set per extra profile in "profiles")
                  └─►  index.html and the other pages

Run from the repository root:  python3 tools/build.py
Standard library only, so it runs as-is on GitHub's runners.

Markup allowed in any text field:
    **bold**   *italic*   [text](https://link)   ^{nd} (superscript)   _{d} (subscript)
In "dates", a new line is a line break on the PDF (a space on the site).
"show" on an entry, bullet or item: "both" (default), "cv" or "site".
"tags" on an entry or item lists ids from the top-level "tagset"; they shape the homepage protein
(and never print on the PDF). "short" is the entry's label on the protein.
"""
import datetime
import html
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ─────────────────────────────────────────────────────────────── markup ──
_STARS = "\x01"                   # protects runs like ***** (a redaction)


def _protect(s, pattern, render, store, tag):
    """Swap each match for a placeholder so later passes leave it alone."""
    def sub(m):
        store.append(render(m))
        return "%s%d%s" % (tag, len(store) - 1, tag)
    return re.sub(pattern, sub, s)


def _restore(s, store, tag):
    return re.sub("%s(\\d+)%s" % (tag, tag), lambda m: store[int(m.group(1))], s)


def smart_quotes(s):
    s = re.sub(r'(^|[\s(\[“‘])"', r"\1“", s)
    s = s.replace('"', "”")
    s = re.sub(r"(\w)'(\w)", r"\1’\2", s)          # it's
    s = re.sub(r"'(\d\d)(?=s?\b)", r"’\1", s)      # '26, '90s
    s = re.sub(r"(^|[\s(\[“—–])'", r"\1‘", s)      # 'Fight Hunger' opens
    return s.replace("'", "’")                     # ...and closes; students'


def to_html(s, strip_bold=False):
    if not s:
        return ""
    s = smart_quotes(s)
    s = re.sub(r"\*{3,}", lambda m: _STARS * len(m.group()), s)
    s = html.escape(s, quote=False)
    store = []
    s = _protect(s, r"\[([^\]]+)\]\(([^)\s]+)\)",
                 lambda m: '<a href="{}">{}</a>'.format(m.group(2).replace('"', "%22"), to_html_inline(m.group(1), strip_bold)), store, "\x02")
    s = to_html_inline(s, strip_bold)
    s = _restore(s, store, "\x02")
    return s.replace(_STARS, "*")


def to_html_inline(s, strip_bold=False):
    s = re.sub(r"\^\{([^}]*)\}", r"<sup>\1</sup>", s)
    s = re.sub(r"_\{([^}]*)\}", r"<sub>\1</sub>", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1" if strip_bold else r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", r"<em>\1</em>", s)
    return s


_TEX_ESC = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
            "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "<": r"\textless{}", ">": r"\textgreater{}"}


def _tex_escape(s):
    return "".join(_TEX_ESC.get(c, c) for c in s)


def _tex_url(u):
    return u.replace("\\", "").replace("%", r"\%").replace("#", r"\#")


def to_tex(s):
    if not s:
        return ""
    s = smart_quotes(s)
    s = re.sub(r"\*{3,}", lambda m: _STARS * len(m.group()), s)
    store = []
    s = _protect(s, r"\[([^\]]+)\]\(([^)\s]+)\)",
                 lambda m: r"\href{%s}{%s}" % (_tex_url(m.group(2)), _tex_inline(m.group(1))), store, "\x02")
    s = _tex_inline(s)
    s = _restore(s, store, "\x02")
    return s.replace(_STARS, "*")


def _tex_inline(s):
    store = []
    s = _protect(s, r"\^\{([^}]*)\}", lambda m: r"\textsuperscript{%s}" % _tex_escape(m.group(1)), store, "\x03")
    s = _protect(s, r"_\{([^}]*)\}", lambda m: r"\textsubscript{%s}" % _tex_escape(m.group(1)), store, "\x03")
    s = _tex_escape(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", s)
    s = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", r"\\textit{\1}", s)
    s = (s.replace("“", "``").replace("”", "''").replace("‘", "`").replace("’", "'")
          .replace("—", "---").replace("–", "--").replace("\u2009", r"\,").replace("\u00a0", "~"))
    s = s.replace(r"\textgreater{}\,", r"\textgreater\,").replace(r"\textless{}\,", r"\textless\,")
    s = re.sub(r"\bLaTeX\b", r"\\LaTeX{}", s)
    s = re.sub(r"\b(Dr|Prof|Mr|Ms|Mrs)\. ", r"\1.~", s)
    s = re.sub(r"\b(Prev|vs|etc|e\.g|i\.e)\. ", r"\1.\\ ", s)
    s = re.sub(r"(?<![A-Za-z.])([A-Z])\. (?=[A-Z])", r"\1.~", s)      # initials: K. Singh
    return _restore(s, store, "\x03")


def shown(obj, where):
    return (obj.get("show") or "both") in ("both", where)


def bullets(entry, where):
    out = []
    for b in entry.get("bullets") or []:
        if isinstance(b, str):
            b = {"text": b}
        if shown(b, where) and b.get("text", "").strip():
            out.append(b["text"])
    return out


# ──────────────────────────────────────────────────────────── profiles ──
# "profiles" in cv.json are the CVs built from it. Each takes the entries of its sections (all of them,
# or, if it lists tags, those carrying one of its tags), plus its "include" ids, minus its "exclude" ids.
# The profile with id "cv" is cv/cv.pdf, .docx and .txt; any other is cv/cv-ID.*.
# admin/profiles.js applies the same rules to preview a profile; keep the two in step.
def profile_base(p):
    return "cv" if p.get("id") == "cv" else "cv-" + p["id"]


def section_on(sec, prof):
    return not prof.get("sections") or sec["id"] in prof["sections"]


def picks(obj, sec, prof):
    if not section_on(sec, prof) or (obj.get("show") or "both") == "site":
        return False
    if obj.get("id") in (prof.get("exclude") or []):
        return False
    if obj.get("id") in (prof.get("include") or []):
        return True
    tags = prof.get("tags") or []
    return not tags or bool(set(tags) & set(obj.get("tags") or []))


def entry_dates(e):
    """An entry's dates, or, for one made of roles, its roles' dates (one per line)."""
    return e.get("dates") or "\n".join(r.get("dates", "") for r in e.get("roles") or [] if r.get("dates"))


def date_lines(e):
    return [x.strip() for x in (e.get("dates") or "").split("\n") if x.strip()]


def cv_blocks(cv, prof):
    """The CV for one profile as [(section title, [block, ...])], shared by the .tex, .txt and .docx writers.
    Blocks: ("subhead", text) ("head", entry) ("line", entry) ("roles", [role]) ("project", title) ("bullets", [text])
    ("cols", [text]) ("table", [{label, text}]) ("prompt", text) ("pubs", [(group, item)]) ("pres", item) ("text", text)."""
    desc = prof.get("descriptions", True) is not False
    subheads = prof.get("subheadings", True) is not False
    out = []
    for sec in cv["sections"]:
        if not section_on(sec, prof):
            continue
        t, body, seen = sec["type"], [], [0, 0]       # seen: entries that could print, and those this profile took

        def pick(o):
            if (o.get("show") or "both") != "site":
                seen[0] += 1
            ok = picks(o, sec, prof)
            seen[1] += ok
            return ok
        if t == "entries":
            for g in sec.get("groups", []):
                ents = [e for e in g.get("entries", []) if pick(e)]
                if ents and g.get("title") and subheads:
                    body.append(("subhead", g["title"]))
                for e in ents:
                    bl = bullets(e, "cv") if desc else []
                    table = (e.get("table") or []) if desc else []
                    projects = (e.get("projects") or []) if desc else []
                    # two lines (title, then organisation) for education, research and anything with detail under it
                    two = e.get("org") and (sec["id"] in ("education", "research") or bl or table or projects)
                    body.append(("head" if two else "line", e))
                    if e.get("roles"):
                        body.append(("roles", e["roles"]))
                    if bl:                            # the position as a whole, then its projects
                        body.append(("bullets", bl))
                    for pr in projects:               # an italic project title, its bullets, then its status
                        if (pr.get("title") or "").strip():
                            body.append(("project", pr["title"]))
                        pb = bullets(pr, "cv") + ([pr["status"]] if (pr.get("status") or "").strip() else [])
                        if pb:
                            body.append(("bullets", pb))
                    if table:
                        body.append(("table", table))
                    if prof.get("prompts") and e.get("prompt"):
                        body.append(("prompt", e["prompt"]))
        elif t == "publications":
            items = [(g, p) for g in sec.get("groups", []) for p in g.get("items", []) if pick(p)]
            if items:
                body.append(("pubs", items))
        elif t == "presentations":
            body += [("pres", p) for p in sec.get("items", []) if pick(p)]
        elif t in ("list", "flatlist"):
            items = [it["text"] for it in sec.get("items", []) if pick(it) and it.get("text", "").strip()]
            if items:
                body.append(("bullets" if t == "list" else "cols", items))
        elif t == "table" and sec.get("rows"):
            body.append(("table", sec["rows"]))
        elif t == "text" and (sec.get("text") or "").strip():
            body.append(("text", sec["text"]))
        if body:
            # a tailored CV says "Selected" over a section it has trimmed
            title = ("Selected " if prof.get("selected") and seen[1] < seen[0] else "") + sec["title"]
            out.append((title, body))
    return out


def amp(s):
    """'and' written '&' (meta.ampersand); a quoted title (‘…’ or “…”) keeps its 'and'."""
    if not s or " and " not in s:
        return s
    parts = re.split(r"(‘.*?’(?!\w)|“.*?”)", s)
    return "".join(x if i % 2 else re.sub(r"(?<=\s)and(?=\s)", "&", x) for i, x in enumerate(parts))


def amp_cv(cv):
    """The CV with 'and' written '&' when meta.ampersand is on, everywhere but titles: papers, talks
    (the Lectures & Features headings), projects and anything in quotes."""
    if not cv["meta"].get("ampersand"):
        return cv
    import copy
    c = copy.deepcopy(cv)

    def fix(o, keys):
        for k in keys:
            if isinstance(o.get(k), str):
                o[k] = amp(o[k])

    def fix_bullets(o):
        o_b = o.get("bullets")
        if o_b:
            o["bullets"] = [dict(b, text=amp(b.get("text", ""))) if isinstance(b, dict) else amp(b) for b in o_b]
    fix(c["meta"], ("objective", "closing"))
    for p in c.get("profiles") or []:
        fix(p, ("objective",))
    for sec in c["sections"]:
        fix(sec, ("title", "text"))
        for g in sec.get("groups", []):
            fix(g, ("title",))
            for e in g.get("entries", []):
                fix(e, ("org", "note", "location", "amount", "selectivity") + (() if sec["id"] == "features" else ("heading",)))
                fix_bullets(e)
                for pr in e.get("projects") or []:
                    fix_bullets(pr)
                    fix(pr, ("status",))
                for r in e.get("roles") or []:
                    fix(r, ("title", "org"))
                for r in e.get("table") or []:
                    fix(r, ("label", "text"))
            for p in g.get("items", []):
                fix(p, ("venue", "contribution"))
        for it in sec.get("items", []):
            if sec["type"] == "presentations":
                for v in it.get("venues", []):
                    fix(v, ("name", "format"))
            else:
                fix(it, ("text",))
        for r in sec.get("rows", []):
            fix(r, ("label", "text"))
    return c


def full_cv_link(cv, prof):
    """The line at the top of pages 2+ of a custom CV that points to the full CV."""
    site = (cv["meta"].get("website") or "").rstrip("/")
    if prof.get("id") == "cv" or not prof.get("fullLink") or not site:
        return None
    return site + "/cv/cv.pdf"


def headshot_path(cv, prof):
    """The headshot's path in the repository, when this profile shows it and the file is there."""
    rel = (cv["meta"].get("headshot") or "").lstrip("/")
    if prof.get("headshot") and rel and os.path.exists(os.path.join(ROOT, rel)):
        return rel
    return None


def image_size(path):
    """(width, height) in pixels of a JPEG or PNG, read from its header."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    i = 2
    while i < len(data) - 9:
        if data[i] != 0xFF:
            i += 1
            continue
        marker, length = data[i + 1], int.from_bytes(data[i + 2:i + 4], "big")
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
        i += 2 + length
    return 1, 1


def objective(cv, prof):
    if prof.get("hideObjective"):
        return ""
    return (prof.get("objective") or "").strip() or (cv["meta"].get("objective") or "").strip()


def contacts(m):
    """[(text, url)] for the line under the name."""
    out = []
    if m.get("email"):
        out.append((m["email"], "mailto:" + m["email"]))
    if m.get("phone"):
        out.append((m["phone"], ""))
    if m.get("website"):
        out.append((re.sub(r"^https?://", "", m["website"]).rstrip("/"), m["website"]))
    if m.get("orcid"):
        out.append(("ORCID " + m["orcid"], "https://orcid.org/" + m["orcid"]))
    return out


def linked(e):
    """The heading, made a link to the entry's "url" when it has one (and isn't already linked)."""
    h, u = e["heading"], (e.get("url") or "").strip()
    if not u or "[" in h or "]" in h:
        return h
    if not re.match(r"(https?:|mailto:)", u):
        u = "https://" + u
    return "[%s](%s)" % (h, u.replace(" ", "%20").replace(")", "%29"))


def line_text(e):
    """One-line entries: **title**, organisation – note (markup)."""
    s = "**%s**" % linked(e)
    if e.get("org"):
        s += ", " + e["org"]
    if e.get("note"):
        s += " – " + e["note"]
    for k in ("amount", "selectivity"):
        if (e.get(k) or "").strip():
            s += "; " + e[k].strip()
    return s


def role_text(r):
    return r.get("title", "") + (", " + r["org"] if r.get("org") else "")


def citation(p):
    s = "%s. “%s.”" % (p["authors"], p["title"].rstrip("."))
    return s + (" " + p["venue"] if p.get("venue") else "")


# ─────────────────────────────────────────────────────────────── cv.tex ──
def _tie(s):
    """Keep a paragraph from ending on a stray word or half a word: tie (~) the last
    word to the one before when it is under 15 characters, and a third word when
    those two are under 10; then mark them for preamble.tex: \\cvkeep (the tied
    words hyphenate only with 5+ letters carried over) and \\cvlast (the final word
    never hyphenates)."""
    spaces = [j for j in range(1, len(s)) if s[j] == " " and s[j - 1] != "\\"]
    if not spaces:
        return s
    shown = lambda t: len(re.sub(r"\\[A-Za-z]+|\\(?=\W)|[{}]|(?<=[`'])[`']", "", t))   # characters as printed
    n = 0
    while n < 2 and n < len(spaces) and shown(s[spaces[-1 - n] + 1:]) < (15, 10)[n]:
        s = s[:spaces[-1 - n]] + "~" + s[spaces[-1 - n] + 1:]
        n += 1
    k = spaces[-1 - n] + 1 if n < len(spaces) else 0       # where the kept words start
    last = spaces[-1] + 1                                  # where the final word starts
    return s[:k] + r"\cvkeep{}" + s[k:last] + r"\cvlast{}" + s[last:] + r"\cvkeepend{}"


def _tex_right(parts):
    parts = [to_tex(x) for x in parts if x]
    if len(parts) <= 1:
        return parts[0] if parts else ""
    return r"\begin{tabular}[t]{@{}r@{}}" + r"\\".join(parts) + r"\end{tabular}"


def _tex_item(b):
    # an item that opens with [ would be read as \item's optional argument
    return r"  \item " + ("{}" if b.startswith("[") and not re.match(r"\[[^\]]+\]\(", b) else "") + _tie(to_tex(b))


def build_tex(cv, prof):
    m = cv["meta"]
    L = []
    w = L.append
    w("%==============================================================")
    w("%%  %s — Curriculum Vitae (%s)" % (m.get("name", ""), prof.get("name") or prof["id"]))
    w("%  GENERATED from data/cv.json by tools/build.py. Edit the CV")
    w("%  through admin.html (or data/cv.json), not this file: it is")
    w("%  rewritten on every build. Layout and styles: preamble.tex.")
    w("%==============================================================")
    w(r"\input{preamble}")
    w(r"\hypersetup{pdftitle={%s -- Curriculum Vitae},pdfauthor={%s}}" % (to_tex(m.get("name", "")), to_tex(m.get("name", ""))))
    w(r"\fancyfoot[L]{\footnotesize %s · Curriculum Vitae · %s}" % (to_tex(m.get("name", "")), to_tex(m.get("asOf", ""))))
    link = full_cv_link(cv, prof)
    if link:
        w(r"\fancyhead[L]{\ifnum\value{page}>1 \footnotesize Find the full CV at \href{%s}{%s}\fi}" % (_tex_url(link), to_tex(link)))
    w("")
    w(r"\begin{document}")
    name = r"{\Large\bfseries %s}" % to_tex(m.get("name", ""))
    contact = r"{\small " + " ·\n ".join(r"\href{%s}{%s}" % (_tex_url(u), to_tex(t)) if u else to_tex(t) for t, u in contacts(m)) + "}"
    shot = headshot_path(cv, prof)
    if shot:                                           # photo on the left, name and contacts beside it
        w(r"\noindent\begin{tabularx}{\linewidth}{@{}m{2.3cm}@{\hspace{1.1em}}>{\raggedright\arraybackslash}X@{}}")
        w(r"\includegraphics[width=2.3cm]{../%s} & %s\par\vspace{3pt}%s" % (shot, name, contact))
        w(r"\end{tabularx}\par\vspace{-2pt}")
    else:
        w(r"\begin{center}")
        w(name + r"\par\vspace{3pt}")
        w(contact)
        w(r"\end{center}\vspace{-5pt}")
    obj = objective(cv, prof)
    if obj:
        w("")
        w(r"\cvsection{Objective}")
        w(r"\noindent %s\par" % _tie(to_tex(obj)))
    first_pub = 1
    for title, body in cv_blocks(cv, prof):
        w("")
        w(r"\cvsection{%s}" % to_tex(title))
        for b in body:
            k = b[0]
            if k == "subhead":
                w(r"\subhead{%s}" % to_tex(b[1]))
            elif k == "head":
                e = b[1]
                d = date_lines(e)
                w(r"\headentry{%s}{%s}{%s}{%s}" % (_tie(to_tex(linked(e))), to_tex(d[0]) if d else "", _tie(to_tex(e.get("org", ""))),
                                                    _tex_right(d[1:] + [e.get("location", "")])))
            elif k == "line":
                w(r"\lineentry{%s}{%s}" % (_tie(to_tex(line_text(b[1]))), _tex_right(date_lines(b[1]))))
            elif k == "roles":
                for r in b[1]:
                    w(r"\roleline{%s}{%s}" % (_tie(to_tex(role_text(r))), _tex_right(date_lines(r))))
            elif k == "project":
                w(r"\project{%s}" % _tie(to_tex(b[1])))
            elif k == "bullets":
                w(r"\begin{itemize}")
                L.extend(_tex_item(x) for x in b[1])
                w(r"\end{itemize}")
            elif k == "cols":
                w(r"\begin{multicols}{2}\raggedright\begin{itemize}")
                L.extend(_tex_item(x) for x in b[1])
                w(r"\end{itemize}\end{multicols}")
            elif k == "table":
                if L[-1].startswith(r"\end{itemize}") or L[-1].startswith(r"\headentry") or L[-1].startswith(r"\lineentry"):
                    w(r"\vspace{3pt}")
                for r in b[1]:
                    w(r"\course{%s}{%s}" % (to_tex(r["label"]), _tie(to_tex(r["text"]))))
            elif k == "prompt":
                w(r"\prompt{%s}" % to_tex(b[1]))
            elif k == "pubs":
                w(r"\begin{enumerate}[label={[\arabic*]},leftmargin=2.2em,itemsep=3pt,topsep=1pt,start=%d]" % first_pub)
                for g, p in b[1]:
                    s = to_tex(citation(p))
                    if p.get("doi"):
                        s += r". \href{https://doi.org/%s}{doi:%s}" % (_tex_url(p["doi"]), _tex_escape(p["doi"]))
                    s = "  \\item " + _tie(s)
                    if p.get("contribution") and prof.get("descriptions", True) is not False:
                        s += "\\\\\n  \\textit{Contribution:} " + _tie(to_tex(p["contribution"]))
                    w(s)
                w(r"\end{enumerate}")
                first_pub += len(b[1])
            elif k == "pres":
                p = b[1]
                w(r"\pres{%s}" % _tie(to_tex("%s. “%s.”" % (p["authors"], p["title"].rstrip(".")))))
                for v in p.get("venues", []):
                    w(r"\venue{%s}{%s}{%s}" % (to_tex(v["name"]), to_tex(v.get("format", "")), to_tex(v.get("year", ""))))
            elif k == "text":
                w(r"\noindent %s\par" % _tie(to_tex(b[1])))
    if m.get("closing"):
        w("")
        w(r"\vspace{16pt}\noindent\textit{%s}" % to_tex(m["closing"]))
    w("")
    w(r"\end{document}")
    return "\n".join(L) + "\n"


# ─────────────────────────────────────────────────────────────── cv.txt ──
def _txt(s):
    s = re.sub(r"\[([^\]]+)\]\((mailto:)?([^)\s]+)\)", lambda m: m.group(1) if m.group(3) in m.group(1) else "%s (%s)" % (m.group(1), m.group(3)), s or "")
    return re.sub(r"\s+", " ", plain(s))


def _txt_dates(e):
    return " ".join(date_lines(e))


def build_txt(cv, prof):
    """Plain text: for application forms and systems that read CVs as text."""
    m = cv["meta"]
    L = [m.get("name", "").upper(), " · ".join(t for t, u in contacts(m))]
    if full_cv_link(cv, prof):
        L.append("Full CV: " + full_cv_link(cv, prof))
    obj = objective(cv, prof)
    if obj:
        L += ["", "", "OBJECTIVE", "=========", _txt(obj)]
    n = 1
    for title, body in cv_blocks(cv, prof):
        L += ["", "", _txt(title).upper(), "=" * len(_txt(title))]
        for b in body:
            k = b[0]
            if k == "subhead":
                L += ["", _txt(b[1]), "-" * len(_txt(b[1]))]
            elif k == "head":
                e = b[1]
                L += ["", _txt(linked(e)) + (" | " + _txt_dates(e) if e.get("dates") else ""),
                      _txt(e.get("org", "")) + (" | " + _txt(e["location"]) if e.get("location") else "")]
            elif k == "line":
                L += ["", _txt(line_text(b[1])) + (" | " + _txt_dates(b[1]) if b[1].get("dates") else "")]
            elif k == "roles":
                L += [_txt(role_text(r)) + (" | " + _txt_dates(r) if r.get("dates") else "") for r in b[1]]
            elif k == "project":
                L += [_txt(b[1])]
            elif k in ("bullets", "cols"):
                L += ["  - " + _txt(x) for x in b[1]]
            elif k == "table":
                L += ["  %s: %s" % (_txt(r["label"]), _txt(r["text"])) for r in b[1]]
            elif k == "prompt":
                L.append("  -> " + _txt(b[1]))
            elif k == "pubs":
                for g, p in b[1]:
                    s = "[%d] %s" % (n, _txt(citation(p)))
                    if p.get("doi"):
                        s += ". https://doi.org/" + p["doi"]
                    L += ["", s]
                    if p.get("contribution") and prof.get("descriptions", True) is not False:
                        L.append("    Contribution: " + _txt(p["contribution"]))
                    n += 1
            elif k == "pres":
                p = b[1]
                L += ["", _txt("%s. “%s.”" % (p["authors"], p["title"].rstrip(".")))]
                L += ["  - %s (%s), %s" % (_txt(v["name"]), _txt(v.get("format", "")), _txt(v.get("year", ""))) for v in p.get("venues", [])]
            elif k == "text":
                L += [_txt(b[1])]
    if m.get("closing"):
        L += ["", "", _txt(m["closing"])]
    return "\n".join(L).strip() + "\n"


# ────────────────────────────────────────────────────────────── cv.docx ──
# A Word copy of the PDF, written as plain OOXML (no libraries, so the GitHub runner needs nothing extra).
# A4 with 1.8 cm margins, EB Garamond 12 pt like the PDF (Word substitutes a serif where it isn't installed).
DOCX_FONT = "EB Garamond"
TW = 9866                       # text width in twentieths of a point: A4 (11906) less two 1.8 cm margins
_RUN_TAGS = re.compile(r"(<strong>|</strong>|<em>|</em>|<sup>|</sup>|<sub>|</sub>|<a href=\"[^\"]*\">|</a>)")
_DOCX_LINKS = {}                # url -> relationship id, for the document being written (build_docx resets it)


def _x(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _runs(text, bold=False, italic=False, size=None, caps=False, color=None):
    """Markup -> <w:r> runs. bold/italic set the base style; **x** and *x* inside toggle on top of it."""
    out, b, i, va, link = [], 0, 0, None, None
    for part in _RUN_TAGS.split(to_html(text or "")):
        if part in ("<strong>", "</strong>"):
            b = part == "<strong>"
        elif part in ("<em>", "</em>"):
            i = part == "<em>"
        elif part in ("<sup>", "<sub>"):
            va = "superscript" if part == "<sup>" else "subscript"
        elif part in ("</sup>", "</sub>"):
            va = None
        elif part.startswith("<a "):
            link = (html.unescape(part[9:-2]), len(out))
        elif part == "</a>":
            if link:                     # wrap the link's runs so they click through to it
                rid = _DOCX_LINKS.setdefault(link[0], "rIdLink%d" % (len(_DOCX_LINKS) + 1))
                out[link[1]:] = ['<w:hyperlink r:id="%s" w:history="1">%s</w:hyperlink>' % (rid, "".join(out[link[1]:]))]
            link = None
        elif part:
            pr = ""
            if bold or b:
                pr += "<w:b/>"
            if italic or i:
                pr += "<w:i/>"
            if caps:
                pr += "<w:smallCaps/>"
            if color:
                pr += '<w:color w:val="%s"/>' % color
            if size:
                pr += '<w:sz w:val="%d"/><w:szCs w:val="%d"/>' % (size, size)
            if va:
                pr += '<w:vertAlign w:val="%s"/>' % va
            out.append('<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % ("<w:rPr>%s</w:rPr>" % pr if pr else "", _x(html.unescape(part))))
    return "".join(out)


def _tab():
    return "<w:r><w:tab/></w:r>"


def _p(runs, before=0, after=0, align=None, tabs=(), ind=None, hang=None, bullet=False, keep=False, border=False, style=None):
    pr = '<w:pStyle w:val="%s"/>' % style if style else ""
    if keep:
        pr += "<w:keepNext/>"
    if bullet:
        pr += '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'
    if border:
        pr += '<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" w:color="000000"/></w:pBdr>'
    if tabs:
        pr += "<w:tabs>" + "".join('<w:tab w:val="%s" w:pos="%d"/>' % (k, pos) for k, pos in tabs) + "</w:tabs>"
    if not style:
        pr += '<w:spacing w:before="%d" w:after="%d"/>' % (before, after)
    if ind is not None or hang is not None:
        pr += '<w:ind w:left="%d"%s/>' % (ind or 0, ' w:hanging="%d"' % hang if hang else "")
    if align:
        pr += '<w:jc w:val="%s"/>' % align
    return "<w:p><w:pPr>%s</w:pPr>%s</w:p>" % (pr, runs)


def _rows(lefts, rights, before):
    """Left text with right-aligned dates: one paragraph per line, as many lines as either side needs."""
    n = max(len(lefts), len(rights))
    out = []
    for k in range(n):
        left = lefts[k] if k < len(lefts) else ""
        right = rights[k] if k < len(rights) else ""
        out.append(_p(left + (_tab() + _runs(right) if right else ""), before=before if k == 0 else 0,
                      tabs=[("right", TW)], keep=k < n - 1))
    return out


def build_docx(cv, prof, path):
    import zipfile
    m = cv["meta"]
    _DOCX_LINKS.clear()
    contact_line = " · ".join(t for t, u in contacts(m))
    shot = headshot_path(cv, prof)
    media = []                                         # (part name, bytes, content type) for word/media
    if shot:                                           # photo on the left, name and contacts beside it, as on the PDF
        wpx, hpx = image_size(os.path.join(ROOT, shot))
        cx = 828000                                    # 2.3 cm in EMU
        cy = int(cx * hpx / max(wpx, 1))
        ext = ".png" if shot.lower().endswith(".png") else ".jpg"
        media.append(("word/media/headshot" + ext, open(os.path.join(ROOT, shot), "rb").read(), "image/png" if ext == ".png" else "image/jpeg"))
        pic = ('<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="%d" cy="%d"/><wp:docPr id="1" name="Headshot"/>'
               '<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
               '<pic:pic><pic:nvPicPr><pic:cNvPr id="0" name="headshot%s"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="rIdHeadshot"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
               '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="%d" cy="%d"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
               '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>' % (cx, cy, ext, cx, cy))
        none = '<w:top w:val="nil"/><w:left w:val="nil"/><w:bottom w:val="nil"/><w:right w:val="nil"/><w:insideH w:val="nil"/><w:insideV w:val="nil"/>'
        P = ['<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/><w:tblBorders>%s</w:tblBorders><w:tblLayout w:type="fixed"/>'
             '<w:tblCellMar><w:left w:w="0" w:type="dxa"/><w:right w:w="0" w:type="dxa"/></w:tblCellMar></w:tblPr>'
             '<w:tblGrid><w:gridCol w:w="1500"/><w:gridCol w:w="%d"/></w:tblGrid><w:tr>'
             '<w:tc><w:tcPr><w:tcW w:w="1500" w:type="dxa"/><w:vAlign w:val="center"/></w:tcPr>%s</w:tc>'
             '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/><w:vAlign w:val="center"/></w:tcPr>%s%s</w:tc></w:tr></w:tbl>'
             % (TW, none, TW - 1500, _p(pic), TW - 1500, _p(_runs(m.get("name", ""), bold=True, size=37), after=60), _p(_runs(contact_line, size=21)))]
    else:
        P = [_p(_runs(m.get("name", ""), bold=True, size=37), align="center", after=60),
             _p(_runs(contact_line, size=21), align="center")]
    obj = objective(cv, prof)
    if obj:
        P.append(_p(_runs("Objective"), style="Heading1"))
        P.append(_p(_runs(obj), before=40))
    n = 1
    for title, body in cv_blocks(cv, prof):
        P.append(_p(_runs(title), style="Heading1"))
        for b in body:
            k = b[0]
            if k == "subhead":
                P.append(_p(_runs(b[1]), style="Heading2"))
            elif k == "head":
                e = b[1]
                d = date_lines(e)
                P += _rows([_runs(linked(e), bold=True), _runs(e.get("org", ""))], d + ([e["location"]] if e.get("location") else []), 80)
            elif k == "line":
                P += _rows([_runs(line_text(b[1]))], date_lines(b[1]), 80)
            elif k == "roles":
                for r in b[1]:
                    P += _rows([_runs(role_text(r))], date_lines(r), 0)
            elif k == "project":
                P.append(_p(_runs(b[1], italic=True), before=20, keep=True))
            elif k == "bullets":
                P += [_p(_runs(x), ind=300, hang=220, bullet=True) for x in b[1]]
            elif k == "cols":                          # two columns, as a borderless table
                half = (len(b[1]) + 1) // 2
                none = '<w:top w:val="nil"/><w:left w:val="nil"/><w:bottom w:val="nil"/><w:right w:val="nil"/><w:insideH w:val="nil"/><w:insideV w:val="nil"/>'
                cell = lambda xs: '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/></w:tcPr>%s</w:tc>' % (TW // 2, "".join(_p(_runs(x), ind=300, hang=220, bullet=True) for x in xs) or _p(""))
                P.append('<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/><w:tblBorders>%s</w:tblBorders><w:tblLayout w:type="fixed"/>'
                         '<w:tblCellMar><w:left w:w="0" w:type="dxa"/><w:right w:w="120" w:type="dxa"/></w:tblCellMar></w:tblPr>'
                         '<w:tblGrid><w:gridCol w:w="%d"/><w:gridCol w:w="%d"/></w:tblGrid><w:tr>%s%s</w:tr></w:tbl>'
                         % (TW, none, TW // 2, TW // 2, cell(b[1][:half]), cell(b[1][half:])))
            elif k == "table":
                P += [_p(_runs(r["label"], italic=True) + _tab() + _runs(r["text"]), before=20, tabs=[("left", 2150)], ind=2150, hang=2150)
                      for r in b[1]]
            elif k == "prompt":
                P.append(_p(_runs("→ " + b[1], italic=True, color="767676"), ind=300))
            elif k == "pubs":
                for g, p in b[1]:
                    s = "[%d]" % n
                    runs = _runs(s) + _tab() + _runs(citation(p) + (". doi:" + p["doi"] if p.get("doi") else ""))
                    P.append(_p(runs, before=60, tabs=[("left", 500)], ind=500, hang=500))
                    if p.get("contribution") and prof.get("descriptions", True) is not False:
                        P.append(_p(_runs("Contribution: ", italic=True) + _runs(p["contribution"]), ind=500))
                    n += 1
            elif k == "pres":
                p = b[1]
                P.append(_p(_runs("%s. “%s.”" % (p["authors"], p["title"].rstrip("."))), before=80, keep=True))
                vs = p.get("venues", [])
                for vi, v in enumerate(vs):
                    P.append(_p(_runs(v["name"]) + _runs(" (%s)" % v.get("format", ""), italic=True) + _tab() + _runs(v.get("year", "")),
                                ind=280, tabs=[("right", TW)], keep=vi < len(vs) - 1))
            elif k == "text":
                P.append(_p(_runs(b[1]), before=40))
    if m.get("closing"):
        P.append(_p(_runs(m["closing"], italic=True), before=320))

    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    DRAW = (' xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
            ' xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')
    link = full_cv_link(cv, prof)
    # a custom CV's pages 2+ point to the full CV; titlePg leaves page 1 without that header
    sect = ('<w:sectPr>' + ('<w:headerReference w:type="default" r:id="rIdHeader"/>' if link else '') +
            '<w:footerReference w:type="default" r:id="rIdFooter"/><w:pgSz w:w="11906" w:h="16838"/>'
            '<w:pgMar w:top="1020" w:right="1020" w:bottom="1020" w:left="1020" w:header="454" w:footer="454" w:gutter="0"/>' +
            ('<w:titlePg/>' if link else '') + '</w:sectPr>')
    document = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document %s%s><w:body>%s%s</w:body></w:document>' % (W, DRAW, "".join(P), sect)
    header = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr %s>' % W +
              _p(_runs("Find the full CV at " + link, size=20)) + "</w:hdr>") if link else None

    def field(code):
        return ('<w:r><w:rPr><w:sz w:val="20"/></w:rPr><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:rPr><w:sz w:val="20"/></w:rPr><w:instrText xml:space="preserve"> %s </w:instrText></w:r>'
                '<w:r><w:rPr><w:sz w:val="20"/></w:rPr><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:rPr><w:sz w:val="20"/></w:rPr><w:t>1</w:t></w:r><w:r><w:rPr><w:sz w:val="20"/></w:rPr><w:fldChar w:fldCharType="end"/></w:r>' % code)
    footer = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr %s>' % W +
              _p(_runs("%s · Curriculum Vitae · %s" % (m.get("name", ""), m.get("asOf", "")), size=20) + _tab() + _runs("Page ", size=20) +
                 field("PAGE") + _runs(" of ", size=20) + field("NUMPAGES"), tabs=[("right", TW)]) + "</w:ftr>")
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles %s><w:docDefaults><w:rPrDefault><w:rPr>'
              '<w:rFonts w:ascii="{f}" w:hAnsi="{f}" w:cs="{f}" w:eastAsia="{f}"/><w:sz w:val="24"/><w:szCs w:val="24"/><w:lang w:val="en-GB"/>'
              '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
              '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>'
              '<w:uiPriority w:val="9"/><w:qFormat/><w:pPr><w:keepNext/><w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" w:color="000000"/></w:pBdr>'
              '<w:spacing w:before="200" w:after="100"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:smallCaps/><w:sz w:val="25"/><w:szCs w:val="25"/></w:rPr></w:style>'
              '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>'
              '<w:uiPriority w:val="9"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="80" w:after="40"/><w:outlineLvl w:val="1"/></w:pPr>'
              '<w:rPr><w:i/><w:iCs/></w:rPr></w:style></w:styles>' % W).replace("{f}", DOCX_FONT)
    numbering = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:numbering %s><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0">'
                 '<w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="300" w:hanging="220"/></w:pPr>'
                 '</w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>' % W)
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '<Relationship Id="rIdNumbering" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>'
            '<Relationship Id="rIdFooter" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>' +
            ('<Relationship Id="rIdHeader" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>' if header else '') +
            "".join('<Relationship Id="rIdHeadshot" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="%s"/>'
                    % name[5:] for name, data, ct in media) +
            "".join('<Relationship Id="%s" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="%s" TargetMode="External"/>'
                    % (rid, _x(url)) for url, rid in _DOCX_LINKS.items()) +
            '</Relationships>')
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
             '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
             '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
             '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>' +
             ('<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>' if header else '') +
             "".join('<Override PartName="/%s" ContentType="%s"/>' % (name, ct) for name, data, ct in media) +
             '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                 '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                 '</Relationships>')
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>%s — Curriculum Vitae</dc:title><dc:creator>%s</dc:creator></cp:coreProperties>'
            % (_x(m.get("name", "")), _x(m.get("name", ""))))
    # fixed timestamps, so an unchanged CV gives a byte-identical file and no new commit
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in [("[Content_Types].xml", types), ("_rels/.rels", root_rels), ("docProps/core.xml", core),
                           ("word/document.xml", document), ("word/styles.xml", styles), ("word/numbering.xml", numbering),
                           ("word/footer1.xml", footer), ("word/_rels/document.xml.rels", rels)] + \
                ([("word/header1.xml", header)] if header else []) + [(name, data) for name, data, ct in media]:
            z.writestr(zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0)), data, compress_type=zipfile.ZIP_DEFLATED)


# ─────────────────────────────────────────────────────────── homepage ──
MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
MONTHS.update({"Spring": 1, "Summer": 6, "Summers": 6, "Fall": 9, "Autumn": 9, "Winter": 12})


def start_of(dates):
    """(year, month) of the first date in a dates string, or None."""
    m = re.search(r"([A-Za-z]+)?\.?\s*['’](\d\d)\b", dates or "")
    if m:
        return 2000 + int(m.group(2)), MONTHS.get((m.group(1) or "").title(), 0)
    m = re.search(r"([A-Za-z]+)\.?\s+((?:19|20)\d\d)\b", dates or "")
    if m and m.group(1).title() in MONTHS:
        return int(m.group(2)), MONTHS[m.group(1).title()]
    m = re.search(r"\b(19|20)(\d\d)\b", dates or "")
    return (int(m.group()), 0) if m else None


def site_dates(d):
    return to_html(re.sub(r"\s*\n\s*", " ", d or ""))


CATS = [("research", "Research", "Research"), ("pub", "Publications", "Publication"), ("presentation", "Presentations", "Presentation"),
        ("award", "Awards", "Award"), ("talk", "Talks", "Talk"), ("feature", "Features", "Feature"), ("teaching", "Teaching", "Teaching"),
        ("service", "Service", "Service"), ("community", "Community", "Community"), ("leadership", "Leadership", "Leadership"),
        ("education", "Education", "Education")]


def timeline(cv):
    items = []

    def add(key, cat, title, dates, sub="", bl=(), cls="", plain=False):
        items.append(dict(key=key, cat=cat, title=title, sub=sub, bl=list(bl), dates=dates, cls=cls, plain=plain))

    certs = []
    for sec in cv["sections"]:
        kind, t = sec.get("site"), sec["type"]
        if t == "entries":
            for g in sec.get("groups", []):
                for e in g.get("entries", []):
                    if not shown(e, "site"):
                        continue
                    head = e["heading"]
                    sub = " – ".join(x for x in (e.get("org"), e.get("note")) if x)
                    if kind == "research" and not sub:
                        mm = re.match(r"(.+?)\.\s+((?:PI|Mentor|Supervisor)s?:.+)$", head)
                        if mm:
                            head, sub = mm.group(1), mm.group(2)
                    cat = e.get("kind") or g.get("kind") or kind
                    cls = {"science": "c-sci", "history": "c-his"}.get(g.get("field", ""), "")
                    add(start_of(e.get("dates")), cat, to_html(head, strip_bold=True), site_dates(e.get("dates")),
                        to_html(sub), [to_html(b) for b in bullets(e, "site")], cls)
        elif t == "publications":
            for g in sec.get("groups", []):
                for p in g.get("items", []):
                    if not shown(p, "site"):
                        continue
                    sub = "%s. %s" % (to_html(p["authors"]), to_html(p.get("venue", "")))
                    if p.get("doi"):
                        sub += ' &middot; <a href="https://doi.org/%s">doi:%s</a>' % (html.escape(p["doi"]), html.escape(p["doi"]))
                    y = int(p.get("year") or 0) or None
                    add((y, 13 if g.get("status") == "published" else 0) if y else None, "pub", to_html(p["title"]),
                        "Published" if g.get("status") == "published" else "In preparation", sub)
        elif t == "presentations":
            for p in sec.get("items", []):
                if not shown(p, "site"):
                    continue
                byyear = {}
                for v in p.get("venues", []):
                    ym = re.search(r"(19|20)\d\d", v.get("year", ""))
                    y = int(ym.group()) if ym else None
                    label = to_html(v["name"])
                    if v.get("year", "") and not re.fullmatch(r"\d{4}", v["year"].strip()):
                        label += " (%s)" % html.escape(v["year"].split()[0])
                    byyear.setdefault(y, []).append("%s, %s" % (label, html.escape(v.get("format", "").lower())))
                for y, vs in byyear.items():
                    add((y, 1) if y else None, "presentation", to_html(p["title"]), str(y or ""), to_html(p["authors"]), vs)
        elif t == "list":
            for it in sec.get("items", []):
                if not shown(it, "site"):
                    continue
                y = it.get("year")
                if not y:
                    ym = re.findall(r"\b(?:19|20)\d\d\b", it["text"])
                    y = int(ym[-1]) if ym else None
                add((int(y), 0) if y else None, it.get("kind") or kind, to_html(it["text"]), str(y or ""), plain=True)
        elif t == "flatlist":
            certs += [to_html(it["text"]) for it in sec.get("items", []) if shown(it, "site")]
    return items, certs


# ──────────────────────────────────────────────────────────── protein ──
# The homepage "protein" is generated from the tags in cv.json ("tagset", and "tags" on each entry).
# Visible tags are named on the page; hidden ones still shape it, but only their kind is published.
KIND = {"activity": "a", "subject": "i", "quality": "q", "keyword": "k"}
LEAD_VERB = re.compile(r"^(Led|Leads?|Started|Taught|Teach\w*|Received|Won|Designed|Ran|Built|Develop\w*|Co-?founded|Founded|Organi[sz]ed|"
                       r"Coordinated|Mentored|Trained|Wrote|Edited|Reviewed|Presented|Created|Managed?|Model+ed|Analy[sz]ed|Conducted|"
                       r"Contributed|Selected|Awarded|Served?|Planned|Instructed|Represented|Translated|Supported|Investigat\w+|Stud\w+|"
                       r"Examin\w+|Explor\w+|Mapp?\w*|Help\w*|Design\w*|Running|Establish\w*|Recruit\w*|Host\w*|Moderat\w+|Assist\w*|"
                       r"Guid\w*|Oversaw|Overs\w+|Direct\w*|Deriving|Applying|Synthesi[sz]ing|Arguing|Examining)$", re.I)


def plain(s):
    return html.unescape(re.sub(r"<[^>]+>", "", to_html(s or "", strip_bold=True))).strip()


def short_of(text):
    t = re.split(r"(?<=\w)[.,;:]\s", plain(text), maxsplit=1)[0]
    return t if len(t) <= 38 else t[:36].rstrip() + "…"


def decimal_start(dates, fallback):
    s = start_of(dates)
    return round(s[0] + (max(s[1], 1) - 1) / 12, 3) if s else fallback


def protein_data(cv):
    tagset = cv.get("tagset") or []
    if not tagset:
        return None
    index = {t["id"]: i for i, t in enumerate(tagset)}
    tags = []
    for t in tagset:
        d = {"k": KIND.get(t.get("kind"), "k")}
        if t.get("visible"):
            d["n"] = t.get("name", "")
            if d["k"] == "a" and t.get("verb"):
                d["v"] = t["verb"]
            if d["k"] == "q" and t.get("verbs"):
                d["v"] = "Verbs: " + t["verbs"]
        else:
            d["h"] = 1
        tags.append(d)
    m = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+((?:19|20)\d\d)", cv["meta"].get("asOf", ""))
    now = int(m.group(2)) + (MONTHS.get(m.group(1).title(), 6) - 1) / 12 if m else 2026.5
    undated = round(now - 1, 3)
    out = []

    def add(sec, obj, text, dates, t, verbs=()):
        g = [index[x] for x in obj.get("tags", []) if x in index]
        out.append({"s": smart_quotes(obj.get("short") or "") or short_of(text), "title": plain(text), "sec": sec["title"], "d": dates,
                    "v": list(verbs)[:3], "t": t, "g": g})

    for sec in cv["sections"]:
        t = sec["type"]
        for g in sec.get("groups", []):
            for e in g.get("entries", []):
                if shown(e, "site"):
                    vs = []
                    for b in bullets(e, "site"):
                        w = plain(b).split(" ", 1)[0]
                        if LEAD_VERB.match(w) and w.lower() not in vs:
                            vs.append(w.lower())
                    add(sec, e, e["heading"], plain(re.sub(r"\s*\n\s*", " ", entry_dates(e))), decimal_start(entry_dates(e), undated), vs)
            for p in g.get("items", []):
                if shown(p, "site"):
                    y = int(p.get("year") or 0)
                    add(sec, p, p["title"], ("Published " if g.get("status") == "published" else "In preparation, ") + (str(y) if y else ""),
                        y + .5 if y else undated)
        for it in sec.get("items", []):
            if not shown(it, "site"):
                continue
            if t == "presentations":
                ys = sorted({int(x.group()) for v in it.get("venues", []) for x in [re.search(r"(19|20)\d\d", v.get("year", ""))] if x})
                add(sec, it, it["title"], (str(ys[0]) + ("–" + str(ys[-1]) if ys[-1] != ys[0] else "")) if ys else "", ys[0] + .5 if ys else undated)
            elif it.get("text", "").strip():
                y = it.get("year") or (re.findall(r"\b(?:19|20)\d\d\b", it["text"]) or [None])[-1]
                add(sec, it, it["text"], str(y or ""), int(y) + .5 if y else undated)
    if not any(e["g"] for e in out):
        return None
    return {"now": round(max([now] + [e["t"] for e in out]) + .08, 3), "tags": tags, "entries": out}


def protein_section(data):
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    n = len(data["entries"])
    return f'''<section class="wrap sec" id="protein" aria-labelledby="pr-h">
  <div class="sec-h"><h2 id="pr-h">The CV as a protein</h2><p>Every dot is one of the {n} entries on this page. The surface bulges toward the kinds of work I do, and its colours show what the work is about. Drag to turn it; tap a dot to see the entry.</p></div>
  <div class="protein" id="protein-stage">
    <canvas class="pr-gl" aria-hidden="true"></canvas>
    <canvas class="pr-ov" tabindex="0" role="img" aria-label="A turning 3D surface built from the entries in Kabir's CV. Use the arrow keys to turn it. The same entries are listed on this page."></canvas>
    <div class="pr-axes"></div>
    <div class="pr-switches" role="group" aria-label="Show on the protein">
      <button type="button" class="pr-sw" data-k="axis" aria-pressed="true">Axis</button>
      <button type="button" class="pr-sw" data-k="nodes" aria-pressed="true">Nodes</button>
      <button type="button" class="pr-sw" data-k="names" aria-pressed="false">Names</button>
    </div>
    <div class="pr-hot"><p class="kicker">Hotspots &middot; what the work is about</p><div class="pr-chips"></div></div>
    <div class="pr-grow">
      <button type="button" class="pr-play" aria-label="Watch it grow"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.5v11l9-5.5z" fill="currentColor"/></svg></button>
      <label class="sr-only" for="pr-year">Grow the protein up to a date</label>
      <input type="range" id="pr-year" step="0.01">
      <output for="pr-year"></output>
    </div>
    <div class="pr-pill" hidden></div>
    <aside class="pr-card" aria-live="polite" hidden>
      <button type="button" class="pr-x" aria-label="Close"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M3.5 3.5l9 9M12.5 3.5l-9 9"/></svg></button>
      <p class="pr-meta"></p><h3></h3><p class="pr-verbs"></p><ul class="pr-tags"></ul><p class="pr-rel"></p>
    </aside>
    <p class="pr-nogl" hidden>This view needs WebGL, which this browser has turned off. Every entry is listed above.</p>
  </div>
  <script type="application/json" id="protein-data">{blob}</script>
</section>
'''


# ──────────────────────────────────────────────────────────────── why ──
# site.why in cv.json (edited in admin): {"shared", "molecules", "manuscripts"}, the two stories split
# into paragraphs by blank lines. The archived Diptych homepage shows them side by side.
def why_paras(text):
    return "".join(f"<p>{to_html(p.strip())}</p>" for p in re.split(r"\n\s*\n", text or "") if p.strip())


def why_section(cv):
    """The archived Diptych homepage: the two stories, molecules and manuscripts, side by side."""
    w = cv.get("site", {}).get("why") or {}
    sci, his = why_paras(w.get("molecules")), why_paras(w.get("manuscripts"))
    if not (sci and his):
        return ""
    shared = f'<p class="why-shared">{to_html(w["shared"])}</p>' if w.get("shared") else ""
    return f'''<section class="wrap" aria-labelledby="why-h">
  <h2 class="sr-only" id="why-h">Why molecules and manuscripts</h2>
  {shared}
  <div class="why">
    <div class="why-story why-story--s"><h2>Molecules</h2>{sci}</div>
    <div class="why-story why-story--h"><h2>Manuscripts</h2>{his}</div>
  </div>
</section>

'''


# ──────────────────────────────────────────────────────────── linkedin ──
# site.linkedin in cv.json lists post links (added in admin); tools/linkedin.py, run just before this
# script by the GitHub Action, reads each post's text and picture into data/linkedin.json.
LI_FIELDS = {"science": ("li--sci", "Science"), "history": ("li--his", "History")}


def li_date(post_id):
    # LinkedIn post ids carry their own timestamp: the top bits are milliseconds since 1970
    ms = int(post_id) >> 22
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime("%b %Y")


def li_href(p):
    u = (p.get("url") or "").split("?")[0]
    if re.match(r"https://(www\.)?linkedin\.com/(posts|feed/update)/", u):
        return u
    return "https://www.linkedin.com/feed/update/urn:li:%s:%s/" % (p.get("kind", "activity"), p["id"])


def linkedin_section(cv):
    li = cv.get("site", {}).get("linkedin") or {}
    posts = [p for p in li.get("posts", []) if str(p.get("id", "")).isdigit()]
    if not posts:
        return ""
    cache = {}
    path = os.path.join(ROOT, "data", "linkedin.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            cache = json.load(f).get("posts", {})
    posts.sort(key=lambda p: int(p["id"]), reverse=True)
    esc = html.escape
    cards = []
    for p in posts[:max(1, min(6, int(li.get("show", 3))))]:
        got = cache.get(p["id"], {})
        text = " ".join((p.get("text") or got.get("text") or "").split())
        img = got.get("image", "")
        if img and not os.path.exists(os.path.join(ROOT, img)):
            img = ""
        cls, label = LI_FIELDS.get(p.get("field"), ("li--other", ""))
        kick = (label + " &middot; " if label else "") + li_date(p["id"])
        if img:
            media = f'<div class="li-media"><img src="{esc(img)}" alt="" loading="lazy"></div>'
        else:
            parts = re.split(r"(?<=[.!?])\s+", text, maxsplit=1) if text else ["A post on LinkedIn"]
            first, rest = parts[0], (parts[1] if len(parts) > 1 else "")
            if len(first) <= 140:
                quote, text = esc(first), rest.strip()     # the card goes on from the second sentence
            else:
                quote = esc(first[:137].rsplit(" ", 1)[0]) + "&hellip;"
            media = f'<div class="li-media li-media--quote"><p>{quote}</p></div>'
        body = f'<p class="li-text">{esc(text)}</p>' if text else ""
        cards.append(f'<a class="li-card {cls}" href="{esc(li_href(p))}" rel="noopener">{media}'
                     f'<div class="li-body"><p class="kicker li-kick">{kick}</p>{body}<span class="li-go">Read on LinkedIn &nearr;</span></div></a>')
    return f'''<section class="wrap sec" id="linkedin" aria-labelledby="li-h">
  <h2 class="sr-only" id="li-h">Latest posts on LinkedIn</h2>
  <div class="li-row" tabindex="0" aria-label="Latest LinkedIn posts">{"".join(cards)}</div>
</section>
'''


# ─────────────────────────────────────────────────────────── page parts ──
CSS_V = 28
# the menu, in order; { } (pager.js) steps through the same pages with Home in front
NAV = [("cv.html", "CV"), ("science.html", "Science"), ("history.html", "History"), ("about.html", "About")]
INDEX = ("site-index.html", "Index")   # last in the site's menu; the archived homepages keep the four above
INTRO = ("I design therapeutic peptides with KumarLab, work on computational protein design at Imperial College London, "
         "and build mathematical models of systems too messy to measure directly at NJIT. As an Emerging Scholars Research "
         "Fellow at the Harvard Sikh Center, I study how the early Khalsa came to speak for the Sikh panth.")


def site_header(current=None):
    links = "".join('\n    <a href="{}"{}>{}</a>'.format(h, ' aria-current="page"' if h == current else "", n) for h, n in NAV + [INDEX])
    return f'''<header class="wrap top">
  <a class="brand" href="./">Kabir Singh<span class="pa" lang="pa">ਕਬੀਰ ਸਿੰਘ</span></a>
  <nav class="nav" aria-label="Site">{links}
  </nav>
</header>'''


def site_footer(m):
    esc = html.escape
    email = esc(m.get("email", ""))
    return f'''<footer class="foot">
  <div class="wrap">
    <p class="meta"><span class="open">Open to correspondence</span> &middot; <a href="mailto:{email}">{email}</a><br>Last updated {esc(m.get("asOf", ""))} &middot; <a href="khyalee/">Khyal<span class="pa" lang="pa">ਖ਼ਿਆਲ</span></a> &middot; <a href="curious.html">The long way round</a> &middot; <a href="admin.html">Admin</a></p>
    <div class="sign-off">
      <p class="couplet" lang="fa" dir="rtl" title="Deg o tegh o fateh o nusrat-i bedirang, yāft az Nānak Gurū Gobind Singh">دیگ و تیغ و فتح و نصرت بیدرنگ<br>یافت از نانک گورو گوبند سنگه</p>
      <p class="pa" lang="pa">ਅਕਾਲ ਸਹਾਇ</p>
    </div>
  </div>
</footer>'''


# every page in the text-first design opens the same way
BEAT_JS_V = 4
FONT_PRELOAD = ('<link rel="preload" href="fonts/ibm-plex-mono-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>\n'
                '<link rel="preload" href="fonts/newsreader-latin-var.woff2" as="font" type="font/woff2" crossorigin>')


def page_head(title, canonical, desc, extra="", top=""):
    esc = html.escape
    return f'''<meta charset="utf-8">{top}
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{esc(title)}</title>
<link rel="canonical" href="https://kabirsinghji.github.io/{canonical}">
<meta name="description" content="{esc(desc)}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="https://kabirsinghji.github.io/{canonical}">
<meta property="og:image" content="https://kabirsinghji.github.io/og-image.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="favicon-32.png" type="image/png" sizes="32x32">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
{FONT_PRELOAD}
<link rel="stylesheet" href="style.css?v={CSS_V}">
<script src="theme.js?v=5"></script>
<script src="peek.js?v=10" defer></script>
<script src="pager.js?v=2" defer></script>
<script src="beat.js?v={BEAT_JS_V}" defer></script>{extra}'''


def build_diptych(cv):
    """home-diptych.html: the homepage as it was until October 2026, kept as one of the archived designs."""
    m = cv["meta"]
    esc = html.escape
    linkedin_html = linkedin_section(cv)
    why_html = why_section(cv)
    intro_html = f'\n    <p class="intro">{INTRO}</p>'
    projects = cv.get("site", {}).get("projects", [])

    def leaf(kind, field, kicker, question, img, alt, cap, href, go):
        lis = "".join('<li><a href="{}"><span class="t">{}</span><span class="y">{}</span><span class="st">{}</span></a></li>'.format(
            esc(p.get("href", "#")), to_html(p["title"]), to_html(p.get("years", "")), to_html(p.get("status", "")))
            for p in projects if p.get("field") == field)
        return f'''<article class="leaf leaf--{kind}">
      <figure><img src="{img}" alt="{alt}" loading="lazy"><figcaption>{cap}</figcaption></figure>
      <div class="leaf-body">
        <p class="kicker">{kicker}</p>
        <h2>{question}</h2>
        <ol>{lis}</ol>
        <a class="go" href="{href}">{go} &rarr;</a>
      </div>
    </article>'''

    # first published paper for the "Selected work" card
    pub = None
    for sec in cv["sections"]:
        if sec["type"] == "publications":
            for g in sec.get("groups", []):
                if g.get("status") == "published":
                    pub = next((p for p in g.get("items", []) if shown(p, "site")), None)
                    if pub:
                        break
    pub_card = ""
    if pub:
        href = "https://doi.org/" + esc(pub["doi"]) if pub.get("doi") else "science.html"
        pub_card = f'''<a class="card card--pub" href="{href}">
      <div class="card-body">
        <p class="kicker">Peer-reviewed &middot; {esc(str(pub.get("year", "")))}</p>
        <h3>{to_html(pub["title"])}</h3>
        <p>{to_html(pub["authors"])}</p>
        <p class="venue">{to_html(pub.get("venue", ""))}</p>
        <span class="more">Read the paper &nearr;</span>
      </div>
      <div class="img"><img src="structures/cap8-glialcam.webp" alt="CAP8 (green) bound in the antigen-binding site of an anti-GlialCAM autoantibody" loading="lazy" width="733" height="894"></div>
    </a>'''

    linkedin = esc(m.get("linkedin", ""))

    return f'''<!DOCTYPE html>
<!-- GENERATED from data/cv.json by tools/build.py. Edit through admin.html; changes made here are overwritten on the next build. -->
<html lang="en" data-home="diptych">
<head>
<meta charset="utf-8">
<script src="home.js?v={HOME_JS_V}"></script>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Kabir Singh — the Diptych homepage</title>
<link rel="canonical" href="https://kabirsinghji.github.io/home-diptych.html">
<meta name="description" content="Kabir Singh — Mathematical Biology, NJIT. Computational protein and peptide design, MAPK/ERK pathway modelling, the history of medicine, and early modern Sikh history.">
<meta property="og:title" content="Kabir Singh">
<meta property="og:description" content="Mathematical Biology at NJIT. Computational protein and peptide design, MAPK/ERK pathway modelling, the history of medicine, and early modern Sikh history.">
<meta property="og:url" content="https://kabirsinghji.github.io/">
<meta property="og:image" content="https://kabirsinghji.github.io/og-image.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:type" content="profile">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="favicon-32.png" type="image/png" sizes="32x32">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="preload" href="fonts/spectral-latin-300-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="fonts/hanken-grotesk-latin-var.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="style.css?v={CSS_V}">
<script src="theme.js?v=5"></script>
<script src="peek.js?v=10" defer></script>
<script src="pager.js?v=2" defer></script>
<script src="beat.js?v={BEAT_JS_V}" defer></script>
<script type="application/ld+json">
{{
  "@context": "https://schema.org",
  "@type": "Person",
  "name": "Kabir Singh",
  "url": "https://kabirsinghji.github.io/",
  "image": "https://kabirsinghji.github.io/photo.webp",
  "description": "Mathematical Biology at NJIT. Computational protein and peptide design, MAPK/ERK pathway modelling, the history of medicine, and early modern Sikh history.",
  "affiliation": {{ "@type": "CollegeOrUniversity", "name": "New Jersey Institute of Technology", "url": "https://www.njit.edu/" }},
  "sameAs": ["https://www.linkedin.com/in/kabir-singh-ji", "https://orcid.org/0009-0002-5159-5879", "https://scholar.google.com/citations?user=-RpJmPsAAAAJ"]
}}
</script>
</head>
<body class="home">
{site_header()}
<main>

<section class="wrap hero" aria-label="Introduction">
  <div>
    <p class="kicker">Mathematical Biology &middot; NJIT Honors College &middot; Class of 2027</p>
    <div class="names"><h1>Kabir Singh</h1><p class="pa-name" lang="pa">ਕਬੀਰ ਸਿੰਘ</p></div>
    <p class="thesis">I study <em class="s">molecules</em> and <em class="h">manuscripts</em>.</p>{intro_html}
    <ul class="contact">
      <li><a class="pill" href="cv/cv.pdf">Full CV (PDF)</a></li>
      <li><a href="mailto:{esc(m.get("email", ""))}">{esc(m.get("email", ""))}</a></li>
      <li><a href="{linkedin}">LinkedIn</a></li>
      <li><a href="https://orcid.org/0009-0002-5159-5879">ORCID</a></li>
      <li><a href="https://scholar.google.com/citations?user=-RpJmPsAAAAJ">Google Scholar</a></li>
    </ul>
  </div>
  <figure class="arch"><img src="photo-arch.webp" alt="Portrait of Kabir Singh in a khaki turban and dark suit" width="716" height="895" fetchpriority="high"></figure>
</section>

{linkedin_html}{why_html}<section class="wrap" aria-label="Two lines of work">
  <div class="diptych">
    {leaf("s", "science", "Science", "How do you design a peptide to do one specific thing to one specific target?",
          "research-lab-800.webp", "Kabir Singh at a workstation running PyMOL beside an RMSD-versus-energy docking plot", "Docking analysis, KumarLab", "science.html", "Scientific research")}
    {leaf("h", "history", "History", "How do institutions decide what counts as authoritative teaching?",
          "sangat-woodcut.webp", "Early printed illustration of a Sikh sangat seated before a granthi, with the Mool Mantar in Gurmukhi", "The sangat hearing katha, early print", "history.html", "History research")}
  </div>
</section>

<section class="wrap sec" aria-labelledby="sel-h">
  <div class="sec-h"><h2 id="sel-h">Selected work</h2></div>
  <div class="selected">
    {pub_card}
    <a class="card card--video" href="sikh-studies.html">
      <div class="img"><img src="hsc-pitch-poster.webp" alt="Title card: Dissemination and the Making of Khalsa Authority in a Contested Panth, Harvard Sikh Center" loading="lazy" width="1280" height="720"><span class="play" aria-hidden="true"></span></div>
      <div class="card-body">
        <p class="kicker">Video &middot; about seven minutes</p>
        <h3>Dissemination and the making of Khalsa authority in a contested panth</h3>
        <span class="more">Watch the introduction &rarr;</span>
      </div>
    </a>
  </div>
</section>

</main>

{site_footer(m)}
</body>
</html>
'''


# ─────────────────────────────────────────────────────── text-first pages ──
# The homepage, the CV and "the long way round" share one layout: a label on the left and rows on the
# right (style.css .d-sec / .d-row). Everything below reads cv.json, so a save in admin.html updates it.
NOW_MONTH = None   # (year, month) of meta.asOf, set in main()


def entries(cv, sec_id):
    for sec in cv["sections"]:
        if sec["id"] == sec_id:
            for g in sec.get("groups", []) or [{"entries": sec.get("entries", [])}]:
                for e in g.get("entries", []):
                    if shown(e, "site"):
                        yield g, e


def short_title(e):
    """A short name for an entry: its own "short", else the heading without the role and the PI."""
    if e.get("short"):
        return to_html_inline(smart_quotes(e["short"]))
    h = re.split(r"\.\s+(?:PI|Mentor|Supervisor|Dr\.)", e["heading"])[0]
    h = re.sub(r"^Undergraduate Researcher,\s*", "", h)
    return to_html_inline(h, strip_bold=True)


def d_row(when, what, href=None, extra=""):
    if href:
        return f'<li><a class="d-row" href="{href}"><span class="when">{when}</span><span class="what">{what}</span></a></li>'
    return f'<li class="d-row"><span class="when">{when}</span><span class="what">{what}{extra}</span></li>'


def d_sec(label, body, sec_id="", sub=""):
    idattr = f' id="{sec_id}"' if sec_id else ""
    return f'<section class="wrap d-sec"{idattr}><h2>{label}{sub}</h2><div class="d-body">{body}</div></section>\n'


def rows(items):
    return '<ul class="d-rows">' + "".join(items) + "</ul>"


def published(cv):
    for sec in cv["sections"]:
        if sec["type"] == "publications":
            for g in sec.get("groups", []):
                for p in g.get("items", []):
                    if shown(p, "site"):
                        yield g, p


def pub_row(g, p):
    esc = html.escape
    done = g.get("status") == "published"
    when = esc(str(p.get("year", ""))) if done else "In preparation"
    venue = to_html(p.get("venue", ""))
    href = "https://doi.org/" + esc(p["doi"]) if p.get("doi") else None
    title = f'<b>{to_html(p["title"])}</b>'
    if href:
        title = f'<a href="{href}">{title}</a>'
    return d_row(when, f'{title} <span class="grey">{to_html(p["authors"])}. {venue}</span>')


NOW_JS = """<script>
/* "where it's currently …": New Jersey time, kept current */
(function () {
  var el = document.querySelector('.now-time');
  if (!el) return;
  function tick() { try { el.textContent = new Date().toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', timeZone: 'America/New_York' }); } catch (e) {} }
  tick(); setInterval(tick, 30000);
})();
</script>"""


# The homepage paragraph. A phrase in <a class="o" href="#say-KEY"> opens the <span class="m" data-m="KEY">
# that follows it (open.js); every other link goes to the page or section that says more.
HOME_PARA = """I&rsquo;m an aspiring physician-scientist studying
<a class="o" href="#say-mathbio">mathematical biology</a><span class="m" data-m="mathbio" hidden> the point where mathematics takes over from biology because of practical limits on what can be measured or tested directly. It covers everything from population modelling to cell growth to drug design, which is where I spend most of my time. I major in it with minors in Biomedical Engineering Technology, History, and Philosophy &amp; Applied Ethics, and honors tracks in Medical Humanities and Global Studies; here is <a href="cv.html#education">the degree in full</a></span>
at NJIT&rsquo;s Albert Dorman Honors College, class of 2027, and working as
<a class="o" href="#say-emt">an EMT</a><span class="m" data-m="emt" hidden> licensed in New Jersey, riding with the NJIT First Aid Squad and before that the Marlboro First Aid Squad, with over 2,000 hours across EMS roles; I also teach <a href="cv.html#clinical">Stop the Bleed</a>, in English and Punjabi, at New Jersey gurdwaras</span>.
I design <a class="o" href="#say-peptides">therapeutic peptides</a><span class="m" data-m="peptides" hidden> cyclic ones: <a href="science.html#ms">one that blocks the autoantibodies of multiple sclerosis</a>, published in 2026, and <a href="science.html#fertilization">one that blocks fertilization</a>, a non-hormonal male contraceptive with a manuscript and a patent application in preparation</span>
with KumarLab, work on <a href="science.html#bagel">computational protein design</a> at Imperial College London, and build
<a class="o" href="#say-models">mathematical models</a><span class="m" data-m="models" hidden> so far of <a href="science.html#amyloid">amyloid aggregation as a self-exciting process</a> and of <a href="science.html#mapk">the MAPK/ERK pathway in cancer</a></span>
of systems too messy to measure directly. As an Emerging Scholars Research Fellow at the Harvard Sikh Center I study how <a href="sikh-studies.html">the early Khalsa</a> came to speak for the Sikh panth; I have also mapped religion in <a href="medieval-italy.html">the medieval Italian city</a> and am studying how American medicine learned to talk about <a href="history-of-medicine.html">dying</a>.
The rest is in <a class="o" href="#say-cv">my CV</a><span class="m" data-m="cv" hidden> which has
<a href="cv.html">a timeline since 2023</a>, <a href="cv.html#education">education</a>, <a href="cv.html#research">research experience</a>, <a href="cv.html#publications">publications and manuscripts</a>, <a href="cv.html#presentations">presentations</a>, <a href="cv.html#features">lectures and features</a>, <a href="cv.html#funding">funding and honours</a>, <a href="cv.html#skills">skills and languages</a>, <a href="cv.html#clinical">clinical and translational work</a>, <a href="cv.html#service">academic service</a>, <a href="cv.html#leadership">leadership and community</a>, <a href="cv.html#certifications">certifications</a>, <a href="cv.html#interests">interests</a> and, for the curious, <a href="cv.html#protein">the whole of it as a protein</a>; it is also a file, as <a href="cv/cv.pdf">PDF</a>, <a href="cv/cv.docx">Word</a> or <a href="cv/cv.txt">plain text</a></span>
and in what I do <a href="about.html#beyond-h">beyond research</a>. I&rsquo;m based in New Jersey, where it&rsquo;s currently <span class="now-time">daytime somewhere</span>."""


def build_index(cv):
    """index.html: the homepage. One paragraph that opens, and how to reach me, on one screen (style.css,
    "the homepage: one screen, one paragraph that opens")."""
    m = cv["meta"]
    esc = html.escape
    email = esc(m.get("email", ""))
    body = f'''  <div class="sheet">
<div class="para" id="para">
{HOME_PARA}
</div>
  </div>
  <div class="reach">
    <p><a href="mailto:{email}">{email}</a></p>
    <p class="links"><a href="cv/cv.pdf">CV, PDF</a><a href="{esc(m.get("linkedin", ""))}">LinkedIn</a><a href="{ORCID}">ORCID</a><a href="{SCHOLAR}">Scholar</a></p>
    <p class="how"><span class="swatch"></span>Anything highlighted opens here.</p>
  </div>
'''
    return f'''<!DOCTYPE html>
<!-- GENERATED from data/cv.json by tools/build.py. Edit through admin.html; changes made here are overwritten on the next build. -->
<html lang="en">
<head>
{page_head("Kabir Singh", "", "Kabir Singh — aspiring physician-scientist, Mathematical Biology at NJIT. Computational peptide design, MAPK/ERK pathway modelling, the history of medicine, and early modern Sikh history.", top=f'''
<script src="arrival.js?v={ARRIVAL_JS_V}"></script>''', extra='''
<script src="open.js?v=2" defer></script>
<noscript><style>.m[hidden] { display: inline; }</style></noscript>''')}
<script type="application/ld+json">
{{
  "@context": "https://schema.org",
  "@type": "Person",
  "name": "Kabir Singh",
  "url": "https://kabirsinghji.github.io/",
  "image": "https://kabirsinghji.github.io/photo.webp",
  "description": "Mathematical Biology at NJIT. Computational protein and peptide design, MAPK/ERK pathway modelling, the history of medicine, and early modern Sikh history.",
  "affiliation": {{ "@type": "CollegeOrUniversity", "name": "New Jersey Institute of Technology", "url": "https://www.njit.edu/" }},
  "sameAs": ["https://www.linkedin.com/in/kabir-singh-ji", "{ORCID}", "{SCHOLAR}"]
}}
</script>
</head>
<body class="home-d">
{site_header()}
<main class="home-main">
{body}</main>

{site_footer(m)}
{NOW_JS}
</body>
</html>
'''


# the threads since starting at NJIT, as bars: research by field, emergency medicine, editing and study abroad
GANTT_EXTRA = [("clinical", r"First Aid Squad", "g-med"), ("service", r"Journal of Young Investigators", "g-oth"),
               ("education", r"Lund", "g-oth")]


def ranges(dates, now):
    """[(start, end)] in months since year 0 for each range in a dates string; Present = now."""
    out = []
    for part in re.split(r",\s*\n?|\n", dates or ""):
        bits = re.split(r"\s*[–-]\s*", part.strip())
        a = start_of(bits[0])
        if not a:
            continue
        if len(bits) > 1 and "Present" in bits[1]:
            b = now
        elif len(bits) > 1 and start_of(bits[1]):
            b = start_of(bits[1])
        else:
            b = a
        to_m = lambda ym: ym[0] * 12 + max(ym[1], 1) - 1
        out.append((to_m(a), to_m(b) + 1))
    return out


def gantt(cv):
    now = NOW_MONTH
    t0 = 2023 * 12 + 8                     # September 2023, the first term at NJIT
    t1 = 2027 * 12 + 5                     # end of May 2027, the expected degree
    rows_ = []
    for g, e in entries(cv, "research"):
        cls = {"science": "g-sci", "history": "g-his"}.get(g.get("field", ""), "g-med")
        rows_.append((short_title(e), cls, ranges(e.get("dates"), now)))
    for sec_id, pat, cls in GANTT_EXTRA:
        for g, e in entries(cv, sec_id):
            if e.get("roles"):                         # one bar per matching role, named after its organisation
                for r in e["roles"]:
                    if re.search(pat, r.get("title", "") + " " + r.get("org", "")):
                        rows_.append((to_html_inline(r.get("org") or r.get("title", "")), cls, ranges(r.get("dates"), now)))
            elif re.search(pat, e["heading"] + " " + e.get("org", "")):
                name = short_title(e)
                rows_.append((name, cls, ranges(e.get("dates"), now)))
    pct = lambda v: "%.2f%%" % ((min(max(v, t0), t1) - t0) / (t1 - t0) * 100)
    out = []
    for name, cls, rs in rows_:
        if not rs:
            continue
        early = min(a for a, b in rs) < t0
        bars = "".join(f'<span class="g-bar" style="left:{pct(a)};width:calc({pct(b)} - {pct(a)})"></span>' for a, b in rs if b > t0)
        lbl = name + (f' <span style="color:var(--soft)">since {min(a for a, b in rs) // 12}</span>' if early else "")
        out.append(f'<div class="g-row {cls}"><span class="g-name">{lbl}</span><span class="g-track">{bars}</span></div>')
    years = "".join(f'<span class="g-tick" style="left:{pct(y * 12)}">{y}</span>' for y in range(2024, 2028))
    grid = "".join(f'<span class="g-grid" style="left:{pct(y * 12)}"></span>' for y in range(2024, 2028))
    nowline = f'<span class="g-now" style="left:{pct(now[0] * 12 + now[1])}"></span>'
    legend = ('<ul class="gantt-legend"><li class="g-sci">science</li><li class="g-his">history</li>'
              '<li class="g-med">emergency medicine</li><li class="g-oth">editing &amp; study abroad</li><li class="g-axis">to the degree, May 2027</li></ul>')
    return f'''<div class="gantt">{legend}
  <div class="gantt-axis"><span></span><span class="g-track">{years}</span></div>
  <div class="gantt-body"><div class="gantt-axis" style="position:absolute;inset:0;pointer-events:none"><span></span><span class="g-track" style="height:100%">{grid}{nowline}</span></div>{"".join(out)}</div>
  <div class="gantt-foot"><span></span><div><span class="t" style="left:{pct(now[0] * 12 + now[1])}">today</span></div></div>
</div>'''


def cv_sections(cv):
    """Every section of the CV as label-and-rows."""
    out = []
    for sec in cv["sections"]:
        t, title = sec["type"], to_html_inline(sec["title"])
        items = []
        if t == "entries":
            for g in sec.get("groups", []):
                if g.get("title") and len(sec.get("groups", [])) > 1:
                    items.append(f'<li class="d-row" style="border-top-color:var(--ink)"><span class="when"></span><span class="what" style="font-family:var(--mono);font-size:.78rem;color:var(--soft)">{to_html_inline(g["title"])}</span></li>')
                for e in g.get("entries", []):
                    if not shown(e, "site"):
                        continue
                    bl = [to_html(b) for b in bullets(e, "site")]
                    extra = ""
                    for r in e.get("roles") or []:
                        extra += f'<p class="d-role">{to_html(role_text(r))} <span class="grey">{site_dates(r.get("dates"))}</span></p>'
                    extra += "<ul>" + "".join(f"<li>{b}</li>" for b in bl) + "</ul>" if bl else ""
                    for pr in e.get("projects") or []:
                        pb = [to_html(b) for b in bullets(pr, "site")] + ([to_html(pr["status"])] if (pr.get("status") or "").strip() else [])
                        extra += (f'<p class="d-project"><em>{to_html(pr["title"])}</em></p>' if (pr.get("title") or "").strip() else "")
                        extra += "<ul>" + "".join(f"<li>{b}</li>" for b in pb) + "</ul>" if pb else ""
                    if e.get("photo"):
                        alt = html.escape(plain(e.get("photoAlt") or ""), quote=True)
                        cap = f"<figcaption>{to_html(e['photoAlt'])}</figcaption>" if e.get("photoAlt") else ""
                        extra += f'<figure class="d-photo"><img src="{html.escape(e["photo"], quote=True)}" alt="{alt}" loading="lazy">{cap}</figure>'
                    figs = "; ".join(html.escape(e[k].strip()) for k in ("amount", "selectivity") if (e.get(k) or "").strip())
                    sub = " – ".join(to_html(x) for x in (e.get("org"), e.get("note")) if x) + (("; " if e.get("org") or e.get("note") else "") + figs if figs else "")
                    sub = f' <span class="grey">{sub}</span>' if sub else ""
                    items.append(d_row(site_dates(e.get("dates")), f"<b>{to_html(linked(e), strip_bold=True)}</b>{sub}", extra=extra))
        elif t == "publications":
            items = [pub_row(g, p) for g, p in published(cv)]
        elif t == "presentations":
            for p in sec.get("items", []):
                if not shown(p, "site"):
                    continue
                vs = "; ".join("%s (%s, %s)" % (to_html(v["name"]), html.escape(v.get("format", "")).lower(), html.escape(v.get("year", ""))) for v in p.get("venues", []))
                years = sorted({re.search(r"\d{4}", v.get("year", "")).group() for v in p.get("venues", []) if re.search(r"\d{4}", v.get("year", ""))})
                items.append(d_row(", ".join(years), f'<b>{to_html(p["title"])}</b> <span class="grey">{to_html(p["authors"])}. {vs}.</span>'))
        elif t in ("list", "flatlist"):
            for it in sec.get("items", []):
                if shown(it, "site"):
                    y = it.get("year") or ""
                    items.append(d_row(html.escape(str(y)), to_html(it["text"])))
        elif t == "table":
            items = [d_row(to_html(r["label"]), to_html(r["text"])) for r in sec.get("rows", [])]
        elif t == "text" and sec.get("text"):
            items = [d_row("", to_html(sec["text"]))]
        if items:
            out.append(d_sec(title, rows(items), sec_id=sec["id"]))
    return "".join(out)


def build_cv(cv):
    """cv.html: for committees. Who, the threads since 2023, then every section of the CV, and the PDF."""
    m = cv["meta"]
    esc = html.escape
    email = esc(m.get("email", ""))
    pdata = protein_data(cv)
    protein_html = protein_section(pdata) if pdata else ""
    protein_js = '\n<script src="protein.js?v=1" defer></script>' if pdata else ""
    # cv.js folds each entry to its headline and, on a laptop or desktop, shows one section at a time
    cv_js = '\n<script src="cv.js?v=1" defer></script>'
    head = f'''<section class="wrap d-head" aria-labelledby="cv-h">
  <img class="photo" src="photo-arch.webp" alt="Portrait of Kabir Singh in a khaki turban and dark suit" width="716" height="895">
  <div>
    <h1 id="cv-h">Kabir Singh</h1>
    <p class="sub">Curriculum vitae &middot; as of {esc(m.get("asOf", ""))}</p>
    <div class="lede" style="margin-top:1.4rem"><p>{INTRO}</p></div>
    <div class="d-buttons"><a class="d-btn d-btn--solid" href="cv/cv.pdf">Download the CV, PDF</a><a class="d-btn" href="cv/cv.docx">Word</a><a class="d-btn" href="cv/cv.txt">Text</a><a class="d-btn" href="mailto:{email}">Email</a><a class="d-btn" href="{esc(m.get("linkedin", ""))}">LinkedIn</a></div>
  </div>
</section>
'''
    protein = (f'<section class="wrap sec" aria-label="The whole record, drawn as a protein">{protein_html}</section>\n' if protein_html else "")
    return f'''<!DOCTYPE html>
<!-- GENERATED from data/cv.json by tools/build.py. Edit through admin.html; changes made here are overwritten on the next build. -->
<html lang="en">
<head>
{page_head("CV — Kabir Singh", "cv.html", "Kabir Singh's CV: the threads since 2023, every entry, and the PDF.", extra=protein_js + cv_js)}
</head>
<body class="cv-page">
{site_header("cv.html")}
<main>
{head}{d_sec("Since 2023", gantt(cv), "timeline")}{cv_sections(amp_cv(cv))}{protein}</main>

{site_footer(m)}
</body>
</html>
'''


INTROS = [("procession", "Procession", "Figures cut from Mughal, Persian and Sikh paintings parade before the walls of Surat."),
          ("unfold", "Protein", "The page threaded along the anti-GlialCAM antibody; a simulation unfolds it into the homepage."),
          ("darbar", "Darbar", "A painted court welcome, drawn from scratch, with a greeting in three scripts.")]
SHELF = [("home-diptych.html", "Diptych", "#1D5A93", "#F3F7FB", "The homepage until October 2026: the portrait, the name in two scripts, molecules and manuscripts side by side."),
         ("home-timescale.html", "Timescale", "#0F1115", "#ECEDEF", "From a two-femtosecond simulation step to a 327-year-old question, on one axis of time."),
         ("home-folio.html", "Folio", "#D6C08A", "#241E10", "The homepage as a manuscript folio: a Gurmukhi title, ruled margins, glosses down the sides."),
         ("home-pdb.html", "PDB file", "#1C2420", "#C9E7D2", "The homepage written as a Protein Data Bank file, with the structure turning beside it."),
         ("home-landscape.html", "Landscape", "#A83A22", "#FBEDE8", "Two slopes, one basin: each project a hollow on one energy landscape.")]
SHELF_JS = """<script>
/* The shelf: run the cursor along it and each design opens; arrows and keys step through. */
(function () {
  var books = [].slice.call(document.querySelectorAll('.book')), count = document.querySelector('.shelf-count'), at = 0;
  function open(i) {
    at = (i + books.length) % books.length;
    books.forEach(function (b, j) { b.classList.toggle('is-open', j === at); b.querySelector('.book-spine').setAttribute('aria-expanded', j === at ? 'true' : 'false'); });
    if (count) count.textContent = String(at + 1).padStart(2, '0') + ' / ' + String(books.length).padStart(2, '0');
  }
  books.forEach(function (b, i) {
    var s = b.querySelector('.book-spine');
    s.addEventListener('click', function () { open(i); });
    s.addEventListener('focus', function () { open(i); });
    b.addEventListener('mouseenter', function () { if (matchMedia('(hover: hover)').matches) open(i); });
  });
  document.querySelector('.shelf-prev').addEventListener('click', function () { open(at - 1); });
  document.querySelector('.shelf-next').addEventListener('click', function () { open(at + 1); });
  open(0);
})();
</script>"""


def build_curious(cv):
    """curious.html: the long way round. The intros, the archived homepages, and the things that move."""
    m = cv["meta"]
    intros = '<div class="cards3">' + "".join(f'''<a class="cardx" href="./?arrival={k}"><img src="curious/intro-{k}.webp" alt="A frame from the {n.lower()} intro" width="640" height="400" loading="lazy"><span class="b"><span class="n"><span>{i + 1:02d} / 03</span><span>[play &rarr;]</span></span><span class="t">{n}</span><span class="p">{d}</span></span></a>''' for i, (k, n, d) in enumerate(INTROS)) + "</div>"
    intros = '<p class="lede" style="margin:0 0 1.4rem"><span>These three play only from here. Arriving from outside the site, you meet <a href="./?arrival=quiet">a front door</a> instead: a seal reading <i>quaerendo</i>, &ldquo;by seeking&rdquo;, around a knot that turns for as long as you look at it. Any key, click or scroll skips an intro; the door waits for Enter.</span></p>' + intros
    books = "".join(f'''<div class="book" style="--bk:{bg};--bf:{fg}"><button class="book-spine" type="button" aria-expanded="false" aria-label="{n}"><span class="n">{i + 1:02d}</span><span class="t">{n}</span></button>
      <div class="book-cover"><div><p class="n">DESIGN {i + 1:02d} / 05</p><h3>{n}</h3><p>{d}</p><p><a href="{href}">[open it &rarr;]</a></p></div><img src="curious/{href.replace(".html", ".webp")}" alt="The {n} homepage design" width="560" height="350" loading="lazy"></div></div>''' for i, (href, n, bg, fg, d) in enumerate(SHELF))
    shelf = f'''<p class="lede" style="margin:0 0 1.4rem"><span>The site has had five homepages. Run your cursor along the shelf.</span></p>
<div class="shelf">{books}</div>
<div class="shelf-bar"><span><button class="shelf-prev" type="button" aria-label="Previous design">&larr;</button><button class="shelf-next" type="button" aria-label="Next design">&rarr;</button><span class="shelf-count">01 / 05</span></span><span>each still works, one click in</span></div>'''
    play = rows([
        d_row("Characters", "<b>Waris, the Cat, the Maharaja and friends</b> <span class=\"grey\">peek in from the edges of every page for a second and a half. Catch them.</span>"),
        d_row("The beat", "<b>Your cursor draws a heartbeat.</b> <span class=\"grey\">An ECG trace follows its path and fades, and a small monitor travels with it, keeping a rate that climbs the faster you move. Rest the cursor and click the monitor to send it all away; the switch below brings it back.</span>",
              extra='<p style="margin:.6rem 0 0"><button class="d-btn beat-toggle" type="button" aria-pressed="true"><span class="dot"></span>Heartbeat cursor</button></p>'),
        d_row("The protein", "<b>The whole CV, folded</b> <span class=\"grey\">by what each entry has in common with the others.</span> <a href=\"cv.html#protein\">On the CV &rarr;</a>")])
    body = (d_sec("Arrivals", intros, sub='<span class="pa" lang="pa">ਆਮਦ</span><small>āmad</small>')
            + d_sec("Homepages", shelf, sub='<span class="pa" lang="pa">ਰੂਪ</span><small>rūp</small>')
            + d_sec("Play", play, sub='<span class="pa" lang="pa">ਖੇਡ</span><small>kheḍ</small>'))
    return f'''<!DOCTYPE html>
<!-- GENERATED from data/cv.json by tools/build.py. Edit through admin.html; changes made here are overwritten on the next build. -->
<html lang="en">
<head>
{page_head("The long way round — Kabir Singh", "curious.html", "The intros, the five homepages this site has had, and the things that move on it.")}
</head>
<body>
{site_header()}
<main>
<section class="wrap d-head"><div></div><div><h1>The long way round</h1><p class="sub">for the curious</p></div></section>
{body}</main>

{site_footer(m)}
{SHELF_JS}
</body>
</html>
'''


# ──────────────────────────────────────────────────── homepage designs ──
# The homepage comes in five designs: index.html (build_index, above) and the four built here.
# home.js picks one per visit, or the one the visitor kept. All five read the same cv.json, so a
# save in admin.html updates every design. home.css styles these four; style.css everything else.
HOME_JS_V = 3
HOME_CSS_V = 2
# arrival.js plays a short welcome on a visitor's first arrival (arrival/: the procession and the fold)
ARRIVAL_JS_V = 9
ORCID = "https://orcid.org/0009-0002-5159-5879"
SCHOLAR = "https://scholar.google.com/citations?user=-RpJmPsAAAAJ"
PA_DIGITS = str.maketrans("0123456789", "੦੧੨੩੪੫੬੭੮੯")
KICKER = "Mathematical Biology &middot; NJIT Honors College &middot; Class of 2027"


def design_page(design, body_class, body):
    return f'''<!DOCTYPE html>
<!-- GENERATED from data/cv.json by tools/build.py. Edit through admin.html; changes made here are overwritten on the next build. -->
<html lang="en" data-home="{design}">
<head>
<meta charset="utf-8">
<script src="home.js?v={HOME_JS_V}"></script>
<script src="arrival.js?v={ARRIVAL_JS_V}"></script>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Kabir Singh</title>
<link rel="canonical" href="https://kabirsinghji.github.io/">
<meta name="description" content="Kabir Singh — Mathematical Biology, NJIT. Computational protein and peptide design, MAPK/ERK pathway modelling, the history of medicine, and early modern Sikh history.">
<link rel="icon" href="favicon-32.png" type="image/png" sizes="32x32">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="stylesheet" href="home.css?v={HOME_CSS_V}">
<script src="peek.js?v=10" defer></script>
</head>
<body class="{body_class}">
{body}
</body>
</html>
'''


def design_parts(cv):
    """What every design shares: projects by field, the menu, the contact links, the footer line."""
    m = cv["meta"]
    esc = html.escape
    projects = cv.get("site", {}).get("projects", [])
    sci = [p for p in projects if p.get("field") == "science"]
    his = [p for p in projects if p.get("field") == "history"]
    nav = "".join(f'<a href="{h}">{n}</a>' for h, n in NAV)
    contact = (f'<li><a class="pill" href="cv/cv.pdf">Full CV (PDF)</a></li>'
               f'<li><a href="mailto:{esc(m.get("email", ""))}">{esc(m.get("email", ""))}</a></li>'
               f'<li><a href="{esc(m.get("linkedin", ""))}">LinkedIn</a></li>'
               f'<li><a href="{ORCID}">ORCID</a></li><li><a href="{SCHOLAR}">Google Scholar</a></li>')
    meta = f'Last updated {esc(m.get("asOf", ""))} &middot; <a href="admin.html">Admin</a>'
    return sci, his, nav, contact, meta


def project_li(p):
    return '<li><a href="{}"><span class="t">{}</span><span class="st">{} &middot; {}</span></a></li>'.format(
        html.escape(p.get("href", "#")), to_html(p["title"]), to_html(p.get("years", "")), to_html(p.get("status", "")))


def first_published(cv):
    for sec in cv["sections"]:
        if sec["type"] == "publications":
            for g in sec.get("groups", []):
                if g.get("status") == "published":
                    pub = next((p for p in g.get("items", []) if shown(p, "site")), None)
                    if pub:
                        return pub
    return None


# Timescale: everything on one log axis of seconds, 10^-15 at the left edge to 10^11 at the right.
YEAR_S = 3.156e7
# (seconds, side of the axis, leader length px, label width px, colour, kicker, line, link)
TIME_MARKS = [
    (2e-15, "below", 150, 240, "green", "2 femtoseconds", "One step of the molecular dynamics I run", "science.html"),
    (1e-8, "below", 150, 250, "green", "Nanoseconds", "CAP8 holds the antibody’s binding pocket", "science.html"),
    (1e-3, "below", 240, 250, "sky", "A millisecond", "A neuron fires; I reduce the models that describe it", "science.html"),
    (600, "above", 150, 270, "orange", "The next ten minutes", "On the ambulance: EMT, NJIT First Aid Squad", "about.html"),
    (10 * YEAR_S, "above", 70, 270, "sky", "The next ten years", "In the lab: peptides from model to patient", "science.html"),
    (100 * YEAR_S, "above", 230, 290, "gold", "A century", "How American medicine learned to talk about dying", "history-of-medicine.html"),
    ("khalsa", "above", 310, 300, "gold", "", "How the early Khalsa came to speak for the panth", "sikh-studies.html"),
    (700 * YEAR_S, "above", 390, 300, "gold", "Centuries", "Mapping religion in the medieval Italian city", "medieval-italy.html"),
]
TIME_UNITS = [(1e-12, "ps"), (1e-9, "ns"), (1e-6, "µs"), (1, "second"), (3600, "hour"), (86400, "day"), (YEAR_S, "year")]


def time_x(seconds):
    return (math.log10(seconds) + 15) / 26 * 100


def build_timescale(cv):
    sci, his, nav, contact, meta = design_parts(cv)
    khalsa = datetime.date.today().year - 1699
    ticks = "".join(f'<span class="tick" style="left:{i / 26 * 100:.3f}%"></span>' for i in range(27))
    pows = "".join('<span class="pow{}" style="left:{:.3f}%">10<sup>{}</sup>{}</span>'.format(
        " pow--first" if e == -15 else "", (e + 15) / 26 * 100, str(e).replace("-", "−"), " s" if e == -15 else "")
        for e in range(-15, 10, 3))
    units = "".join(f'<span class="unit" style="left:{time_x(s):.2f}%">{u}</span>' for s, u in TIME_UNITS)
    marks, dots = [], []
    for s, side, h, w, c, kicker, line, href in TIME_MARKS:
        if s == "khalsa":
            s, kicker = khalsa * YEAR_S, f"1699 → now &middot; {khalsa} years"
        x = time_x(s)
        pos = f"left:{x:.2f}%;top:421px" if side == "below" else f"right:{100 - x:.2f}%;top:{420 - h}px"
        marks.append(f'<a class="mk mk--{side} c-{c}" href="{href}" style="{pos};height:{h}px;width:{w}px">'
                     f'<span class="k">{kicker}</span><span class="t">{line}</span></a>')
        big = " dot--big" if kicker.startswith("The next") else ""
        dots.append(f'<span class="dot{big} c-{c}" style="left:{x:.2f}%"></span>')
    return design_page("timescale", "v-time", f'''<header class="wrap top">
  <a class="brand" href="./"><b>Kabir Singh</b><span class="pa" lang="pa">ਕਬੀਰ ਸਿੰਘ</span></a>
  <nav class="nav" aria-label="Site">{nav}</nav>
</header>
<main class="wrap">

<section class="ts-hero" aria-labelledby="ts-h">
  <p class="kicker">{KICKER}</p>
  <h1 id="ts-h">Kabir Singh</h1>
  <p class="ts-line">From a <span class="c-green">two-femtosecond</span> simulation step to a <span class="c-gold">{khalsa}-year-old</span> question: my work spans 25 orders of magnitude of time.</p>
</section>

<section class="axis-scroll" aria-label="My work on one time axis, in seconds, log scale">
  <div class="axis">
    <div class="axis-line" aria-hidden="true"></div>
    <div aria-hidden="true">{ticks}{pows}{units}</div>
    {"".join(marks)}
    <div aria-hidden="true">{"".join(dots)}</div>
    <p class="axis-cap" aria-hidden="true">time in seconds, log scale &rarr;</p>
  </div>
</section>

<section class="hz" aria-label="Three horizons">
  <article class="c-orange">
    <h2>The next ten minutes</h2>
    <p>New Jersey EMT and NJIT First Aid Squad: medicine as one patient, right now.</p>
  </article>
  <article class="c-sky">
    <h2>The next ten years</h2>
    <ul>{"".join(project_li(p) for p in sci)}</ul>
    <a class="go" href="science.html">Scientific research &rarr;</a>
  </article>
  <article class="c-gold">
    <h2>The last few centuries</h2>
    <ul>{"".join(project_li(p) for p in his)}</ul>
    <a class="go" href="history.html">History research &rarr;</a>
  </article>
</section>

<footer class="ts-foot">
  <ul class="contact">{contact}</ul>
  <p class="meta">{meta}</p>
</footer>
</main>''')


def build_folio(cv):
    sci, his, _, contact, _ = design_parts(cv)
    esc = html.escape

    def marg(ps, right=False):
        out = []
        for i, p in enumerate(ps, 1):
            num = f'<span class="n pa" lang="pa">{str(i).translate(PA_DIGITS)}</span>'
            title = f'<em>{to_html(p["title"])}</em>'
            out.append('<li><a href="{}">{}<span class="y">{}</span></a></li>'.format(
                esc(p.get("href", "#")), f"{title} {num}" if right else f"{num} {title}", to_html(p.get("years", ""))))
        return "".join(out)

    leaves = [("./", "Home")] + NAV
    pa = lambda n: f'<span class="pa" lang="pa">{str(n).translate(PA_DIGITS)}</span>'
    leaf_nav = "".join('<a href="{}"{}>{} {}</a>'.format(h, ' aria-current="page"' if i == 0 else "", pa(i + 1), n)
                       for i, (h, n) in enumerate(leaves))
    (prev_h, prev_n), (next_h, next_n) = leaves[-1], leaves[1]
    return design_page("folio", "v-folio", f'''<div class="fo">
<header class="fo-head">
  <p class="mono">kabirsinghji.github.io &middot; leaf {pa(1)} of {pa(len(leaves))}</p>
  <nav aria-label="Leaves">{leaf_nav}</nav>
</header>

<main class="leaf">
  <div class="leaf-b1"><div class="leaf-b2">
    <div class="leaf-run">
      <span class="mono">Molecules &amp; manuscripts</span>
      <p class="pa inv" lang="pa">ਅਕਾਲ ਸਹਾਇ</p>
      <span class="pa folio-n" lang="pa" aria-label="Leaf one">੧</span>
    </div>
    <div class="leaf-cols">
      <aside class="marg" aria-label="Science">
        <h2><span class="pa" lang="pa">ਵਿਗਿਆਨ</span><span class="sc">science</span></h2>
        <ol>{marg(sci)}</ol>
        <a class="more" href="science.html">all science &rarr;</a>
      </aside>
      <div class="fo-center">
        <h1><span class="pa" lang="pa">ਕਬੀਰਸਿੰਘ</span><span class="sc">kabir singh</span></h1>
        <p class="fo-thesis">I study molecules and manuscripts: two sides of one coin.</p>
        <div class="ruled"><p><span class="cap">{INTRO[0]}</span>{INTRO[1:]}</p></div>
        <figure class="illum">
          <img src="sangat-woodcut.webp" alt="Early printed illustration of a Sikh sangat seated before a granthi, with the Mool Mantar in Gurmukhi" width="624" height="264" loading="lazy">
          <figcaption>The sangat hearing katha, early print</figcaption>
        </figure>
      </div>
      <aside class="marg marg--r" aria-label="History">
        <h2><span class="pa" lang="pa">ਇਤਿਹਾਸ</span><span class="sc">history</span></h2>
        <ol>{marg(his, right=True)}</ol>
        <a class="more" href="history.html">all history &rarr;</a>
        <img class="fo-photo" src="photo-arch.webp" alt="Portrait of Kabir Singh in a khaki turban and dark suit" width="716" height="895">
      </aside>
    </div>
    <footer class="leaf-foot">
      <p class="colophon">Colophon: revised {esc(cv["meta"].get("asOf", ""))} &middot; plain HTML, CV typeset in LaTeX &middot; <a href="admin.html">Admin</a></p>
      <ul class="contact">{contact}</ul>
    </footer>
  </div></div>
  <span class="corner" aria-hidden="true"></span>
</main>

<nav class="turn" aria-label="Turn the leaf">
  <a href="{prev_h}">&larr; {pa(len(leaves))} {prev_n}</a>
  <a class="next" href="{next_h}">Turn the leaf {pa(2)} {next_n} &rarr;</a>
</nav>
</div>''')


def build_pdb(cv):
    sci, his, _, _, meta = design_parts(cv)
    m = cv["meta"]
    esc = html.escape
    rows = []                                        # (line html, link or None)

    def rec(kw, rest="", cls="kh", href=None):      # rest is already HTML
        rows.append((f'<span class="{cls}">{kw}</span>{rest}', href))

    def remark(text, href=None):
        rows.append((f'<span class="kr">{esc(text)}</span>', href))

    def wrap(tokens, sep, width=51):
        lines, cur = [], ""
        for t in tokens:
            nxt = cur + sep + t if cur else t
            if cur and len(nxt) > width:
                lines.append(cur + sep.strip())
                cur = t
            else:
                cur = nxt
        return lines + [cur]

    today = datetime.date.today().strftime("%d-%b-%y").upper()
    rec("HEADER", esc(f"    {'PHYSICIAN-SCIENTIST (IN TRAINING)':<40}{today}   KSNG"))
    rec("TITLE", '     <span class="t">KABIR SINGH: MOLECULES AND MANUSCRIPTS</span>')
    rec("COMPND", "    MOL_ID: 1;")
    rec("COMPND", "   2 MOLECULE: MATHEMATICAL BIOLOGY UNDERGRADUATE;")
    rec("COMPND", "   3 AFFILIATION: NJIT, ALBERT DORMAN HONORS COLLEGE;")
    rec("COMPND", "   4 CLASS: 2027;")
    rec("SOURCE", '    GURMUKHI_NAME: <span class="pa" lang="pa">ਕਬੀਰ ਸਿੰਘ</span>;')
    rec("KEYWDS", "    CYCLIC PEPTIDE, PROTEIN DESIGN, MATHEMATICAL NEUROSCIENCE,")
    rec("KEYWDS", "   2 HISTORY OF MEDICINE, EARLY MODERN SIKH HISTORY")
    rec("EXPDTA", "    THEORETICAL MODEL; ARCHIVAL RESEARCH")
    rec("AUTHOR", '    <span class="t">K.SINGH</span>')
    pub = first_published(cv)
    if pub:
        doi = "https://doi.org/" + pub["doi"] if pub.get("doi") else "science.html"
        authors = [a.strip().replace(". ", ".").replace(" ", "").upper() for a in plain(pub["authors"]).split(",")]
        for i, line in enumerate(wrap(authors, ",")):
            rec("JRNL", esc(f"        AUTH {'' if i == 0 else i + 1:<2}{line}").replace("K.SINGH", '<span class="t">K.SINGH</span>'), "kj", doi)
        for i, line in enumerate(wrap(plain(pub["title"]).upper().split(), " ")):
            rec("JRNL", esc(f"        TITL {'' if i == 0 else i + 1:<2}") + f'<span class="t">{esc(line)}</span>', "kj", doi)
        rec("JRNL", esc(f"        REF    {plain(pub.get('venue', '')).upper()}"), "kj", doi)
        if pub.get("doi"):
            rec("JRNL", esc(f"        DOI    {pub['doi'].upper()}"), "kj", doi)
    remark("REMARK   2 RESOLUTION. 10 MINUTES (AMBULANCE) TO 10 YEARS (LAB).")
    remark("REMARK   3 TRANSLATIONAL MEDICINE SITS BETWEEN THE TWO.")
    remark("REMARK 200 LABS: KUMARLAB, NJIT; IMPERIAL COLLEGE LONDON.")
    remark("REMARK 200 FELLOW: HARVARD SIKH CENTER, EMERGING SCHOLARS.")
    remark("REMARK 350 22ND EDITOR-IN-CHIEF, JOURNAL OF YOUNG INVESTIGATORS.")
    remark("REMARK 350 EMT, NJIT FIRST AID SQUAD.")
    remark("REMARK 465 MISSING RESIDUES: SLEEP.")
    rows.append(('<span class="kr">REMARK 800 SITE_IDENTIFIER: </span><span class="t">TRANSLATIONAL MEDICINE</span>', None))
    rec("SEQRES", '   1 P    8  <span class="p">LYS PRO TYR PRO PHE TRP ASP ASP</span>             <span class="kr">CAP8</span>', "kj")
    rec("HETNAM", "     MOL MOLECULES   (SCIENCE)", "ka")
    rec("HETNAM", "     MSS MANUSCRIPTS (HISTORY)", "ka")
    atoms = [("S", "MOL", "A", "t", p) for p in sci] + [("H", "MSS", "B", "t th", p) for p in his]
    count = {"S": 0, "H": 0}
    for serial, (f, resn, chain, cls, p) in enumerate(atoms, 1):
        count[f] += 1
        year = re.search(r"\d{4}", plain(p.get("years", "")))
        cols = esc(f"{serial:>5}  {f + format(count[f], '02d'):<4}{resn} {chain}{year.group(0) if year else '':>4}    ")
        rec("HETATM", cols + f'<span class="{cls}">{esc(plain(p["title"]).upper())}</span>', "ka", p.get("href", "#"))
    rec("CONECT", "".join(f"{i:>5}" for i in range(1, len(atoms) + 1)))
    rows.append(('<span class="kr">REMARK 999 CONTACT: </span><span class="t">{}</span><span class="kr">  ORCID {}</span>'.format(
        esc(m.get("email", "")).upper(), ORCID.rsplit("/", 1)[-1]), "mailto:" + m.get("email", "")))
    rec("END", '<span class="caret" aria-hidden="true"></span>')

    lines = []
    for i, (body, href) in enumerate(rows, 1):
        cls = "ln ln--on" if i == 1 else "ln"
        inner = f'<span class="g">{i}</span><span class="c">{body}</span>'
        lines.append(f'<a class="{cls}" href="{esc(href)}">{inner}</a>' if href else f'<div class="{cls}">{inner}</div>')
    fake = {"cv.html": "cv.tex", "science.html": "science.pdb", "history.html": "history.txt", "about.html": "about.md"}
    tabs = '<a href="./" aria-current="page">kabir_singh.pdb</a>' + "".join(f'<a href="{h}">{fake.get(h, h)}</a>' for h, n in NAV)
    return design_page("pdb", "v-pdb", f'''<main class="ide">
<h1 class="sr-only">Kabir Singh</h1>
<div class="win">
  <nav class="tabs" aria-label="Site">{tabs}</nav>
  <div class="panes">
    <div class="code" aria-label="kabir_singh.pdb">
{chr(10).join(lines)}
    </div>
    <aside class="viewer" aria-label="Structure viewer">
      <div class="viewer-bar">
        <span>viewer &middot; anti-GlialCAM Fab + CAP8</span>
        <span class="legend"><span><i style="background:#8EA3D6"></i>light</span><span><i style="background:#CC8784"></i>heavy</span><span><i style="background:#7FCB9E"></i>CAP8</span></span>
      </div>
      <div class="viewer-stage"><img src="structures/cap8-glialcam-alpha.webp" alt="CAP8 (green) bound in the antigen-binding site of an anti-GlialCAM autoantibody" width="733" height="894"></div>
      <div class="author">
        <img src="photo-arch.webp" alt="Kabir Singh" width="716" height="895">
        <div><b>AUTHOR K.SINGH</b>Mathematical Biology, NJIT &middot; &rsquo;27</div>
        <a class="dl" href="cv/cv.pdf">cv.pdf &darr;</a>
      </div>
      <div class="prompt" aria-hidden="true"><p>&gt; select kabir, resn MOL+MSS</p><p>&gt; show everything<span class="caret"></span></p></div>
    </aside>
  </div>
  <div class="status">
    <span>PDB &middot; {len(rows)} records &middot; UTF-8</span>
    <span><a href="{esc(m.get("linkedin", ""))}">LinkedIn</a><a href="{ORCID}">ORCID</a><a href="{SCHOLAR}">Scholar</a><span class="meta">{meta}</span></span>
  </div>
</div>
</main>''')


# Landscape: the map is drawn in a 1200 × 720 box. Each project sits in the next free basin of its
# field: (x, y, rotation, contour shape, x scale, y scale, rings, label side). The last slot of each
# field is spare; projects beyond the slots are listed under the map.
LAND_SLOTS = {
    "science": [(300, 420, -12, "a", 1.2, 1.2, 6, "r"), (520, 300, 30, "b", .9, .7, 4, "r"), (210, 230, -35, "b", .85, .85, 4, "r"),
                (470, 570, 15, "a", .8, .6, 3, "r"), (140, 530, 50, "b", .7, .7, 3, "r"), (560, 140, 10, "a", .7, .55, 3, "r")],
    "history": [(930, 300, -20, "a", 1.05, .85, 5, "r"), (850, 560, 25, "b", .8, .8, 3, "r"), (1090, 640, -40, "a", .75, .55, 3, "l"),
                (1040, 190, 20, "b", .7, .6, 3, "l")],
}
BLOB = {"a": "M -100 -8 C -96 -62 -38 -98 18 -94 C 74 -90 108 -52 104 0 C 100 54 58 96 4 98 C -52 100 -104 48 -100 -8 Z",
        "b": "M -96 -20 C -84 -72 -20 -102 36 -88 C 92 -74 110 -18 100 30 C 90 80 34 104 -20 94 C -74 84 -108 30 -96 -20 Z"}
LAND_COLOUR = {"science": "#8BBEEA", "history": "#D9B96F"}


def contours(x, y, rot, shape, sx, sy, rings, colour, opacity=".7"):
    paths = []
    for i in range(rings):
        k = 1 - i * .78 / max(rings - 1, 1)          # outermost ring at full size, innermost at 0.22
        fill = f' fill="{colour}" fill-opacity=".18"' if i == rings - 1 else ""
        paths.append(f'<path transform="scale({sx * k:.3f} {sy * k:.3f})" vector-effect="non-scaling-stroke" d="{BLOB[shape]}"{fill}></path>')
    return f'<g transform="translate({x} {y}) rotate({rot})" stroke="{colour}" stroke-opacity="{opacity}">{"".join(paths)}</g>'


def build_landscape(cv):
    sci, his, nav, contact, meta = design_parts(cv)
    esc = html.escape
    rings, dots, labels, extra = [], [], [], []
    for field, ps in (("science", sci), ("history", his)):
        slots, colour = LAND_SLOTS[field], LAND_COLOUR[field]
        for p, (x, y, rot, shape, sx, sy, n, side) in zip(ps, slots):
            rings.append(contours(x, y, rot, shape, sx, sy, n, colour))
            dots.append(f'<circle cx="{x}" cy="{y}" r="5" fill="{colour}"></circle>')
            px, py = x / 12, y / 7.2
            pos = f"left:calc({px:.2f}% + 14px)" if side == "r" else f"right:calc({100 - px:.2f}% + 14px)"
            labels.append('<a class="lbl lbl--{} c-{}" href="{}" style="{};top:calc({:.2f}% - 20px)"><b>{}</b><span>{}</span></a>'.format(
                side, field, esc(p.get("href", "#")), pos, py, to_html(p["title"]), esc(plain(p.get("years", "")).upper())))
        extra += ps[len(slots):]
    also = ""
    if extra:
        also = '<p class="also">Also: ' + ", ".join(f'<a href="{esc(p.get("href", "#"))}">{to_html(p["title"])}</a>' for p in extra) + ".</p>"
    return design_page("landscape", "v-land", f'''<header class="wrap top">
  <a class="brand" href="./"><b>Kabir Singh</b><span class="pa" lang="pa">ਕਬੀਰ ਸਿੰਘ</span></a>
  <nav class="nav" aria-label="Site">{nav}</nav>
</header>
<main class="wrap">

<section class="ls-hero" aria-labelledby="ls-h">
  <div>
    <p class="kicker">A map of my work &middot; lower is further along</p>
    <h1 id="ls-h">Two slopes, <em>one</em> basin.</h1>
  </div>
  <p>I stumbled into research and into history. Every project here is a minimum I found along the way. Both sides drain toward the same place.</p>
</section>

<p class="map-hint" aria-hidden="true">Swipe the map &rarr;</p>
<section class="map-scroll" aria-label="My projects as minima on an energy landscape">
  <div class="map">
    <svg viewBox="0 0 1200 720" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
      <g fill="none" stroke-width="1">
        <g transform="translate(620 400)" stroke="#5E7088" stroke-opacity=".45">
          <path transform="scale(6.4 4.1)" vector-effect="non-scaling-stroke" d="{BLOB["a"]}"></path>
          <path transform="scale(5.7 3.6)" vector-effect="non-scaling-stroke" d="{BLOB["b"]}"></path>
        </g>
        <g transform="translate(330 400)" stroke="#8BBEEA" stroke-opacity=".32">
          <path transform="scale(3.3 2.75)" vector-effect="non-scaling-stroke" d="{BLOB["b"]}"></path>
          <path transform="scale(2.85 2.35)" vector-effect="non-scaling-stroke" d="{BLOB["a"]}"></path>
        </g>
        <g transform="translate(950 440)" stroke="#D9B96F" stroke-opacity=".32">
          <path transform="scale(2.6 2.5)" vector-effect="non-scaling-stroke" d="{BLOB["a"]}"></path>
          <path transform="scale(2.2 2.1)" vector-effect="non-scaling-stroke" d="{BLOB["b"]}"></path>
        </g>
        {"".join(rings)}
        {contours(680, 430, 8, "b", 1.35, 1.1, 8, "#ECEDEF", ".8")}
      </g>
      <path d="M 70 70 C 200 90 420 160 520 300 C 600 410 430 470 300 420 C 230 392 400 520 560 470 C 612 452 650 440 680 430" fill="none" stroke="#8BBEEA" stroke-width="2" stroke-dasharray="2 7" stroke-linecap="round"></path>
      <path d="M 1150 70 C 1080 150 980 200 930 300 C 880 400 920 500 850 560 C 780 610 720 480 680 430" fill="none" stroke="#D9B96F" stroke-width="2" stroke-dasharray="2 7" stroke-linecap="round"></path>
      <circle cx="70" cy="70" r="5" fill="none" stroke="#8BBEEA" stroke-width="2"></circle>
      <circle cx="1150" cy="70" r="5" fill="none" stroke="#D9B96F" stroke-width="2"></circle>
      {"".join(dots)}
      <circle cx="680" cy="430" r="9" fill="#ECEDEF"></circle>
      <circle cx="680" cy="430" r="16" fill="none" stroke="#ECEDEF" stroke-opacity=".5"></circle>
    </svg>
    <p class="start c-science" style="left:calc(5.83% + 14px);top:calc(9.72% - 12px)">START &middot; 2023<br><span>a math major in a peptide lab</span></p>
    <p class="start c-history" style="right:calc(4.17% + 14px);top:calc(9.72% - 12px);text-align:right">START &middot; SWEDEN<br><span>studying abroad, met a historian</span></p>
    {"".join(labels)}
    <a class="global" href="about.html" style="left:56.67%;top:calc(59.72% + 26px)"><b>Translational medicine</b><span>GLOBAL MINIMUM &middot; WHERE I&rsquo;M HEADED</span></a>
    <p class="side c-science" style="left:24px" aria-hidden="true">MOLECULES</p>
    <p class="side c-history" style="right:24px" aria-hidden="true">MANUSCRIPTS</p>
  </div>
</section>
{also}
<footer class="ls-foot">
  <p class="note">Contours are illustrative, not to scale &middot; dotted lines: the path I took</p>
  <ul class="contact">{contact}</ul>
  <p class="meta">{meta}</p>
</footer>
</main>''')


# ──────────────────────────────────────────────────────────────── main ──
# The address is never written out whole on a page: it reads "name [at] gmail [dot] com", and each
# mailto link carries its parts in data-u/-d/-t, which theme.js joins when the link is clicked.
MAIL_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9._+-]*)@([A-Za-z0-9-]+)\.([A-Za-z.]+)")


# GoatCounter counts visits to every public page, without cookies; the numbers (pages, referrers, countries) are on
# kabirsinghji.goatcounter.com. The admin is left out so editing the site doesn't count as visits.
COUNTER = '<script data-goatcounter="https://kabirsinghji.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>'


def hide_mail(text):
    text = re.sub(r'href="mailto:([^@"]+)@([^".]+)\.([^"]+)"', r'href="#" data-u="\1" data-d="\2" data-t="\3"', text)
    return MAIL_RE.sub(lambda m: "%s [%s] %s [%s] %s" % ((m.group(1), "AT", m.group(2), "DOT", m.group(3)) if m.group(0).isupper()
                                                          else (m.group(1), "at", m.group(2), "dot", m.group(3))), text)


def main():
    with open(os.path.join(ROOT, "data", "cv.json"), encoding="utf-8") as f:
        cv = json.load(f)
    global NOW_MONTH
    asof = cv["meta"].get("asOf", "")
    ym = re.match(r"([A-Za-z]+)\s+(\d{4})", asof)
    NOW_MONTH = (int(ym.group(2)), MONTHS.get(ym.group(1)[:3].title(), 1)) if ym else (datetime.date.today().year, datetime.date.today().month)
    profiles = cv.get("profiles") or [{"id": "cv"}]
    if not any(p.get("id") == "cv" for p in profiles):
        profiles = [{"id": "cv"}] + profiles
    outputs = {}
    keep = set()
    for prof in profiles:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", str(prof.get("id", ""))):
            print("skipped a profile with an unusable id:", prof.get("id"))
            continue
        base = profile_base(prof)
        keep.add(base)
        styled = amp_cv(cv)
        prof = next((p for p in styled.get("profiles") or [] if p.get("id") == prof.get("id")), prof)
        outputs["cv/%s.tex" % base] = build_tex(styled, prof)
        outputs["cv/%s.txt" % base] = build_txt(styled, prof)
        build_docx(styled, prof, os.path.join(ROOT, "cv", base + ".docx"))
        print("wrote", "cv/%s.docx" % base)
    for f in os.listdir(os.path.join(ROOT, "cv")):
        mm = re.match(r"(cv-[a-z0-9-]+)\.(tex|txt|docx|pdf)$", f)
        if mm and mm.group(1) not in keep:
            os.remove(os.path.join(ROOT, "cv", f))
            print("removed", "cv/" + f)
    outputs.update({"index.html": build_index(cv), "cv.html": build_cv(cv),
               "curious.html": build_curious(cv), "home-diptych.html": build_diptych(cv),
               "home-timescale.html": build_timescale(cv), "home-folio.html": build_folio(cv),
               "home-pdb.html": build_pdb(cv), "home-landscape.html": build_landscape(cv)})
    for rel, text in outputs.items():
        if rel.endswith(".html"):
            text = hide_mail(text).replace("</body>", COUNTER + "\n</body>", 1)
        with open(os.path.join(ROOT, rel), "w", encoding="utf-8") as f:
            f.write(text)
        print("wrote", rel)


if __name__ == "__main__":
    sys.exit(main())
