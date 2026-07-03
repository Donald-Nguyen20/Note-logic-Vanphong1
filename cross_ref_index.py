"""
Cross Reference Index - trich xuat bang "Cross Reference List" chinh thuc cua Toshiba
(thuong nam o cuoi tai lieu, VD trang 2991-3011 trong UCS.pdf).

Bang nay anh xa: Line No (tag toan cuc, VD 'DY1026', 'FR2010') -> dia chi chinh xac
Loop No - Sheet No - Block No noi tag do duoc SAN SINH (define).

Day la nguon du lieu CHINH THUC (do Toshiba tao), do tin cay cao hon nhieu so voi
index tu dong xay o build_index.py (dua tren ma so 5 chu so hay bi trung ~91%).

Gioi han: chi bao phu ~700 tag dac biet (tien to DY/FR/ER/EA/FP/FV/PA/PI/RR/PQ/RA/DZ/RB/RI/PO),
khong bao phu toan bo lien ket Input/Output thong thuong trong Logic Chart.

Dung nhu 1 tinh nang TIM KIEM RIENG ("tra theo Global Tag"), doc lap voi co che
click-jump qua ma so 5 chu so.
"""
import os
import re
import sys
import sqlite3

import fitz

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

LINE_NO_RE = re.compile(r"^[A-Z]{2,3}\d{3,4}\s*$")
ADDR_RE = re.compile(r"^(\d{2,3})-(\d{1,3})-(\d{1,3})$")
# Loop-Sheet header thuong nam o cuoi trang, dang "245 -12   TEN SHEET IN HOA"
LOOP_SHEET_RE = re.compile(r"^(\d{2,3})\s-(\d{1,3})\s*$")


def find_cross_ref_page_range(doc):
    """Tim pham vi trang chua bang du lieu that cua 'Cross Reference List'
    (khac voi trang Muc Luc/ToC chi liet ke ten muc nay)."""
    start, end = None, None
    for i in range(len(doc)):
        text = doc[i].get_text()
        if "Cross Reference" in text and "Line No" in text and "Loop No" in text:
            if start is None:
                start = i
            end = i
    return start, end


def _get_text_lines_sorted(page):
    """Lay text theo dung thu tu hien thi tren trang (y roi x), khac voi
    get_text() mac dinh (thu tu ve/z-order, hay bi sai thu tu dong)."""
    td = page.get_text("dict")
    spans = []
    for block in td["blocks"]:
        if "lines" not in block:
            continue
        for line in block["lines"]:
            for span in line["spans"]:
                t = span["text"]
                if t.strip():
                    spans.append((round(span["bbox"][1], 1), round(span["bbox"][0], 1), t))
    # gom theo y (cung 1 dong), dung nguong 2pt
    spans.sort()
    lines = []
    cur_y, cur_parts = None, []
    for y, x, t in spans:
        if cur_y is None or abs(y - cur_y) > 2:
            if cur_parts:
                lines.append(" ".join(p for _, p in sorted(cur_parts)))
            cur_y, cur_parts = y, [(x, t)]
        else:
            cur_parts.append((x, t))
    if cur_parts:
        lines.append(" ".join(p for _, p in sorted(cur_parts)))
    return lines


def extract_cross_ref_entries(page):
    """Doc 1 trang Cross Reference List, tra ve list (line_no, loop, sheet, block)."""
    td = page.get_text("dict")
    spans = []
    for block in td["blocks"]:
        if "lines" not in block:
            continue
        for line in block["lines"]:
            for span in line["spans"]:
                t = span["text"]
                if t.strip():
                    spans.append((round(span["bbox"][0], 1), round(span["bbox"][1], 1), t.strip()))

    # cluster theo y (moi hang la 1 dong), sau do trong moi hang tim cap
    # (Line No) gan nhat voi (dia chi Loop-Sheet-Block) o cung y va gan ve x
    by_y = {}
    for x, y, t in spans:
        by_y.setdefault(y, []).append((x, t))

    entries = []
    for y, items in by_y.items():
        items.sort()
        # tach thanh cac cap (line_no, addr) theo thu tu xuat hien tren dong
        # vi co 2 khoi (trai/phai) tren cung 1 hang
        pending_line_no = None
        for x, t in items:
            if LINE_NO_RE.match(t):
                pending_line_no = t.strip()
            elif ADDR_RE.match(t):
                if pending_line_no:
                    m = ADDR_RE.match(t)
                    entries.append((pending_line_no, m.group(1), m.group(2), m.group(3)))
                    pending_line_no = None
    return entries


