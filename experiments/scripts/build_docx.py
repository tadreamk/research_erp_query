#!/usr/bin/env python3
"""Build the manuscript and the supplementary material as .docx (plan/261216_manuscript_plan.md).

Follows docs/experiments/writing/guidelines/Template.docx (JABI) and its submission guideline:
- A4 paper, 1-inch margins, Times New Roman;
- title 16 pt bold; author names 12 pt bold; affiliations, abstract, keywords and body 10 pt;
- main headings 12 pt bold, subheadings 12 pt italic, captions 10 pt;
- table captions above the table, figure captions below the figure;
- as in the template, the title block is one column and the body two columns. Tables and figures
  span the full width.

Steps:
1. Join the Markdown files.
2. Convert with pandoc, using a reference document restyled to the rules above.
3. Post-process word/document.xml to set the column sections and full-width tables.

The supplementary document is one column.

Usage (from the repo root):
    python docs/experiments/scripts/build_docx.py
Output: docs/experiments/writing/docx/ERP-Query_manuscript.docx and ERP-Query_supplementary.docx,\nplus a PDF copy of each (LibreOffice).
"""

import pathlib
import math
import re
import shutil
import subprocess
import tempfile
import zipfile

REPO = pathlib.Path(__file__).resolve().parents[3]
MD = REPO / "docs" / "experiments" / "writing" / "markdown"
OUT = REPO / "docs" / "experiments" / "writing" / "docx"
FIG = REPO / "figures"

MAIN = ["01_introduction.md", "02_literature_review.md", "03_benchmark.md", "04_methodology.md",
        "05_results.md", "06_conclusions.md", "07_declarations.md", "08_references.md"]
SUPP = ["S1_related_work.md", "S2_database_and_organisation.md", "S3_permission_model.md",
        "S4_ground_truth_and_validation.md", "S5_quality_audits.md", "S6_retrieval.md",
        "S7_prompt_optimisation.md", "S8_execution_and_grading.md", "S9_detailed_results.md"]

TNR = '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="Times New Roman" w:cs="Times New Roman"/>'


def para_style(sid, name, size, bold=False, italic=False, align=None, before=0, after=0,
               indent=None, keep_next=False, based="Normal", line=None):
    ppr = f'<w:spacing w:before="{before}" w:after="{after}"' + (f' w:line="{line}" w:lineRule="auto"' if line else "") + "/>"
    if indent:
        ppr += f'<w:ind {indent}/>'
    if align:
        ppr += f'<w:jc w:val="{align}"/>'
    if keep_next:
        ppr = '<w:keepNext/>' + ppr
    rpr = TNR + ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "") + \
        f'<w:color w:val="000000"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
    return (f'<w:style w:type="paragraph" w:customStyle="1" w:styleId="{sid}"><w:name w:val="{name}"/>'
            + (f'<w:basedOn w:val="{based}"/>' if based else "") + f'<w:qFormat/><w:pPr>{ppr}</w:pPr><w:rPr>{rpr}</w:rPr></w:style>')


