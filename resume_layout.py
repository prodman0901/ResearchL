"""Reads resume.pdf into editable blocks and redraws them with new text, keeping the layout identical.

Nothing here decides *what* the text says (that is resume_tailor.py). This file only knows the geometry:
which lines of the PDF are editable, how many lines each block has, how wide it may be, and how to draw a block's
new text back at the same positions in the same fonts, sizes and colours.

Only the body text is editable. The name, contact line, section headings, employer/title/date lines, the blue
bullet labels and the education block are never touched. Every block keeps its original number of lines so
nothing below it moves.
"""
import os, re
import pymupdf as fitz

_FONT_DIRS = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts"),
              "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/liberation", "/usr/share/fonts/truetype/liberation2"]


def _font_file(name):
    for d in _FONT_DIRS:
        f = os.path.join(d, name)
        if os.path.exists(f):
            return f
    raise FileNotFoundError(f"{name} not found in {_FONT_DIRS}; apt-get install fonts-liberation")


REG_FILE, BOLD_FILE = _font_file("LiberationSans-Regular.ttf"), _font_file("LiberationSans-Bold.ttf")
REG, BOLD = fitz.Font(fontfile=REG_FILE), fitz.Font(fontfile=BOLD_FILE)

LABEL_COLOR = 0x1F3A6E
RIGHT_LIMIT = 561.9      # right edge of the text column: the widest original line ends at 561.0, dates at 561.5
SIZE = 8.89


def width(text, bold, size=SIZE):
    return (BOLD if bold else REG).text_length(text, size)


# ---------- markup: a block's text is a string with **bold** parts ----------
def to_runs(markup):
    """'a **b** c' -> [('a ', False), ('b', True), (' c', False)]"""
    runs = []
    for i, part in enumerate(re.split(r"\*\*", markup)):
        if part:
            runs.append((part, i % 2 == 1))
    return runs


def to_markup(runs):
    out = []
    for t, b in runs:
        out.append(f"**{t}**" if b else t)
    return re.sub(r"\*\*(\s*)\*\*", r"\1", "".join(out))


def plain(markup):
    return markup.replace("**", "")


def _tokens(runs):
    """Split runs into unbreakable words (with their style); a break may come at a space or after a hyphen."""
    toks, cur = [], []        # cur = list of (text, bold) pieces of the current word
    def flush():
        nonlocal cur
        if cur:
            toks.append(cur); cur = []
    for text, bold in runs:
        for m in re.finditer(r"\s+|[^\s-]*-(?=[^\s-])|[^\s]+", text):
            s = m.group(0)
            if s.isspace():
                flush(); toks.append(" ")
            else:
                cur.append((s, bold))
                if s.endswith("-"):
                    flush()
    flush()
    return toks


def wrap(runs, first_x, x, limit=RIGHT_LIMIT, size=SIZE):
    """Greedy wrap -> list of lines, each a list of (text, bold) pieces. The first line starts at first_x."""
    lines, line, cx = [], [], first_x
    pending_space = False
    for tok in _tokens(runs):
        if tok == " ":
            pending_space = True
            continue
        w = sum(width(t, b, size) for t, b in tok)
        sp = width(" ", False, size) if (pending_space and line) else 0
        if line and cx + sp + w > limit:
            lines.append(line); line, cx, sp = [], x, 0
        if sp:
            line.append((" ", False)); cx += sp
        line.extend(tok); cx += w
        pending_space = False
    if line:
        lines.append(line)
    return lines


def line_width(line, size=SIZE):
    return sum(width(t, b, size) for t, b in line)


# ---------- read the PDF ----------
def _lines(page):
    out = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            sp = [s for s in l["spans"] if s["text"] != ""]
            if sp:
                out.append({"spans": sp, "x": sp[0]["origin"][0], "y": sp[0]["origin"][1], "bbox": l["bbox"]})
    return sorted(out, key=lambda l: (round(l["y"], 1), l["x"]))


def _is_bold(s):
    return "Bold" in s["font"]


def _text_runs(spans):
    """Spans -> runs with adjacent same-style pieces merged."""
    runs = []
    for s in spans:
        b = _is_bold(s)
        if runs and runs[-1][1] == b:
            runs[-1] = (runs[-1][0] + s["text"], b)
        else:
            runs.append((s["text"], b))
    return runs