def build_page_header_index(doc, progress_callback=None):
    """Quet toan bo tai lieu, tra ve dict {'LLL-SS': page_index} tu header moi trang."""
    index = {}
    total = len(doc)
    for i in range(total):
        lines = _get_text_lines_sorted(doc[i])
        for line in lines[-25:]:
            m = LOOP_SHEET_RE.search(line)
            if m:
                key = f"{m.group(1)}-{m.group(2)}"
                index[key] = i
                break
        if progress_callback and (i % 50 == 0 or i == total - 1):
            progress_callback(i + 1, total)
    return index


def build_cross_ref_index(pdf_path, db_path, progress_callback=None):
    """
    Xay dung SQLite index rieng tu Cross Reference List:
      cross_ref_index(line_no, loop, sheet, block, page_index)
    progress_callback(stage:str, cur:int, total:int)
    """
    doc = fitz.open(pdf_path)

    if progress_callback:
        progress_callback("Dang tim trang Cross Reference List...", 0, 1)
    start, end = find_cross_ref_page_range(doc)
    if start is None:
        return {"error": "Khong tim thay trang 'Cross Reference List' trong file nay."}

    if progress_callback:
        progress_callback("Dang doc header tung trang (de map Loop-Sheet -> so trang)...", 0, len(doc))
    page_header_index = build_page_header_index(
        doc,
        progress_callback=(lambda cur, tot: progress_callback(
            "Dang doc header tung trang...", cur, tot)) if progress_callback else None
    )

    all_entries = []
    n_pages = end - start + 1
    for k, pg in enumerate(range(start, end + 1)):
        entries = extract_cross_ref_entries(doc[pg])
        all_entries.extend(entries)
        if progress_callback:
            progress_callback("Dang doc bang Cross Reference List...", k + 1, n_pages)

    if os.path.exists(db_path):
        os.remove(db_path)
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE cross_ref_index (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            line_no TEXT NOT NULL,
            loop TEXT, sheet TEXT, block TEXT,
            page_index INTEGER
        )
    """)
    conn.execute("CREATE INDEX idx_line_no ON cross_ref_index(line_no)")

    matched, unmatched = 0, 0
    for line_no, loop, sheet, block in all_entries:
        key = f"{loop}-{sheet}"
        page_index = page_header_index.get(key)
        if page_index is not None:
            matched += 1
        else:
            unmatched += 1
        conn.execute(
            "INSERT INTO cross_ref_index (line_no, loop, sheet, block, page_index) VALUES (?,?,?,?,?)",
            (line_no, loop, sheet, block, page_index),
        )
    conn.commit()
    conn.close()

    return {
        "total_entries": len(all_entries),
        "matched_page": matched,
        "unmatched_page": unmatched,
        "cross_ref_pages": (start, end),
    }


def lookup_line_no(db_path, line_no):
    """Tra 1 Line No (VD 'DY1026'), tra ve list ket qua (thuong chi 1)."""
    if not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(db_path)
    cur = conn.execute(
        "SELECT line_no, loop, sheet, block, page_index FROM cross_ref_index WHERE line_no LIKE ?",
        (f"%{line_no.strip()}%",),
    )
    results = [
        {"line_no": r[0], "loop": r[1], "sheet": r[2], "block": r[3], "page_index": r[4]}
        for r in cur.fetchall()
    ]
    conn.close()
    return results


if __name__ == "__main__":
    pdf_path = sys.argv[1] if len(sys.argv) > 1 else "UCS.pdf"
    db_path = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(pdf_path)[0] + ".crossref.db"

    def report(stage, cur, total):
        print(f"  {stage} ({cur}/{total})", end="\r")

    stats = build_cross_ref_index(pdf_path, db_path, progress_callback=report)
    print()
    if "error" in stats:
        print("LOI:", stats["error"])
    else:
        print("HOAN TAT build Cross Reference Index:")
        print(f"  Trang Cross Ref List : {stats['cross_ref_pages'][0]+1} -> {stats['cross_ref_pages'][1]+1}")
        print(f"  Tong so Line No      : {stats['total_entries']}")
        print(f"  Map duoc sang trang  : {stats['matched_page']}")
        print(f"  Khong map duoc       : {stats['unmatched_page']}")
        print(f"  File luu tai         : {db_path}")

        # test thu vai tag da biet
        for t in ["DY1026", "FR2010"]:
            r = lookup_line_no(db_path, t)
            print(f"  Test tra '{t}':", r)