STYLES = [
    para_style("Normal", "Normal", 20, align="both", line=240, based=None),
    para_style("BodyText", "Body Text", 20, align="both", after=60, indent='w:firstLine="284"'),
    para_style("FirstParagraph", "First Paragraph", 20, align="both", after=60, based="BodyText", indent='w:firstLine="0"'),
    para_style("Compact", "Compact", 20, align="both", after=20, based="BodyText", indent='w:firstLine="0"'),
    para_style("Title", "Title", 32, bold=True, align="center", after=240, keep_next=True),
    para_style("Heading1", "Heading 1", 24, bold=True, before=240, after=120, keep_next=True),
    para_style("Heading2", "Heading 2", 24, italic=True, before=180, after=80, keep_next=True),
    para_style("Heading3", "Heading 3", 20, bold=True, italic=True, before=120, after=60, keep_next=True),
    para_style("BlockText", "Block Text", 18, align="both", before=60, after=60, indent='w:left="284" w:right="284"'),
    para_style("Authors", "Authors", 24, bold=True, align="center", after=80),
    para_style("Affiliation", "Affiliation", 20, align="center", after=0),
    para_style("AbstractHeading", "AbstractHeading", 24, bold=True, before=240, after=80, keep_next=True),
    para_style("AbstractText", "AbstractText", 20, align="both", after=120),
    para_style("KeywordsText", "KeywordsText", 20, align="both", after=240),
    para_style("Reference", "Reference", 18, align="left", after=60, indent='w:left="284" w:hanging="284"'),
    para_style("TableText", "TableText", 16, align="left", after=0, line=220),
]
VERBATIM = ('<w:style w:type="character" w:customStyle="1" w:styleId="VerbatimChar"><w:name w:val="Verbatim Char"/>'
            '<w:rPr><w:rFonts w:ascii="Courier New" w:hAnsi="Courier New"/><w:sz w:val="17"/></w:rPr></w:style>')
TABLE = ('<w:style w:type="table" w:default="1" w:styleId="Table"><w:name w:val="Table"/><w:basedOn w:val="TableNormal"/>'
         '<w:qFormat/><w:pPr><w:spacing w:before="0" w:after="0"/><w:jc w:val="left"/></w:pPr>'
         f'<w:rPr>{TNR}<w:sz w:val="16"/><w:szCs w:val="16"/></w:rPr>'
         '<w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblBorders><w:top w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
         '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="000000"/></w:tblBorders>'
         '<w:tblCellMar><w:top w:w="20" w:type="dxa"/><w:left w:w="70" w:type="dxa"/><w:bottom w:w="20" w:type="dxa"/>'
         '<w:right w:w="70" w:type="dxa"/></w:tblCellMar></w:tblPr>'
         '<w:tblStylePr w:type="firstRow"><w:rPr><w:b/></w:rPr><w:tcPr><w:tcBorders>'
         '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/></w:tcBorders><w:vAlign w:val="bottom"/></w:tcPr>'
         '</w:tblStylePr></w:style>')


def reference_doc(path):
    """pandoc's default reference document with the template's styles."""
    subprocess.run(["pandoc", "-o", str(path), "--print-default-data-file", "reference.docx"], check=True)
    tmp = path.with_suffix(".dir")
    with zipfile.ZipFile(path) as z:
        z.extractall(tmp)
    st = (tmp / "word" / "styles.xml").read_text()
    st = re.sub(r'<w:rFonts w:asciiTheme="minorHAnsi"[^>]*/>', TNR, st, count=1)
    st = st.replace('<w:sz w:val="24" />\n        <w:szCs w:val="24" />', '<w:sz w:val="20" /><w:szCs w:val="20" />', 1)
    new = STYLES + [VERBATIM, TABLE]
    for s in new:
        sid = re.search(r'w:styleId="([^"]+)"', s).group(1)
        st = re.sub(rf'<w:style [^>]*w:styleId="{sid}"[^>]*>.*?</w:style>', "", st, flags=re.S)
    st = st.replace("</w:styles>", "".join(new) + "</w:styles>")
    (tmp / "word" / "styles.xml").write_text(st)
    path.unlink()
    shutil.make_archive(str(path.with_suffix("")), "zip", tmp)
    path.with_suffix(".zip").rename(path)
    shutil.rmtree(tmp)


LIST = re.compile(r"^\s*(?:[-*]|\d+\.) ")


def blank_before_lists(text):
    """Pandoc needs a blank line between a paragraph and a list that follows it."""
    out = []
    for line in text.split("\n"):
        prev = out[-1] if out else ""
        if LIST.match(line) and prev.strip() and not LIST.match(prev) and not prev.startswith(" ") and not prev.startswith("|"):
            out.append("")
        out.append(line)
    return "\n".join(out)