def _join_lines(line_runs):
    """Runs of several wrapped lines -> one run list (a space between lines, none after a hyphen)."""
    runs = []
    for i, lr in enumerate(line_runs):
        lr = [(t, b) for t, b in lr]
        if i:
            prev = runs[-1][0] if runs else ""
            if not prev.endswith("-"):
                lr[0] = (" " + lr[0][0].lstrip(), lr[0][1]) if lr else lr[0]
        runs.extend(lr)
    merged = []
    for t, b in runs:
        if merged and merged[-1][1] == b:
            merged[-1] = (merged[-1][0] + t, b)
        else:
            merged.append((t, b))
    return merged


# ---- template v2: one patent line under PROJECTS, same single page ----
AI_LABEL = "AI-led execution:"          # this bullet shrinks from 3 lines to 2; everything below it moves up one line; the patent line fills the gap under PROJECTS
AI_V2_TEXT = ("Use AI across the product workflow, from **data analysis** and **prototyping** to experiments outside the core product. "
              "Built **Astrodial** to drive **supply-side feature adoption**.")
PATENT_LABEL = "Patent (filed in India):"
PATENT_TEXT = "**Multimodal biometric system** using **knuckle, iris and face**, built for high-security regions."
SHIFT_PT = 11.25                         # one text line inside a bullet


def read_blocks(path="resume.pdf", v2=False):
    """Returns (doc, blocks). Each block: id, kind, label (kept as is), label_style, runs (editable body),
    n_lines, x (left edge of every line), first_x (where the body starts on line 1), ys (baseline of each line), center."""
    doc = fitz.open(path)
    page = doc[0]
    lines = _lines(page)
    blocks, i, section = [], 0, None
    HEADINGS = {"SUMMARY", "PROFESSIONAL EXPERIENCE", "PROJECTS", "SKILLS", "EDUCATION AND CERTIFICATIONS"}
    while i < len(lines):
        l = lines[i]; sp = l["spans"]; first = sp[0]
        txt = "".join(s["text"] for s in sp).strip()
        if txt in HEADINGS:
            section, i = txt, i + 1
            continue
        if i == 2 and section is None:                       # the centred tagline under the contact line
            blocks.append({"id": "tagline", "kind": "tagline", "label": "", "runs": _text_runs(sp), "n_lines": 1,
                           "x": l["x"], "first_x": l["x"], "ys": [l["y"]], "center": (l["bbox"][0] + l["bbox"][2]) / 2, "section": "HEAD"})
            i += 1
            continue
        if section == "SUMMARY":
            j = i
            while j < len(lines) and "".join(s["text"] for s in lines[j]["spans"]).strip() not in HEADINGS:
                j += 1
            grp = lines[i:j]
            blocks.append({"id": "summary", "kind": "para", "label": "", "runs": _join_lines([_text_runs(g["spans"]) for g in grp]),
                           "n_lines": len(grp), "x": grp[0]["x"], "first_x": grp[0]["x"], "ys": [g["y"] for g in grp], "section": section})
            i = j
            continue
        starts_label = (not _is_bold(first) is False) and first["color"] == LABEL_COLOR
        skill_label = section == "SKILLS" and _is_bold(first) and first["color"] == 0 and txt.split(":")[0] != txt and ":" in "".join(s["text"] for s in sp[:1])
        if section in ("PROFESSIONAL EXPERIENCE", "PROJECTS", "SKILLS") and (starts_label or skill_label):
            grp = [l]; j = i + 1
            while j < len(lines):
                nl = lines[j]; ns = nl["spans"]; ntxt = "".join(s["text"] for s in ns).strip()
                if ntxt in HEADINGS: break
                if ns[0]["color"] == LABEL_COLOR and _is_bold(ns[0]): break
                if section == "SKILLS" and _is_bold(ns[0]) and ":" in ns[0]["text"]: break
                if section != "SKILLS" and abs(nl["x"] - l["x"]) > 0.5: break       # company line (x=34) / right-hand date
                if section == "SKILLS" and nl["x"] != l["x"]: break
                grp.append(nl); j += 1
            label = sp[0]["text"]
            lab_w = sp[0]["bbox"][2] - sp[0]["bbox"][0]
            first_runs = _text_runs(sp[1:])
            if first_runs:                                   # the space after the label belongs to the layout, not the text
                first_runs[0] = (first_runs[0][0].lstrip(), first_runs[0][1])
            blocks.append({"id": f"b{len(blocks)}", "kind": "bullet", "label": label, "label_w": width(label, True), "label_color": first["color"],
                           "runs": _join_lines([first_runs] + [_text_runs(g["spans"]) for g in grp[1:]]),
                           "n_lines": len(grp), "x": l["x"], "first_x": l["x"] + width(label, True) + width(" ", False),
                           "ys": [g["y"] for g in grp], "section": section})
            i = j
            continue
        i += 1
    if v2:
        ai = next(b for b in blocks if b.get("label") == AI_LABEL)
        sahi = next(b for b in blocks if b.get("label") == "Sahi English:")
        ai["ys_orig"] = list(ai["ys"]); ai["ys"] = ai["ys"][:2]; ai["n_lines"] = 2
        ai["runs"] = to_runs(AI_V2_TEXT)
        for b in blocks:
            b["v2"] = {"ai_last_y": ai["ys_orig"][-1], "sahi_y": sahi["ys"][0], "sahi_x": sahi["x"]}
    return doc, blocks


