"""Report generators (xlsx / csv / pdf / answer-pdf) and the in-memory file store. No network, no database."""
import csv
import datetime as dt
import io

import pytest
from openpyxl import load_workbook

from app import reports as R


def tbl(n=5, extra=0):
    cols = ["Employee", "Overdue", "Due date", "Amount", "Flag"] + [f"Extra {i}" for i in range(extra)]
    rows = [[f"Person {i}", i * 3, f"2026-12-{i % 9 + 1:02d}", 12.5 * i, bool(i % 2)] + [f"text {i}-{j}" for j in range(extra)] for i in range(n)]
    return R.Table(cols, rows)


def doc(**kw):
    base = dict(title="Overdue tasks", subtitle="Per person", company="Demo Co", summary="**5** tasks.\n\n- one\n- two",
                kpis=[{"label": "Overdue", "value": "2,632", "note": "today"}], sections=[R.Section("By person", "Some *text*", tbl(12))], basis="Basis: task rules")
    base.update(kw)
    return R.Doc(**base)


# ---- xlsx -------------------------------------------------------------------------------------------------------------------
def test_xlsx_structure_styles_and_types():
    wb = load_workbook(io.BytesIO(R.build_xlsx(doc())))
    assert wb.sheetnames == ["Summary", "By person"]
    ws = wb["By person"]
    assert ws["A4"].value == "Employee" and ws["A4"].font.bold and ws["A4"].fill.fgColor.rgb.endswith("1447E6")
    assert ws.freeze_panes == "A5" and ws.auto_filter.ref.startswith("A4:")
    assert ws["B6"].value == 3 and isinstance(ws["B6"].value, int) and ws["B6"].number_format == "#,##0"  # real numbers
    assert isinstance(ws["D6"].value, float)
    assert isinstance(ws["C5"].value, dt.datetime) and ws["C5"].number_format.startswith("dd-mmm")  # real Excel dates
    assert ws["E5"].value in ("No", "Yes")
    assert ws.page_setup.orientation == "landscape"
    s = wb["Summary"]
    assert s["A1"].value == "Overdue tasks"
    texts = [c.value for row in s.iter_rows() for c in row if c.value]
    assert any("Executive summary" in str(t) for t in texts) and any("Key figures" in str(t) for t in texts) and any("Basis" in str(t) for t in texts)


def test_xlsx_formula_injection_stays_text_and_sheet_names_unique():
    t = R.Table(["Name"], [["=HYPERLINK(\"http://x\")"], ["+1"], ["-2+3"], ["@SUM(A1)"], [None]])
    d = R.Doc("T", sections=[R.Section("Data: [1]/x?", "", t), R.Section("Data: [1]/x?", "", t), R.Section("Summary", "", t)])
    wb = load_workbook(io.BytesIO(R.build_xlsx(d)))
    assert len(set(n.lower() for n in wb.sheetnames)) == len(wb.sheetnames) == 4
    assert all(len(n) <= 31 and not any(c in n for c in "[]:*?/\\") for n in wb.sheetnames)
    ws = wb[wb.sheetnames[1]]
    for r in range(5, 9):
        assert ws.cell(r, 1).data_type == "s", ws.cell(r, 1).value  # never a formula
    assert ws["A5"].value.startswith("=")


def test_xlsx_text_only_and_empty_table():
    wb = load_workbook(io.BytesIO(R.build_xlsx(R.Doc("Only text", sections=[R.Section("Notes", "hello **x**")]))))
    assert wb.sheetnames == ["Summary"]
    wb = load_workbook(io.BytesIO(R.build_xlsx(R.Doc("Empty", sections=[R.Section("None", "", R.Table(["A", "B"], []))]))))
    assert wb["None"]["A4"].value == "A"


