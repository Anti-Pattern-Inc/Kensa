"""kensa_pdf.py - the PDF report of a review (``kensa.py export --format pdf``).

Renders the dict built by ``kensa.report_data`` with reportlab (pure Python; installed by ``uv run`` through the PEP 723 block
of kensa.py). Nothing here reads the state directory or touches AWS: it only lays out what it is given.

Fonts: a Japanese report needs a CJK font. In order: $KENSA_PDF_FONT (a .ttf, or a .ttc with TrueType outlines), a few well-known
TrueType Japanese fonts (IPAex / IPA / Meiryo / Yu Gothic / MS Gothic), then reportlab's built-in CID font HeiseiKakuGo-W5,
which needs no font file (it is not embedded; PDF viewers substitute a Japanese Gothic font). An English report with only
Latin text uses Helvetica.
"""
import os
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (CondPageBreak, Flowable, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle)
from reportlab.platypus.doctemplate import BaseDocTemplate
from reportlab.platypus.frames import Frame

# ------------------------------------------------------------------ palette (the xlsx header navy, and the xlsx verdict fills)
NAVY = colors.HexColor("#1F3864")
NAVY_2 = colors.HexColor("#2F4F86")
INK = colors.HexColor("#1D2433")
MUTED = colors.HexColor("#5B6475")
RULE = colors.HexColor("#D5DAE3")
PAPER_2 = colors.HexColor("#F4F6FA")
ACCENT = colors.HexColor("#E8A33D")

V_STYLE = {    # verdict key -> (stroke / text colour, fill)
    "○": (colors.HexColor("#2E7D32"), colors.HexColor("#C6EFCE")),
    "△": (colors.HexColor("#A86B00"), colors.HexColor("#FFEB9C")),
    "✗": (colors.HexColor("#C62828"), colors.HexColor("#FFC7CE")),
    "assumed": (colors.HexColor("#B4532A"), colors.HexColor("#F8CBAD")),
    "N/A": (colors.HexColor("#6B7280"), colors.HexColor("#E7E6E6")),
    "undetermined": (colors.HexColor("#8A6D3B"), colors.HexColor("#FBE7D3")),
}
V_ORDER = ("○", "△", "✗", "assumed", "N/A", "undetermined")
RISK_STYLE = {    # question risk -> (fill, text colour)
    "HIGH": (colors.HexColor("#C62828"), colors.white),
    "MEDIUM": (colors.HexColor("#E3A21A"), colors.white),
    "NONE": (colors.HexColor("#2E7D32"), colors.white),
    "NOT_APPLICABLE": (colors.HexColor("#D3D7DE"), colors.HexColor("#5B6475")),
    "UNRESOLVED": (colors.HexColor("#FBE3D3"), colors.HexColor("#B4532A")),
}
RISK_ORDER = ("HIGH", "MEDIUM", "NONE", "NOT_APPLICABLE", "UNRESOLVED")
SRC_STYLE = {    # verdict source -> bar colour (darker = stronger evidence)
    "aws": colors.HexColor("#1F3864"), "repo": colors.HexColor("#3B6FB6"), "interview": colors.HexColor("#9DBBE3"),
    "imported": colors.HexColor("#B9A6D9"), "assumed": colors.HexColor("#E59A72"), "undetermined": colors.HexColor("#E3E6EB"),
}
SRC_ORDER = ("aws", "repo", "interview", "imported", "assumed", "undetermined")
PRIO_COLOR = {"P1": colors.HexColor("#C62828"), "P2": colors.HexColor("#E07A1F"), "P3": colors.HexColor("#3B6FB6")}

PAGE_W, PAGE_H = A4
MARGIN_X = 16 * mm
CONTENT_W = PAGE_W - 2 * MARGIN_X

# ------------------------------------------------------------------ fonts
_TTF_CANDIDATES = (
    "/usr/share/fonts/opentype/ipaexfont-gothic/ipaexg.ttf",
    "/usr/share/fonts/truetype/ipaexfont-gothic/ipaexg.ttf",
    "/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf",
    "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
    "/usr/share/fonts/ipa-gothic/ipag.ttf",
    os.path.expanduser("~/Library/Fonts/ipaexg.ttf"),
    os.path.expanduser("~/.fonts/ipaexg.ttf"),
    "C:/Windows/Fonts/meiryo.ttc",
    "C:/Windows/Fonts/YuGothR.ttc",
    "C:/Windows/Fonts/msgothic.ttc",
)


def _try_ttf(name, path):
    try:
        pdfmetrics.registerFont(TTFont(name, path, subfontIndex=0) if path.lower().endswith(".ttc") else TTFont(name, path))
        return True
    except Exception:    # CFF-outline OpenType, a broken file, no permission: try the next one
        return False