# ---------- write ----------
def fits(block, markup, limit=RIGHT_LIMIT):
    """(ok, n_lines_needed). ok = wraps into exactly the block's original number of lines."""
    runs = to_runs(markup)
    if block["kind"] == "tagline":
        w = sum(width(t, b) for t, b in runs)
        return (1 if w <= 2 * (limit - block["center"]) and w <= 540 else 2), None
    lines = wrap(runs, block["first_x"], block["x"], limit)
    return len(lines), lines


PX = 0.75   # one content-stream unit is 0.75 pt (the page is drawn at 3.125 x 0.24)
_BT = re.compile(r"BT\n(.*?)\nET\n?", re.S)
_TM = re.compile(r"/F\d+ ([\d.]+) Tf\s+1 0 0 -1 ([\d.-]+) ([\d.-]+) Tm")


def _gids(font, text):
    out = []
    for ch in text:
        g = font.has_glyph(ord(ch))
        out.append(g if g else font.has_glyph(ord("?")))
    return "".join(f"{g:04X}" for g in out)


def _ops(block, markup, names):
    """Content-stream operators that draw the block's body in the same place, font, size and colour."""
    runs = to_runs(markup)
    if block["kind"] == "tagline":
        lines = [[(t, b) for t, b in runs]]
        xs = [block["center"] - line_width(lines[0]) / 2]
    else:
        lines = wrap(runs, block["first_x"], block["x"])
        xs = [block["first_x"]] + [block["x"]] * (len(lines) - 1)
    ops = ["q", "0 0 0 rg"]
    for line, x0, y in zip(lines, xs, block["ys"]):
        x = x0
        for k, (t, b) in enumerate(line):
            shown = t.rstrip() if k == len(line) - 1 else t
            if shown.strip():
                f = BOLD if b else REG
                ops.append(f"BT\n/{names[b]} {SIZE / PX:.4f} Tf\n1 0 0 -1 {x / PX:.5f} {y / PX:.5f} Tm\n<{_gids(f, shown)}> Tj\nET")
            x += width(t, b)
    ops.append("Q")
    return "\n".join(ops) + "\n"


_UNIT = re.compile(r"/(?:NonStruct|Lbl) <</MCID \d+ >>BDC\n.*?\nEMC\n", re.S)
_ANY_Y = re.compile(r"(?:Tm\b)")


def _unit_y(u):
    """Baseline (pt, top-down) of a drawn unit: its text run, or the centre of a bullet dot."""
    tm = _TM.search(u)
    if tm:
        return float(tm.group(3)) * PX
    m = re.search(r"([\d.]+) ([\d.]+) m\n", u)
    return float(m.group(2)) * PX if m else None