def size_columns(text):
    """Pipe tables: set the dashes of the separator row in proportion to each column's longest cell,
    so pandoc gives wide columns more room (it splits the width by dash count)."""
    lines, out, i = text.split("\n"), [], 0
    while i < len(lines):
        if lines[i].startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[i + 1]):
            j = i
            while j < len(lines) and lines[j].startswith("|"):
                j += 1
            block = lines[i:j]
            cells = [[c.strip() for c in row.strip().strip("|").split("|")] for row in block]
            ncol = len(cells[0])
            rows = [r for k, r in enumerate(cells) if k != 1]
            plain = lambda s: re.sub(r"[*`]", "", s)
            width = []
            for c in range(ncol):
                col = [plain(r[c]) if c < len(r) else "" for r in rows]
                longest_word = max((len(w) for s in col for w in s.split()), default=1)
                width.append(max(9, longest_word + 4, min(28, max(len(s) for s in col))))
            # pandoc uses the dash proportions only when the separator row is longer than its
            # --columns (72); scale short tables up so their proportions are kept as well
            total = sum(width) + ncol + 1
            if total <= 80:
                width = [math.ceil(w * 81 / total) for w in width]
            seps = cells[1]
            new = []
            for c in range(ncol):
                s = seps[c] if c < len(seps) else "---"
                new.append((":" if s.startswith(":") else "") + "-" * width[c] + (":" if s.endswith(":") and len(s) > 1 else ""))
            out += [block[0], "|" + "|".join(new) + "|"] + block[2:]
            i = j
        else:
            out.append(lines[i])
            i += 1
    return "\n".join(out)


def clean(text):
    """Drop navigation links; make figure paths absolute and full width; separate lists."""
    text = re.sub(r"^\[← [^\]]*\]\([^)]*\)\n", "", text, flags=re.M)
    text = blank_before_lists(text)
    text = size_columns(text)
    text = re.sub(r"!\[([^\]]*)\]\((?:\.\./)+figures/([^)]+)\)", lambda m: f"![]({FIG / m.group(2)}){{width=100%}}", text)
    return text


def front_matter():
    t = (MD / "00_front_matter.md").read_text()
    title = re.search(r"^# (.+)$", t, re.M).group(1)
    authors = re.search(r"^\*\*(Huu-Thanh.+)\*\*$", t, re.M).group(1).replace("\\*", "*")
    affs = [l.replace("\\*", "*") for l in re.findall(r"^(\\\*.+)$", t, re.M)]
    abstract = t.split("### Abstract")[1].split("### Keywords")[0].strip()
    keywords = t.split("### Keywords")[1].strip()
    div = lambda style, body: f'::: {{custom-style="{style}"}}\n{body}\n:::\n'
    parts = [f"# {title}\n", div("Authors", authors.replace("*", r"\*"))]
    parts += [div("Affiliation", a.replace("*", r"\*")) for a in affs]
    parts += [div("AbstractHeading", "Abstract"), div("AbstractText", abstract),
              div("AbstractHeading", "Keywords"), div("KeywordsText", keywords)]
    return "\n".join(parts)


def first_page_footer():
    """The corresponding-author block for the first-page footer, as in the template (footer2.xml):
    read from the HTML comment in 00_front_matter.md, one footer line per comment line."""
    t = (MD / "00_front_matter.md").read_text()
    block = re.search(r"<!-- First-page footer[^\n]*\n(.*?)-->", t, re.S).group(1)
    return [line.strip() for line in block.strip().splitlines() if line.strip()]


def references(text):
    """Each reference in the Reference style (hanging indent)."""
    head, body = text.split("## References", 1)
    entries = [e.strip() for e in body.strip().split("\n\n") if e.strip()]
    return head + "## References\n\n" + "\n".join(f'::: {{custom-style="Reference"}}\n{e}\n:::\n' for e in entries)


# --- section layout --------------------------------------------------------------------------