def setup_fonts(need_cjk):
    """(regular, bold, latin_only). Bold is the same face when the font has a single weight."""
    env = os.environ.get("KENSA_PDF_FONT")
    for path in ([env] if env else []) + list(_TTF_CANDIDATES):
        if path and os.path.isfile(path) and _try_ttf("KensaJP", path):
            return "KensaJP", "KensaJP", False
    if need_cjk:
        pdfmetrics.registerFont(UnicodeCIDFont("HeiseiKakuGo-W5"))
        return "HeiseiKakuGo-W5", "HeiseiKakuGo-W5", False
    return "Helvetica", "Helvetica-Bold", True


# ------------------------------------------------------------------ small flowables
class VerdictMark(Flowable):
    """A verdict drawn as a vector shape (no font glyph needed): ○ circle, △ triangle, ✗ cross, N/A and ? as text in a chip."""

    def __init__(self, key, size=11, font="Helvetica-Bold"):
        super().__init__()
        self.key, self.size, self.font = key, size, font
        self.width = self.height = size

    def wrap(self, aw, ah):
        return self.size, self.size

    def draw(self):
        c, s = self.canv, self.size
        stroke, fill = V_STYLE[self.key]
        c.saveState()
        c.setFillColor(fill)
        c.setStrokeColor(stroke)
        c.roundRect(0, 0, s, s, 2.2, stroke=0, fill=1)
        c.setLineWidth(1.3)
        m = s * 0.24
        if self.key == "○":
            c.circle(s / 2, s / 2, s / 2 - m, stroke=1, fill=0)
        elif self.key == "△":
            p = c.beginPath()
            p.moveTo(s / 2, s - m)
            p.lineTo(m * 0.8, m)
            p.lineTo(s - m * 0.8, m)
            p.close()
            c.drawPath(p, stroke=1, fill=0)
        elif self.key in ("✗", "assumed"):
            if self.key == "assumed":
                c.setDash(1.6, 1.2)
            c.line(m, m, s - m, s - m)
            c.line(m, s - m, s - m, m)
        else:
            c.setFillColor(stroke)
            txt = "N/A" if self.key == "N/A" else "?"
            fs = s * (0.42 if txt == "N/A" else 0.7)
            c.setFont(self.font, fs)
            c.drawCentredString(s / 2, s / 2 - fs * 0.35, txt)
        c.restoreState()


class StackBar(Flowable):
    """A horizontal 100% bar of verdict counts."""

    def __init__(self, counts, width, height=9, radius=2):
        super().__init__()
        self.counts, self.width, self.height, self.radius = counts, width, height, radius

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c = self.canv
        total = sum(self.counts.get(k, 0) for k in V_ORDER)
        c.saveState()
        p = c.beginPath()
        p.roundRect(0, 0, self.width, self.height, self.radius)
        c.clipPath(p, stroke=0, fill=0)
        c.setFillColor(PAPER_2)
        c.rect(0, 0, self.width, self.height, stroke=0, fill=1)
        x = 0
        for k in V_ORDER:
            n = self.counts.get(k, 0)
            if not n or not total:
                continue
            wd = self.width * n / total
            c.setFillColor(V_STYLE[k][0] if k not in ("N/A", "undetermined") else V_STYLE[k][1])
            if k == "assumed":
                c.setFillColor(colors.HexColor("#E59A72"))
            c.rect(x, 0, wd + 0.3, self.height, stroke=0, fill=1)
            x += wd
        c.restoreState()


class SegBar(Flowable):
    """A horizontal 100% bar from (count, colour) segments."""

    def __init__(self, segments, width, height=9, radius=2):
        super().__init__()
        self.segments, self.width, self.height, self.radius = segments, width, height, radius

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c = self.canv
        total = sum(n for n, _ in self.segments)
        c.saveState()
        p = c.beginPath()
        p.roundRect(0, 0, self.width, self.height, self.radius)
        c.clipPath(p, stroke=0, fill=0)
        c.setFillColor(PAPER_2)
        c.rect(0, 0, self.width, self.height, stroke=0, fill=1)
        x = 0
        for n, col in self.segments:
            if not n or not total:
                continue
            wd = self.width * n / total
            c.setFillColor(col)
            c.rect(x, 0, wd + 0.3, self.height, stroke=0, fill=1)
            x += wd
        c.restoreState()