def _patent_ops(meta, names, sahi_dot, sahi_y_px):
    x0 = meta["sahi_x"]
    bx = x0 + width(PATENT_LABEL, True) + width(" ", False)
    runs = to_runs(PATENT_TEXT)
    if bx + sum(width(t, b) for t, b in runs) > RIGHT_LIMIT:
        raise RuntimeError("patent line does not fit on one line")
    ops = ["0 0 0 RG 0 0 0 rg", sahi_dot,                                   # bullet dot (copied from the line above), then the blue label colour
           ".1216 .2275 .4314 RG .1216 .2275 .4314 rg",
           f"BT\n/{names[True]} {SIZE / PX:.4f} Tf\n1 0 0 -1 {x0 / PX:.5f} {sahi_y_px:.5f} Tm\n<{_gids(BOLD, PATENT_LABEL)}> Tj\nET",
           "0 0 0 RG 0 0 0 rg"]
    x = bx
    for t, b in runs:
        ops.append(f"BT\n/{names[b]} {SIZE / PX:.4f} Tf\n1 0 0 -1 {x / PX:.5f} {sahi_y_px:.5f} Tm\n<{_gids(BOLD if b else REG, t)}> Tj\nET")
        x += width(t, b)
    return "\n".join(o.strip("\n") for o in ops) + "\n"


def render(src, texts, out, v2=False):
    """Copy src with the body of each block named in `texts` ({block id: markup}) replaced. Everything else in the
    file stays byte-for-byte as it was, and the new text sits in the same place in the content stream (reading order).
    v2=True also shortens the 'AI-led execution' bullet by one line and adds the patent line, still on one page."""
    doc, blocks = read_blocks(src, v2)
    page = doc[0]
    texts = dict(texts)
    if v2:
        ai = next(b for b in blocks if b.get("label") == AI_LABEL)
        texts.setdefault(ai["id"], AI_V2_TEXT)
    todo = {b["id"]: b for b in blocks if b["id"] in texts}
    page.insert_font(fontname="TailoredReg", fontfile=REG_FILE)
    page.insert_font(fontname="TailoredBold", fontfile=BOLD_FILE)
    names = {False: "TailoredReg", True: "TailoredBold"}
    xref = page.get_contents()[0]
    data = doc.xref_stream(xref).decode("latin1")
    done = set()

    def hit(m):
        tm = _TM.search(m.group(1))
        if not tm:
            return m.group(0)
        x, y = float(tm.group(2)) * PX, float(tm.group(3)) * PX
        for bid, b in todo.items():
            for k, by in enumerate(b.get("ys_orig", b["ys"])):
                if abs(y - by) < 0.3 and (b["kind"] == "tagline" or k > 0 or x >= b["x"] + b.get("label_w", 0) - 1.5):
                    if bid in done:
                        return ""
                    done.add(bid)
                    return _ops(b, texts[bid], names)
        return m.group(0)

    if not v2:
        new = _BT.sub(hit, data)
    else:
        meta = blocks[0]["v2"]
        units = list(_UNIT.finditer(data))
        pre, tail, pieces, ys = data[:units[0].start()], data[units[-1].end():], [], []
        for u in units:
            pieces.append(_BT.sub(hit, u.group(0))); ys.append(_unit_y(u.group(0)))
        lo = next(i for i, y in enumerate(ys) if y is not None and y > meta["ai_last_y"] + 1)
        hi = max(i for i, y in enumerate(ys) if y is not None and y <= meta["sahi_y"] + 1)
        dot_i = next(i for i in range(lo, hi + 1) if ys[i] is not None and "BT\n" not in units[i].group(0) and abs(ys[i] - (meta["sahi_y"] - 1.875)) < 0.6)
        dot_body = "\n".join(units[dot_i].group(0).split("\n")[1:-3])          # the circle's path ops only (no BDC/EMC wrapper, no colour tail)
        dy = SHIFT_PT / PX
        body = "".join(pieces[:lo]) + f"1 0 0 1 0 -{dy:g} cm\n" + "".join(pieces[lo:hi + 1]) + f"1 0 0 1 0 {dy:g} cm\n"
        body += _patent_ops(meta, names, dot_body, meta["sahi_y"] / PX) + "".join(pieces[hi + 1:])
        new = pre + body + tail
        # the PROJECTS heading rule sits at the top of the stream (px y=887): move it with the section
        new = re.sub(r"(45 )(887)( 704 1 re)", lambda m: f"{m.group(1)}{887 - dy:g}{m.group(3)}", new, count=1)
    missing = [k for k in todo if k not in done]
    if missing:
        raise RuntimeError(f"blocks not found in the content stream: {missing}")
    doc.update_stream(xref, new.encode("latin1"))
    try:
        doc.subset_fonts()
    except Exception:
        pass
    doc.save(out, garbage=4, deflate=True)
    doc.close()


def make_v2(src, out):
    """The base resume with the patent line (no tailoring)."""
    render(src, {}, out, v2=True)