MARGINS = '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/>'
PORTRAIT = '<w:pgSz w:w="11906" w:h="16838"/>'
LANDSCAPE = '<w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>'
FOOTER_RID = "rIdPageFooter"
FOOTER = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
          '<w:p><w:pPr><w:jc w:val="center"/></w:pPr>'
          f'<w:r><w:rPr>{TNR}<w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="begin"/></w:r>'
          f'<w:r><w:rPr>{TNR}<w:sz w:val="16"/></w:rPr><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
          f'<w:r><w:rPr>{TNR}<w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="separate"/></w:r>'
          f'<w:r><w:rPr>{TNR}<w:sz w:val="16"/></w:rPr><w:t>1</w:t></w:r>'
          f'<w:r><w:rPr>{TNR}<w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="end"/></w:r></w:p></w:ftr>')


def sect(cols, continuous=True, landscape=False, first_footer=False):
    """Section properties for the section that ends here (centred page number in the footer;
    with first_footer, the first page of the section carries the corresponding-author footer)."""
    typ = '<w:type w:val="continuous"/>' if continuous else ""
    size = LANDSCAPE if landscape else PORTRAIT
    first = f'<w:footerReference w:type="first" r:id="{FIRST_FOOTER_RID}"/>' if first_footer else ""
    title_pg = "<w:titlePg/>" if first_footer else ""
    return (f'<w:sectPr><w:footerReference w:type="default" r:id="{FOOTER_RID}"/>{first}{typ}{size}{MARGINS}'
            f'<w:cols w:num="{cols}" w:space="425"/>{title_pg}</w:sectPr>')


def add_footer(tmp):
    """Add word/footer1.xml with a centred PAGE field, its relationship and content type."""
    (tmp / "word" / "footer_page.xml").write_text(FOOTER)
    rels = tmp / "word" / "_rels" / "document.xml.rels"
    r = rels.read_text()
    if FOOTER_RID not in r:
        r = r.replace("</Relationships>", f'<Relationship Id="{FOOTER_RID}" '
                      'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" '
                      'Target="footer_page.xml"/></Relationships>')
        rels.write_text(r)
    ct = tmp / "[Content_Types].xml"
    c = ct.read_text()
    if "/word/footer_page.xml" not in c:
        c = c.replace("</Types>", '<Override PartName="/word/footer_page.xml" '
                      'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/></Types>')
        ct.write_text(c)


FIRST_FOOTER_RID = "rIdFirstPageFooter"
# Narrow tables that stay inside one column of the two-column body (matched on caption text);
# all other captioned tables span the full page width.
COLUMN_WIDTH = (11906 - 2 * 1440 - 425) // 2   # twips: A4 text width minus the gap, halved
IN_COLUMN_TABLES = ["Test accuracy (%) of the baseline and SQUIRE",
                    "Test accuracy (%) by outcome and visibility condition"]


def add_first_footer(tmp, lines):
    """First-page footer with the corresponding-author block (8 pt, justified), as in the template."""
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    paras = "".join(f'<w:p><w:pPr><w:spacing w:before="0" w:after="0"/><w:jc w:val="both"/></w:pPr>'
                    f'<w:r><w:rPr>{TNR}<w:sz w:val="16"/></w:rPr><w:t xml:space="preserve">{esc(l)}</w:t></w:r></w:p>'
                    for l in lines)
    (tmp / "word" / "footer_first.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:p><w:pPr><w:pBdr><w:top w:val="single" w:sz="4" w:space="1" w:color="000000"/></w:pBdr>'
        '<w:spacing w:before="0" w:after="0"/></w:pPr></w:p>' + paras + '</w:ftr>')
    rels = tmp / "word" / "_rels" / "document.xml.rels"
    r = rels.read_text()
    if FIRST_FOOTER_RID not in r:
        rels.write_text(r.replace("</Relationships>", f'<Relationship Id="{FIRST_FOOTER_RID}" '
                        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" '
                        'Target="footer_first.xml"/></Relationships>'))
    ct = tmp / "[Content_Types].xml"
    c = ct.read_text()
    if "/word/footer_first.xml" not in c:
        ct.write_text(c.replace("</Types>", '<Override PartName="/word/footer_first.xml" '
                      'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/></Types>'))