class Heatmap(Flowable):
    """Pillars as rows, one square per question coloured by its estimated risk; long rows wrap."""

    def __init__(self, pillars, width, font, bold, label_w=50 * mm, cell=6.6 * mm, gap=1.3 * mm, row_gap=2.6 * mm):
        super().__init__()
        self.pillars, self.width, self.font, self.bold = pillars, width, font, bold
        self.label_w, self.cell, self.gap, self.row_gap = label_w, cell, gap, row_gap
        self.per_line = max(int((width - label_w + gap) // (cell + gap)), 1)
        self.lines = [max((len(p["qrisk"]) + self.per_line - 1) // self.per_line, 1) for p in pillars]
        self.height = sum(n * (cell + gap) - gap for n in self.lines) + row_gap * max(len(pillars) - 1, 0)

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c, cell, gap = self.canv, self.cell, self.gap
        y = self.height
        for p, lines in zip(self.pillars, self.lines):
            c.setFillColor(INK)
            c.setFont(self.bold, 7.8)
            c.drawString(0, y - cell / 2 - 2.6, _fit(p["name"], self.bold, 7.8, self.label_w - 11 * mm))
            hri = sum(1 for q in p["qrisk"] if q["state"] == "HIGH")
            c.setFont(self.font, 6.6)
            c.setFillColor(RISK_STYLE["HIGH"][0] if hri else MUTED)
            c.drawRightString(self.label_w - 3 * mm, y - cell / 2 - 2.4, f"{hri}/{len(p['qrisk'])}")
            for k, q in enumerate(p["qrisk"]):
                col, row = k % self.per_line, k // self.per_line
                x = self.label_w + col * (cell + gap)
                yy = y - (row + 1) * cell - row * gap
                fill, ink = RISK_STYLE[q["state"]]
                c.setFillColor(fill)
                if q["state"] == "UNRESOLVED":
                    c.setStrokeColor(RISK_STYLE["UNRESOLVED"][1])
                    c.setLineWidth(0.6)
                    c.setDash(1.2, 1)
                    c.roundRect(x, yy, cell, cell, 1.4, stroke=1, fill=1)
                    c.setDash()
                else:
                    c.roundRect(x, yy, cell, cell, 1.4, stroke=0, fill=1)
                c.setFillColor(ink)
                c.setFont(self.font, 6.2)
                c.drawCentredString(x + cell / 2, yy + cell / 2 - 2.1, str(k + 1))
            y -= lines * (cell + gap) - gap + self.row_gap


class Tile(Flowable):
    """A KPI tile: label, big value, a sub line, and an optional progress bar (0..1)."""

    def __init__(self, label, value, sub, width, font, bold, ratio=None, tone=NAVY, height=31 * mm):
        super().__init__()
        self.label, self.value, self.sub, self.width, self.font, self.bold = label, value, sub, width, font, bold
        self.ratio, self.tone, self.height = ratio, tone, height

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c, w, h = self.canv, self.width, self.height
        c.saveState()
        c.setFillColor(colors.white)
        c.setStrokeColor(RULE)
        c.setLineWidth(0.7)
        c.roundRect(0, 0, w, h, 3, stroke=1, fill=1)
        c.setFillColor(self.tone)
        c.rect(0, h - 2.2, w, 2.2, stroke=0, fill=1)
        c.setFillColor(MUTED)
        c.setFont(self.font, 7.6)
        c.drawString(4 * mm, h - 7.5 * mm, self.label)
        c.setFillColor(self.tone)
        c.setFont(self.bold, 22)
        c.drawString(4 * mm, h - 17 * mm, self.value)
        if self.ratio is not None:
            bw = w - 8 * mm
            c.setFillColor(PAPER_2)
            c.roundRect(4 * mm, 9 * mm, bw, 2.4, 1.2, stroke=0, fill=1)
            c.setFillColor(self.tone)
            c.roundRect(4 * mm, 9 * mm, max(bw * min(max(self.ratio, 0), 1), 2.4), 2.4, 1.2, stroke=0, fill=1)
        c.setFillColor(MUTED)
        c.setFont(self.font, 6.4)
        c.drawString(4 * mm, 4 * mm, _fit(self.sub, self.font, 6.4, w - 6 * mm))
        c.restoreState()


# ------------------------------------------------------------------ the document
class _Doc(BaseDocTemplate):
    def __init__(self, path, data, fonts, **kw):
        super().__init__(path, pagesize=A4, leftMargin=MARGIN_X, rightMargin=MARGIN_X, topMargin=20 * mm, bottomMargin=17 * mm,
                         title=data["title"], author="kensa", subject=data["labels"]["doc_title"], **kw)
        self.data, (self.font, self.bold, _) = data, fonts
        cover = Frame(MARGIN_X, 17 * mm, CONTENT_W, PAGE_H - 17 * mm - 88 * mm, id="cover", leftPadding=0, rightPadding=0, topPadding=0)
        body = Frame(MARGIN_X, 17 * mm, CONTENT_W, PAGE_H - 37 * mm, id="body", leftPadding=0, rightPadding=0, topPadding=0)
        self.addPageTemplates([PageTemplate("cover", [cover], onPage=self._cover), PageTemplate("body", [body], onPage=self._page)])

    def _footer(self, c):
        L = self.data["labels"]
        c.setStrokeColor(RULE)
        c.setLineWidth(0.5)
        c.line(MARGIN_X, 12.5 * mm, PAGE_W - MARGIN_X, 12.5 * mm)
        c.setFont(self.font, 6.8)
        c.setFillColor(MUTED)
        c.drawString(MARGIN_X, 8.5 * mm, "kensa  ·  " + self.data["generated"])
        c.drawRightString(PAGE_W - MARGIN_X, 8.5 * mm, L["page"].format(n=c.getPageNumber()))

    def _cover(self, c, doc):
        d, L = self.data, self.data["labels"]
        c.saveState()
        top = 88 * mm
        c.setFillColor(NAVY)
        c.rect(0, PAGE_H - top, PAGE_W, top, stroke=0, fill=1)
        c.setFillColor(NAVY_2)    # a quiet geometric accent
        p = c.beginPath()
        p.moveTo(PAGE_W * 0.62, PAGE_H)
        p.lineTo(PAGE_W, PAGE_H)
        p.lineTo(PAGE_W, PAGE_H - top)
        p.lineTo(PAGE_W * 0.80, PAGE_H - top)
        p.close()
        c.drawPath(p, stroke=0, fill=1)
        c.setFillColor(ACCENT)
        c.rect(MARGIN_X, PAGE_H - 24 * mm, 14 * mm, 1.6, stroke=0, fill=1)
        c.setFillColor(colors.HexColor("#AFC0DE"))
        c.setFont(self.bold, 8.5)
        c.drawString(MARGIN_X, PAGE_H - 20 * mm, L["kicker"])
        c.setFillColor(colors.white)
        c.setFont(self.bold, 24)
        c.drawString(MARGIN_X, PAGE_H - 36 * mm, L["doc_title"])
        c.setFont(self.bold, 15)
        c.drawString(MARGIN_X, PAGE_H - 47 * mm, _fit(d["service"], self.bold, 15, CONTENT_W * 0.9))
        y = PAGE_H - 61 * mm
        c.setFont(self.font, 8.4)
        for k, v in d["facts"]:
            c.setFillColor(colors.HexColor("#AFC0DE"))
            c.drawString(MARGIN_X, y, k)
            c.setFillColor(colors.white)
            c.drawString(MARGIN_X + 26 * mm, y, _fit(v, self.font, 8.4, CONTENT_W - 30 * mm))
            y -= 5.2 * mm
        c.restoreState()
        self._footer(c)

    def _page(self, c, doc):
        d = self.data
        c.saveState()
        c.setFillColor(NAVY)
        c.rect(0, PAGE_H - 6, PAGE_W, 6, stroke=0, fill=1)
        c.setFont(self.bold, 7.6)
        c.setFillColor(NAVY)
        c.drawString(MARGIN_X, PAGE_H - 13 * mm, d["labels"]["doc_title"])
        c.setFont(self.font, 7.6)
        c.setFillColor(MUTED)
        c.drawRightString(PAGE_W - MARGIN_X, PAGE_H - 13 * mm, _fit(d["service"], self.font, 7.6, CONTENT_W * 0.55))
        c.setStrokeColor(RULE)
        c.setLineWidth(0.5)
        c.line(MARGIN_X, PAGE_H - 15 * mm, PAGE_W - MARGIN_X, PAGE_H - 15 * mm)
        c.restoreState()
        self._footer(c)


def _fit(text, font, size, width):
    text = str(text or "")
    if pdfmetrics.stringWidth(text, font, size) <= width:
        return text
    while text and pdfmetrics.stringWidth(text + "…", font, size) > width:
        text = text[:-1]
    return text + "…"


def render(data, out):
    """Write the report. ``data`` comes from kensa.report_data (labels already in the export language)."""
    blob = repr(data)
    fonts = setup_fonts(need_cjk=any(ord(ch) > 0x24FF for ch in blob))
    font, bold, latin = fonts
    L = data["labels"]
    cjk = not latin

    def T(s):
        s = "" if s is None else str(s)
        if latin:
            s = s.replace("○", "(o)").replace("△", "(~)").replace("✗", "(x)").replace("★", "*")
        else:
            s = s.replace("✗", "×")    # not in the CID font
        return escape(s).replace("\n", "<br/>")

    def S(name, **kw):
        base = dict(fontName=font, fontSize=8.4, leading=12, textColor=INK, wordWrap="CJK" if cjk else None)
        base.update(kw)
        return ParagraphStyle(name, **base)

    st = {
        "h1": S("h1", fontName=bold, fontSize=15, leading=20, textColor=NAVY, spaceBefore=2, spaceAfter=6),
        "h2": S("h2", fontName=bold, fontSize=10.5, leading=14, textColor=NAVY, spaceBefore=8, spaceAfter=4),
        "body": S("body"),
        "small": S("small", fontSize=7.2, leading=10, textColor=MUTED),
        "cell": S("cell", fontSize=7.4, leading=10.2),
        "cellm": S("cellm", fontSize=6.6, leading=9, textColor=MUTED),
        "cellb": S("cellb", fontName=bold, fontSize=7.6, leading=10.4),
        "th": S("th", fontName=bold, fontSize=7, leading=9.4, textColor=colors.white),
        "thc": S("thc", fontName=bold, fontSize=7, leading=9.4, textColor=colors.white, alignment=TA_CENTER),
        "c": S("c", fontSize=7.4, leading=10, alignment=TA_CENTER),
        "note": S("note", fontSize=7.4, leading=11, textColor=MUTED),
    }
    P = lambda s, style="cell": Paragraph(T(s), st[style])
    pct = lambda r: f"{round(r * 100)}%"

    def table(rows, widths, header=True, zebra=True, extra=()):
        tb = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
        cmds = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.4),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE)]
        if header:
            cmds += [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("VALIGN", (0, 0), (-1, 0), "MIDDLE")]
        if zebra:
            for r in range(1 if header else 0, len(rows)):
                if (r - (1 if header else 0)) % 2 == 1:
                    cmds.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#FAFBFD")))
        tb.setStyle(TableStyle(cmds + list(extra)))
        return tb

    def mark(key, size=11):
        return VerdictMark(key, size, bold)

    def legend():
        cells = []
        for k in V_ORDER:
            cells += [mark(k, 9), P(L["legend"][k], "cellm")]
        tb = Table([cells], colWidths=_legend_widths([L["legend"][k] for k in V_ORDER], font, 6.6))
        tb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 1.5),
                                ("RIGHTPADDING", (0, 0), (-1, -1), 1.5), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        return tb

    def swatch_legend(entries, size=6.8):
        """entries: (colour, label, dashed) -> one row of colour chips with labels."""
        cells, widths = [], []
        for col, label, dashed in entries:
            d = Table([[""]], colWidths=[8], rowHeights=[8])
            d.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), col)] + ([("BOX", (0, 0), (-1, -1), 0.6, RISK_STYLE["UNRESOLVED"][1])] if dashed else [])))
            cells += [d, P(label, "cellm")]
            widths += [12, pdfmetrics.stringWidth(label, font, 6.6) + 10]
        slack = max(CONTENT_W - sum(widths), 0) / max(len(entries), 1)
        widths = [w + (slack if i % 2 else 0) for i, w in enumerate(widths)]
        tb = Table([cells], colWidths=widths)
        tb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 1.5),
                                ("RIGHTPADDING", (0, 0), (-1, -1), 1.5), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        return tb

    def svc_line(it):
        if not it.get("services"):
            return []
        return [Paragraph(f"<font color='#2F4F86'><b>{T(L['services'])}</b></font>  " + T("  ·  ".join(it["services"])), st["cellm"])]

    def rec_cell(it, n):
        # the action itself is written by the agent (or, as a fallback, already names the services); the coarse per-area service
        # hints are shown only where nothing has been decided yet (open items that are assumed or undetermined)
        return [P(_short(it["recommendation"] or "", n) or "-")]

    def prio_chip(p):
        p = p or "-"
        col = PRIO_COLOR.get(p, MUTED)
        return Paragraph(f'<font color="{col.hexval().replace("0x", "#")}"><b>{escape(p)}</b></font>', st["c"])

    story = [NextPageTemplate("body")]
    tot = data["totals"]

    # ---------------- cover body: KPI tiles, verdict distribution, FTR readiness, top actions
    gap = 3.5 * mm
    tw = (CONTENT_W - 3 * gap) / 4
    tiles = [
        Tile(L["kpi_confirmed"], pct(tot["confirmed_rate"]), L["kpi_confirmed_sub"], tw, font, bold, tot["confirmed_rate"]),
        Tile(L["kpi_recorded"], pct(tot["recorded_rate"]), L["kpi_recorded_sub"], tw, font, bold, tot["recorded_rate"], tone=NAVY_2),
        Tile(L["kpi_hri"], str(tot["hri"]), L["kpi_hri_sub"], tw, font, bold, tone=V_STYLE["✗"][0] if tot["hri"] else V_STYLE["○"][0]),
        Tile(L["kpi_open"], str(tot["open"]), L["kpi_open_sub"], tw, font, bold, tone=V_STYLE["assumed"][0] if tot["open"] else V_STYLE["○"][0]),
    ]
    kpi = Table([tiles], colWidths=[tw + gap] * 3 + [tw])
    kpi.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    story += [Spacer(1, 9 * mm), kpi, Spacer(1, 7 * mm)]

    story += [Paragraph(T(L["dist_title"].format(n=tot["total"])), st["h2"]), StackBar(tot["counts"], CONTENT_W, 12, 3), Spacer(1, 2.5 * mm)]
    nums = []
    for k in V_ORDER:
        nums += [mark(k, 9), Paragraph(f"<b>{tot['counts'].get(k, 0)}</b>  <font color='#5B6475'>{T(L['legend'][k])}</font>", st["cell"])]
    nt = Table([nums], colWidths=_legend_widths([f"{tot['counts'].get(k, 0)}  {L['legend'][k]}" for k in V_ORDER], font, 7.4))
    nt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 1.5), ("RIGHTPADDING", (0, 0), (-1, -1), 1)]))
    story += [nt, Spacer(1, 6 * mm)]

    story.append(Paragraph(T(L["ftr_title"]), st["h2"]))
    cards = []
    for f in data["ftr"]:
        tone = {"ready": V_STYLE["○"], "not_ready": V_STYLE["✗"], "pending": V_STYLE["undetermined"]}[f["state"]]
        label = {"ready": L["ftr_ready"], "not_ready": L["ftr_not_ready"], "pending": L["ftr_pending"]}[f["state"]]
        inner = Table([[P(f["pillar"], "cellb")],
                       [Paragraph(f'<font color="{tone[0].hexval().replace("0x", "#")}"><b>{T(label)}</b></font>', S("fl", fontName=bold, fontSize=11, leading=14))],
                       [P(L["ftr_detail"].format(hri=f["hri"], u=f["unresolved"]), "cellm")]],
                      colWidths=[(CONTENT_W - 2 * gap) / 3 - 2])
        inner.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), tone[1]), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                                   ("TOPPADDING", (0, 0), (0, 0), 7), ("BOTTOMPADDING", (0, -1), (-1, -1), 7),
                                   ("TOPPADDING", (0, 1), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -2), 1),
                                   ("LINEBEFORE", (0, 0), (0, -1), 3, tone[0])]))
        cards.append(inner)
    if cards:
        ft = Table([cards], colWidths=[(CONTENT_W - 2 * gap) / 3 + gap] * (len(cards) - 1) + [(CONTENT_W - 2 * gap) / 3])
        ft.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        story += [ft, Spacer(1, 6 * mm)]

    idx = {it["choice_id"]: it for it in data["items"]}
    top = [idx[c] for c in data["actions"]][:5]
    story.append(Paragraph(T(L["top_title"]), st["h2"]))
    if top:
        rows = [[prio_chip(it["priority"]), mark(it["vkey"], 10),
                 [P(it["best_practice"], "cellb"), P(it["pillar"] + "  ·  " + it["choice_id"], "cellm")],
                 rec_cell(it, 150)] for it in top]
        story.append(table(rows, [12 * mm, 8 * mm, 62 * mm, CONTENT_W - 82 * mm], header=False))
    else:
        story.append(P(L["none"], "body"))
    story.append(PageBreak())

    # ---------------- 1. summary by pillar
    story.append(Paragraph(T("1. " + L["sec_summary"]), st["h1"]))
    h = L["pillar_hdr"]
    rows = [[P(h[0], "th"), P(h[1], "th")] + [P(x, "thc") for x in h[2:]]]
    bar_w = 46 * mm
    for p in data["pillars"]:
        c = p["counts"]
        name = [P(p["name"], "cellb")] + ([P("FTR", "cellm")] if p["ftr"] else [])
        rows.append([name, StackBar(c, bar_w - 8, 8)] +
                    [P(str(p["counts_plain"].get(k, 0)), "c") for k in ("○", "△", "✗", "N/A", "undetermined")] +
                    [P(str(p["assumed"]), "c"), P(str(p["hri"]), "c"), P(pct(p["confirmed_rate"]), "c")])
    rows.append([P(data["total_label"], "cellb"), StackBar(tot["counts"], bar_w - 8, 8)] +
                [P(str(tot["counts_plain"].get(k, 0)), "c") for k in ("○", "△", "✗", "N/A", "undetermined")] +
                [P(str(tot["assumed"]), "c"), P(str(tot["hri"]), "c"), P(pct(tot["confirmed_rate"]), "c")])
    fixed = CONTENT_W - 40 * mm - bar_w - 15 * mm
    story.append(table(rows, [40 * mm, bar_w] + [fixed / 7] * 7 + [15 * mm], extra=[
        ("VALIGN", (1, 1), (-1, -1), "MIDDLE"), ("LINEABOVE", (0, -1), (-1, -1), 0.9, NAVY), ("BACKGROUND", (0, -1), (-1, -1), PAPER_2)]))
    story += [Spacer(1, 2.5 * mm), legend(), Spacer(1, 6 * mm)]

    # risk heatmap
    hm = [Paragraph(T(L["heat_title"]), st["h2"]), Heatmap(data["pillars"], CONTENT_W, font, bold), Spacer(1, 3 * mm),
          swatch_legend([(RISK_STYLE[k][0], L["heat_legend"][k], k == "UNRESOLVED") for k in RISK_ORDER]), Spacer(1, 1.5 * mm),
          P(L["heat_note"], "small")]
    story += [KeepTogether(hm), Spacer(1, 3 * mm)]
    hri_rows = []
    for p in data["pillars"]:
        qs = [f"{k + 1}. {q['title']}" for k, q in enumerate(p["qrisk"]) if q["state"] == "HIGH"]
        if qs:
            hri_rows.append([P(p["name"], "cellb"), P("  /  ".join(qs))])
    if hri_rows:
        story.append(table([[P(L["heat_hri"], "th"), P("", "th")]] + hri_rows, [40 * mm, CONTENT_W - 40 * mm],
                           extra=[("SPAN", (0, 0), (-1, 0))]))
    story.append(Spacer(1, 6 * mm))

    # where the verdicts come from
    rows = []
    for p in data["pillars"]:
        src = p["sources"]
        n = sum(src.values()) or 1
        backed = (src.get("aws", 0) + src.get("repo", 0)) / n
        rows.append([P(p["name"], "cellb"), SegBar([(src.get(k, 0), SRC_STYLE[k]) for k in SRC_ORDER], CONTENT_W - 72 * mm, 9),
                     P(L["src_backed"].format(pct=pct(backed)), "cellm")])
    sb = Table(rows, colWidths=[42 * mm, CONTENT_W - 70 * mm, 28 * mm])
    sb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                            ("TOPPADDING", (0, 0), (-1, -1), 2.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2), ("LEFTPADDING", (2, 0), (2, -1), 6)]))
    used = [k for k in SRC_ORDER if any(p["sources"].get(k) for p in data["pillars"])]
    story += [KeepTogether([Paragraph(T(L["src_title"]), st["h2"]), sb, Spacer(1, 2.5 * mm),
                            swatch_legend([(SRC_STYLE[k], data["source_labels"][k], False) for k in used]), Spacer(1, 1.5 * mm),
                            P(L["src_note"], "small")]), Spacer(1, 6 * mm)]

    story.append(Paragraph(T(L["tier_title"]), st["h2"]))
    rows = [[P(x["label"], "cellb"), P(str(x["count"]), "c"), P(x["meaning"])] for x in data["tiers"]]
    story.append(table(rows, [32 * mm, 16 * mm, CONTENT_W - 48 * mm], header=False))
    story.append(Spacer(1, 5 * mm))
    for n in data["notes"]:
        story.append(P(n, "note"))

    # ---------------- 2. action plan
    story += [CondPageBreak(90 * mm), Spacer(1, 8 * mm), Paragraph(T("2. " + L["sec_actions"]), st["h1"])]
    acts = [idx[c] for c in data["actions"]]
    mx = data["matrix"]
    if acts and mx["cells"]:
        cols = mx["cols"]
        cw = (CONTENT_W - 22 * mm) / len(cols)
        grid = [[P(L["mx_prio"] + " \\ " + L["mx_effort"], "thc")] + [P(e, "thc") for e in cols]]
        extra = [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("BACKGROUND", (0, 1), (0, -1), PAPER_2), ("GRID", (0, 0), (-1, -1), 0.6, colors.white),
                 ("VALIGN", (0, 0), (-1, -1), "TOP"), ("VALIGN", (0, 1), (0, -1), "MIDDLE")]
        tints = {"P1": colors.HexColor("#FDEDED"), "P2": colors.HexColor("#FEF4E8"), "P3": colors.HexColor("#EEF3FA")}
        for r, pr in enumerate(mx["rows"], 1):
            row = [prio_chip(pr)]
            for ci, ef in enumerate(cols, 1):
                ids = mx["cells"].get(f"{pr}|{ef}", [])
                quick = pr == "P1" and ef == "S"
                head = f"<b>{len(ids)}</b>" + (f"  <font size=8 color='#2E7D32'>{T(L['mx_quick'])}</font>" if quick and ids else "")
                body = [Paragraph(head, S("mxn", fontName=bold, fontSize=13, leading=17, textColor=PRIO_COLOR[pr]))]
                for cid in ids[:4]:
                    body.append(P("・" + _short(idx[cid]["best_practice"], 34) if cjk else "- " + _short(idx[cid]["best_practice"], 40), "cellm"))
                if len(ids) > 4:
                    body.append(P(L["mx_more"].format(n=len(ids) - 4), "cellm"))
                row.append(body)
                extra.append(("BACKGROUND", (ci, r), (ci, r), tints[pr] if ids else colors.HexColor("#FAFBFD")))
                if quick and ids:
                    extra += [("BOX", (ci, r), (ci, r), 1.4, colors.HexColor("#2E7D32"))]
            grid.append(row)
        g = Table(grid, colWidths=[22 * mm] + [cw] * len(cols))
        g.setStyle(TableStyle(extra + [("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                                       ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        blk = [Paragraph(T(L["mx_title"]), st["h2"]), g]
        if mx["unset"]:
            blk += [Spacer(1, 1.5 * mm), P(L["mx_unset"].format(n=mx["unset"]), "small")]
        story += [KeepTogether(blk), Spacer(1, 5 * mm)]
    if acts:
        h = L["action_hdr"]
        rows = [[P(h[0], "thc"), P(h[1], "th"), P(h[2], "thc"), P(h[3], "th"), P(h[4], "thc"), P(h[5], "th"), P(h[6], "th")]]
        for it in acts:
            rows.append([prio_chip(it["priority"]), [P(it["best_practice"], "cellb"), P(it["pillar"] + " · " + it["choice_id"], "cellm")],
                         mark(it["vkey"], 10), rec_cell(it, 420), P(it["effort"] or "-", "c"),
                         [P(it["owner"] or L["unassigned"]), P(it["due"] or "", "cellm")], P(it["status"])])
        story.append(table(rows, [11 * mm, 42 * mm, 9 * mm, CONTENT_W - 106 * mm, 9 * mm, 22 * mm, 13 * mm],
                           extra=[("ALIGN", (2, 1), (2, -1), "CENTER")]))
    else:
        story.append(P(L["none"], "body"))

    # ---------------- 3. open items
    story += [PageBreak(), Paragraph(T("3. " + L["sec_open"]), st["h1"])]
    opens = [it for it in data["items"] if it["reason"]]
    if opens:
        h = L["open_hdr"]
        rows = [[P(h[0], "th"), P(h[1], "thc"), P(h[2], "th"), P(h[3], "th")]]
        for it in opens:
            rows.append([[P(it["best_practice"], "cellb"), P(it["pillar"] + " · " + it["choice_id"], "cellm")], mark(it["vkey"], 10),
                         [P(it["source"]), P(it["confidence"], "cellm")], [P(it["reason"])] + (svc_line(it) if it["vkey"] in ("assumed", "undetermined") else [])])
        story.append(table(rows, [56 * mm, 11 * mm, 30 * mm, CONTENT_W - 97 * mm]))
    else:
        story.append(P(L["none"], "body"))

    # ---------------- 4. findings by pillar
    story += [PageBreak(), Paragraph(T("4. " + L["sec_details"]), st["h1"])]
    h = L["detail_hdr"]
    for p in data["pillars"]:
        its = [it for it in data["items"] if it["pillar"] == p["name"]]
        head = Table([[P(p["name"], "h2"), StackBar(p["counts"], 60 * mm, 8)],
                      [P(L["pillar_stats"].format(n=len(its), rate=pct(p["confirmed_rate"]), hri=p["hri"]), "small"), ""]],
                     colWidths=[CONTENT_W - 62 * mm, 62 * mm])
        head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                  ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("ALIGN", (1, 0), (1, 0), "RIGHT"), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
        rows = [[P(h[0], "th"), P(h[1], "th"), P(h[2], "th"), P(h[3], "th")]]
        q_prev = None
        extra = []
        for it in its:
            if it["question_id"] != q_prev:
                rows.append([P(it["question_title"] or it["question_id"], "cellb"), "", "", ""])
                extra += [("SPAN", (0, len(rows) - 1), (-1, len(rows) - 1)), ("BACKGROUND", (0, len(rows) - 1), (-1, len(rows) - 1), PAPER_2)]
                q_prev = it["question_id"]
            rows.append([mark(it["vkey"], 11), [P(it["best_practice"]), P(it["choice_id"], "cellm")],
                         [P(it["source"]), P(it["confidence"], "cellm")], P(_short(it["evidence"], 360) or "-", "cellm" if not it["evidence"] else "cell")])
        story += [CondPageBreak(40 * mm), Spacer(1, 2 * mm), head, Spacer(1, 1.5 * mm),
                  table(rows, [9 * mm, 62 * mm, 32 * mm, CONTENT_W - 103 * mm], zebra=False, extra=extra), Spacer(1, 5 * mm)]

    # ---------------- 5. decision cards
    if data["cards"]:
        story += [PageBreak(), Paragraph(T("5. " + L["sec_cards"]), st["h1"])]
        h = L["cards_hdr"]
        rows = [[P(h[0], "th"), P(h[1], "th"), P(h[2], "thc"), P(h[3], "th"), P(h[4], "th")]]
        for c in data["cards"]:
            rows.append([[P(c["id"], "cellb"), P(c["state"], "cellm")], P(c["title"]), P(str(c["covers"]), "c"), P(c["current"] or "-"),
                         P(_short(c["chosen"], 200) or "-")])
        story.append(table(rows, [36 * mm, 50 * mm, 12 * mm, 26 * mm, CONTENT_W - 124 * mm]))
        n_sec = 6
    else:
        n_sec = 5

    # ---------------- 6. context and notes
    story += [CondPageBreak(70 * mm), Spacer(1, 6 * mm), Paragraph(T(f"{n_sec}. " + L["sec_context"]), st["h1"])]
    if data["context"]:
        h = L["ctx_hdr"]
        rows = [[P(h[0], "th"), P(h[1], "th")]] + [[P(k, "cellm"), P(v)] for k, v in data["context"]]
        story.append(table(rows, [52 * mm, CONTENT_W - 52 * mm]))
    story += [Spacer(1, 5 * mm), KeepTogether([P(L["disclaimer"], "note"), Spacer(1, 1.5 * mm),
                                               P(L["masked"] if data["masked"] else L["unmasked"], "note")])]

    _Doc(out, data, fonts).build(story)


def _legend_widths(texts, font, size):
    """Column widths for a row of [mark, text] pairs: each text gets its natural width, the slack is shared out, capped at the page."""
    natural = [pdfmetrics.stringWidth(t.replace("✗", "×"), font, size) + 6 for t in texts]
    slack = max(CONTENT_W - 13 * len(texts) - sum(natural), 0) / len(texts)
    out = []
    for n in natural:
        out += [13, n + slack]
    return out


def _short(s, n):
    s = (s or "").strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"