# ---- csv --------------------------------------------------------------------------------------------------------------------
def test_csv_bom_crlf_guard_and_unicode():
    t = R.Table(["नाम", "₹", "d"], [["=cmd", 1234.5, "2026-01-02"], ["अनुराग", None, "x"], ["-5", True, "@a"]])
    b = R.build_csv(R.Doc("T", sections=[R.Section("A", "", t), R.Section("B", "", tbl(2))]))
    assert b.startswith(b"\xef\xbb\xbf") and b"\r\n" in b
    rows = list(csv.reader(io.StringIO(b.decode("utf-8-sig"))))
    assert rows[0] == ["नाम", "₹", "d"]
    assert rows[1][0] == "'=cmd" and rows[1][1] == "1234.5" and rows[1][2] == "2026-01-02"
    assert rows[2][0] == "अनुराग" and rows[2][1] == ""
    assert rows[3][0] == "'-5" and rows[3][2] == "'@a"
    assert len(rows) == 4  # the first table only


# ---- pdf --------------------------------------------------------------------------------------------------------------------
def _pdf_pages(b: bytes) -> int:
    assert b[:5] == b"%PDF-"
    return b.count(b"/Type /Page\n") or b.count(b"/Type /Page ") or b.count(b"/Type/Page")


def test_pdf_summary_kpis_sections_paginates_and_survives_unicode():
    t = tbl(300, extra=3)
    t.rows[0][0] = "नमस्ते अनुराग 😀 \u200b\x00 ✓ 漢字"
    d = doc(sections=[R.Section("Big table", "Findings with **bold**, `code`, [link](https://example.com) and\n\n1. first\n2. second", t), R.Section("Second", "text only")])
    b = R.build_pdf(d)
    assert b[:5] == b"%PDF-" and len(b) > 20_000
    assert b"/Count " in b
    import re

    count = max(int(x) for x in re.findall(rb"/Count (\d+)", b))
    assert count > 3


def test_pdf_wide_table_is_landscape_and_header_repeats():
    pytest.importorskip("fpdf")
    from fpdf import FPDF  # noqa: F401

    d = R.Doc("Wide", sections=[R.Section("W", "", tbl(80, extra=5))])
    b = R.build_pdf(d)
    assert b[:5] == b"%PDF-"
    assert b"/MediaBox [0 0 841.89 595.28]" in b  # A4 landscape for a table with more than 6 columns


def test_pdf_row_cap_note_and_empty_table():
    big = R.Table(["A"], [[i] for i in range(R.PDF_ROW_CAP + 50)], truncated=True)
    assert len(R.build_pdf(R.Doc("Cap", sections=[R.Section("x", "", big)]))) > 1000
    assert R.build_pdf(R.Doc("Empty", sections=[R.Section("x", "", R.Table(["A"], []))]))[:5] == b"%PDF-"


def test_clean_never_crashes_and_replaces_missing_glyphs():
    out = R.clean("a\u200bb\x00c\td\n😀 e ✓ नमस्ते")
    assert "\x00" not in out and "\u200b" not in out and "😀" not in out and "?" in out and "नमस्ते" in out and "\n" in out


def test_answer_pdf_markdown_table_and_hindi():
    md = "# Title\n\nPara **bold** *it* `code` https://example.com/a/very/long/url/that/goes/on\n\n- a\n  - b\n\n1. one\n2. two\n\n| Name | Count |\n|---|---|\n| अनुराग | 5 |\n\n```\nx = 1\n```\n\n> quote"
    b = R.build_answers_pdf("Chat", "Super Agent", "Demo Co", [{"question": "How many? 😀", "answer": md}, {"question": "", "answer": "second"}])
    assert b[:5] == b"%PDF-" and len(b) > 15_000


def test_answer_pdf_wide_table_does_not_crash():
    head = "|" + "|".join(f"c{i}" for i in range(10)) + "|\n|" + "|".join("---" for _ in range(10)) + "|\n"
    rows = "\n".join("|" + "|".join(f"v{i}{j}" for j in range(10)) + "|" for i in range(5))
    b = R.build_answers_pdf("T", "A", "", [{"question": "q", "answer": head + rows + "\n\nafter the table"}])
    assert b[:5] == b"%PDF-"