def table_floats(els, caption=r"Table S?\d+\."):
    """[caption, table(s), (note)] runs, as (first, last) element indices."""
    floats, k = [], 0
    while k < len(els):
        kind, x = els[k]
        t = text_of(x) if kind == "p" else ""
        if kind == "p" and re.match(caption, t) and k + 1 < len(els) and els[k + 1][0] == "tbl":
            end = k + 1
            while end + 1 < len(els):
                nk, nx = els[end + 1]
                nt = text_of(nx) if nk == "p" else ""
                if nk == "tbl" or nt.startswith("Note:"):
                    end += 1
                elif nk == "p" and not nt.strip() and end + 2 < len(els) and els[end + 2][0] == "tbl":
                    end += 1
                else:
                    break
            floats.append((k, end))
            k = end + 1
            continue
        k += 1
    return floats


def top_level(body):
    """Split the inside of <w:body> into top-level elements (paragraphs, tables, final sectPr)."""
    out, i, n = [], 0, len(body)
    tok = re.compile(r"<w:p(?:\s[^>]*)?/>|<w:p[ >]|</w:p>|<w:tbl>|</w:tbl>|<w:sectPr[ >]|</w:sectPr>|<w:bookmarkStart[^>]*/>|<w:bookmarkEnd[^>]*/>")
    depth, start, kind = 0, None, None
    for m in tok.finditer(body):
        s = m.group(0)
        if depth == 0:
            if s.startswith("<w:bookmark"):
                out.append(("other", s))
                continue
            if s.startswith("<w:p") and s.endswith("/>"):     # empty paragraph, e.g. <w:p />
                out.append(("p", s))
                continue
            start, kind = m.start(), {"<w:p": "p", "<w:t": "tbl", "<w:s": "sect"}[s[:4]]
            depth = 1
            continue
        if kind == "p" and s.startswith("<w:p") and not s.startswith("</") and not s.endswith("/>"):
            depth += 1
        elif kind == "p" and s == "</w:p>":
            depth -= 1
        elif kind == "tbl" and s == "<w:tbl>":
            depth += 1
        elif kind == "tbl" and s == "</w:tbl>":
            depth -= 1
        elif kind == "sect" and s == "</w:sectPr>":
            depth -= 1
        if depth == 0:
            out.append((kind, body[start:m.end()]))
    return out


def text_of(xml):
    return "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", xml))


def add_ppr(p, keep_next=False, spacing=""):
    """Add keepNext / spacing to a paragraph, in the schema order (after pStyle)."""
    extra = ("<w:keepNext/>" if keep_next else "") + spacing
    if not extra:
        return p
    if "<w:pPr>" not in p:
        return re.sub(r"(<w:p(?: [^>]*)?>)", lambda m: m.group(1) + f"<w:pPr>{extra}</w:pPr>", p, count=1)
    m = re.search(r"<w:pPr>(<w:pStyle [^>]*/>)?", p)
    return p[:m.end()] + extra + p[m.end():]


def with_sect(p, sectpr):
    """Put a section break at the end of paragraph p."""
    if "<w:pPr>" in p:
        return p.replace("</w:pPr>", sectpr + "</w:pPr>", 1)
    return re.sub(r"(<w:p(?: [^>]*)?>)", r"\1<w:pPr>" + sectpr.replace("\\", "\\\\") + "</w:pPr>", p, count=1)


def layout(docx, two_column, first_footer_lines=None):
    tmp = pathlib.Path(tempfile.mkdtemp())
    with zipfile.ZipFile(docx) as z:
        z.extractall(tmp)
    sp = tmp / "word" / "styles.xml"
    seen, styles = set(), sp.read_text()

    def keep_first(m):
        sid = re.search(r'w:styleId="([^"]+)"', m.group(0)).group(1)
        if sid in seen:
            return ""
        seen.add(sid)
        return m.group(0)
    sp.write_text(re.sub(r"<w:style [^>]*>.*?</w:style>", keep_first, styles, flags=re.S))
    ct = tmp / "[Content_Types].xml"
    c = ct.read_text()
    if 'Extension="png"' not in c:
        ct.write_text(re.sub(r"(<Types[^>]*>)", r'\1<Default Extension="png" ContentType="image/png"/>', c, count=1))
    add_footer(tmp)
    if first_footer_lines:
        add_first_footer(tmp, first_footer_lines)
    path = tmp / "word" / "document.xml"
    xml = path.read_text()
    head, body = xml.split("<w:body>", 1)
    body, tail = body.rsplit("</w:body>", 1)
    els = [e for e in top_level(body) if e[0] != "sect"]
    assert text_of("".join(x for _, x in els)) == text_of(body), "layout: text lost while splitting the body"

    # full-width tables; captions keep with their table / figure
    for k, (kind, x) in enumerate(els):
        if kind == "tbl":
            x = re.sub(r"<w:tblW [^>]*/>", '<w:tblW w:type="pct" w:w="5000"/>', x)
            # 8-pt table text: pandoc's cell paragraphs use Compact (body size), which would
            # override the table style's font size
            x = re.sub(r'<w:pStyle w:val="(Compact|BodyText|FirstParagraph)"\s*/>', '<w:pStyle w:val="TableText"/>', x)
            caption = text_of(els[k - 1][1]) if k and els[k - 1][0] == "p" else ""
            if two_column and any(c in caption for c in IN_COLUMN_TABLES):
                # in-column table: scale pandoc's page-width column grid to one column's width
                grid = [int(w) for w in re.findall(r'<w:gridCol w:w="(\d+)"', x)]
                scale = COLUMN_WIDTH / sum(grid)
                widths = iter([round(w * scale) for w in grid])
                x = re.sub(r'<w:gridCol w:w="\d+"', lambda m: f'<w:gridCol w:w="{next(widths)}"', x)
                x = x.replace('<w:tblW w:type="pct" w:w="5000"/>', f'<w:tblW w:type="dxa" w:w="{COLUMN_WIDTH}"/>')
            els[k] = (kind, x)
        elif kind == "p" and re.match(r"(Table S?\d+\.|Figure S?\d+\.)", text_of(x)):
            els[k] = (kind, add_ppr(x, keep_next=text_of(x).startswith("Table"), spacing='<w:spacing w:before="120" w:after="60"/>'))
        elif kind == "p" and "<w:drawing>" in x:
            els[k] = (kind, add_ppr(x, keep_next=True))

    if two_column:
        # floats: [Table caption, table, (note)] and [figure paragraph, figure caption]
        floats = []
        k = 0
        while k < len(els):
            kind, x = els[k]
            t = text_of(x) if kind == "p" else ""
            if (kind == "p" and re.match(r"Table \d+\.", t) and k + 1 < len(els) and els[k + 1][0] == "tbl"
                    and not any(c in t for c in IN_COLUMN_TABLES)):
                end = k + 1
                while end + 1 < len(els):
                    nk, nx = els[end + 1]
                    nt = text_of(nx) if nk == "p" else ""
                    if nk == "tbl" or nt.startswith("Note:") or nt.startswith("*Note:"):
                        end += 1
                    elif nk == "p" and not nt.strip() and end + 2 < len(els) and els[end + 2][0] == "tbl":
                        end += 1      # an empty paragraph between two tables of the same float
                    else:
                        break
                floats.append((k, end))
                k = end + 1
                continue
            if kind == "p" and "<w:drawing>" in x and k + 1 < len(els) and text_of(els[k + 1][1]).startswith("Figure"):
                floats.append((k, k + 1))
                k += 2
                continue
            k += 1
        # the title block ends at the keywords paragraph
        kw = next(i for i, (kind, x) in enumerate(els) if kind == "p" and 'w:val="KeywordsText"' in x)
        breaks = {kw: sect(1, continuous=False, first_footer=bool(first_footer_lines))}
        prev_end = None
        for a, b in floats:
            if a - 1 != prev_end:             # consecutive floats share one full-width section
                breaks[a - 1] = sect(2)       # the two-column text before the float ends here
            breaks[b] = sect(1)               # the full-width float ends here
            prev_end = b
        new = []
        for i, (kind, x) in enumerate(els):
            if i in breaks:
                if kind == "p":
                    new.append(with_sect(x, breaks[i]))
                else:
                    new += [x, f"<w:p><w:pPr>{breaks[i]}</w:pPr></w:p>"]
            else:
                new.append(x)
        final = sect(2)
    else:
        # wide tables (9+ columns) go on landscape pages; adjacent wide tables share one run
        wide = [(a, b) for a, b in table_floats(els)
                if max(len(re.findall(r"<w:gridCol ", els[i][1])) for i in range(a, b + 1) if els[i][0] == "tbl") >= 9]
        runs = []
        for a, b in wide:
            if runs and a <= runs[-1][1] + 1:
                runs[-1] = (runs[-1][0], b)
            else:
                runs.append((a, b))
        breaks, after_landscape = {}, False
        first = True
        for a, b in runs:
            # portrait text before the run: starts on a new page if it follows a landscape run
            breaks[a - 1] = sect(1, continuous=not (first or after_landscape))
            breaks[b] = sect(1, continuous=False, landscape=True)
            first, after_landscape = False, True
        new = []
        for i, (kind, x) in enumerate(els):
            if i in breaks:
                new += [with_sect(x, breaks[i])] if kind == "p" else [x, f"<w:p><w:pPr>{breaks[i]}</w:pPr></w:p>"]
            else:
                new.append(x)
        final = sect(1, continuous=not (first or after_landscape))
    path.write_text(head + "<w:body>" + "".join(new) + final + "</w:body>" + tail)
    docx.unlink()
    shutil.make_archive(str(docx.with_suffix("")), "zip", tmp)
    docx.with_suffix(".zip").rename(docx)
    shutil.rmtree(tmp)