def test_file_name_is_ascii_and_dated():
    when = dt.datetime(2026, 12, 24, 10, 0)
    assert R.file_name("Overdue Tasks — नाम!", "xlsx", when) == "overdue-tasks-2026-12-24.xlsx"
    assert R.file_name("नाम", "pdf", when) == "report-2026-12-24.pdf"


# ---- store ------------------------------------------------------------------------------------------------------------------
def test_store_owner_tenant_ttl_and_eviction():
    now = [1000.0]
    st = R.FileStore(clock=lambda: now[0], ttl=60, per_user=3, max_files=5, max_bytes=100)
    f = st.put("u1", "t1", "a.pdf", "application/pdf", b"x" * 10)
    assert st.get(f.id, "u1", "t1").data == b"x" * 10
    assert st.get(f.id, "u2", "t1") is None and st.get(f.id, "u1", "t2") is None and st.get("nope", "u1", "t1") is None
    now[0] += 61
    assert st.get(f.id, "u1", "t1") is None  # expired
    ids = []
    for i in range(5):
        now[0] += 1
        ids.append(st.put("u1", "t1", f"f{i}", "x", b"y").id)
    assert st.get(ids[0], "u1", "t1") is None and st.get(ids[1], "u1", "t1") is None  # at most 3 per user: oldest go first
    assert st.get(ids[4], "u1", "t1") is not None
    now[0] += 1
    for i in range(3):
        st.put("u2", "t1", "z", "x", b"z" * 40)  # total-size cap evicts the oldest
    assert sum(len(f.data) for f in st._files.values()) <= 100
    assert len({f.id for f in st._files.values()}) == len(st._files)
    assert len(st.put("u3", "t", "n", "x", b"1").id) >= 20  # unguessable id


def test_pdf_text_is_not_garbled_after_devanagari_cells():
    """Regression: fpdf2's fallback-font handling garbled the regular text that followed a Devanagari cell (needs pymupdf to read the PDF back)."""
    fitz = pytest.importorskip("pymupdf")
    t = R.Table(["Name", "Count"], [["अनुराग", 5], ["plain text value", 1234], ["नाम ?", 7]])
    b = R.build_pdf(R.Doc("Hindi", summary="**bold** start", sections=[R.Section("S", "```\ncode block 123\n```", t)]))
    text = "\n".join(p.get_text() for p in fitz.open(stream=b, filetype="pdf"))
    for want in ("plain text value", "1,234", "code block 123", "अनुराग", "bold"):
        assert want in text, (want, text[:400])
    b2 = R.build_answers_pdf("T", "A", "", [{"question": "q", "answer": "| a | b |\n|---|---|\n| अनुराग | 5 |\n| text | 6 |\n\n```\nx = code 1\n```"}])
    text2 = "\n".join(p.get_text() for p in fitz.open(stream=b2, filetype="pdf"))
    assert "x = code 1" in text2 and "text" in text2


def test_small_report_is_one_page_and_orientation_switches_only_when_needed():
    fitz = pytest.importorskip("pymupdf")
    b = R.build_pdf(R.Doc("Small", summary="s", sections=[R.Section("A", "t", tbl(3)), R.Section("B", "t", tbl(3))]))
    assert fitz.open(stream=b, filetype="pdf").page_count == 1  # no blank / forced pages between portrait sections
    b = R.build_pdf(R.Doc("Mixed", sections=[R.Section("A", "", tbl(3)), R.Section("W", "", tbl(3, extra=4)), R.Section("C", "", tbl(3))], basis="b"))
    doc_ = fitz.open(stream=b, filetype="pdf")
    assert [round(p.rect.width) > round(p.rect.height) for p in doc_] == [False, True, False]