def build(name, md_text, two_column, ref, first_footer_lines=None):
    src = OUT / f"{name}.md"
    src.write_text(md_text)
    out = OUT / f"{name}.docx"
    subprocess.run(["pandoc", str(src), "-f", "markdown-implicit_figures+pipe_tables", "-t", "docx",
                    "--shift-heading-level-by=-1", f"--reference-doc={ref}", "-o", str(out)], check=True)
    layout(out, two_column, first_footer_lines)
    src.unlink()
    print(f"wrote {out.relative_to(REPO)}")


def to_pdf(names):
    """PDF copies of the built .docx files, via LibreOffice (headless)."""
    docs = [str(OUT / f"{n}.docx") for n in names]
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(OUT), *docs],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for n in names:
        print(f"wrote {(OUT / f'{n}.pdf').relative_to(REPO)}")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ref = OUT / "_reference.docx"
    reference_doc(ref)
    main_md = front_matter() + "\n\n" + "\n\n".join(
        references(clean((MD / f).read_text())) if f == "08_references.md" else clean((MD / f).read_text())
        for f in MAIN)
    build("ERP-Query_manuscript", main_md, True, ref, first_page_footer())
    idx = clean((MD / "supplementary" / "00_supplementary_index.md").read_text())
    idx = idx.replace("# Supplementary Material", "# Supplementary Material", 1)
    supp_md = idx + "\n\n" + "\n\n".join(clean((MD / "supplementary" / f).read_text()) for f in SUPP)
    build("ERP-Query_supplementary", supp_md, False, ref)
    ref.unlink()
    to_pdf(["ERP-Query_manuscript", "ERP-Query_supplementary"])


if __name__ == "__main__":
    main()
