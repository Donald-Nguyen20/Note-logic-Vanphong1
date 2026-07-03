"""
Build Index - quet toan bo file PDF Logic Chart, xay dung SQLite index
anh xa ma dia chi tin hieu (5 chu so, VD '09454') -> trang PDF chua no,
o vai tro 'produced' (xuat hien cot To) hay 'consumed' (xuat hien cot From).

Dung lam nen tang cho tinh nang "click de nhay trang" trong main_app.py.

Chay doc lap (dung thu / debug):
    python build_index.py 123.pdf 123.index.db
"""
import os
import sys
import json
import sqlite3
import time

import fitz

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract  # noqa: E402
import cross_ref_index  # noqa: E402  (tai dung ham doc header LLL-SS)


def get_page_loop_sheet(page):
    """Lay ca Loop No va Sheet No tu header trang, VD '046-09' -> ('046','09').
    Tra ve (None, None) neu khong tim thay."""
    lines = cross_ref_index._get_text_lines_sorted(page)
    for line in lines[-25:]:
        m = cross_ref_index.LOOP_SHEET_RE.search(line)
        if m:
            return m.group(1), m.group(2)
    return None, None


def decode_sheet_code(code):
    """Giai ma 1 ma 5 chu so (VD '10736') thanh (loop, sheet) = ('107','36').
    Dung theo dung cong thuc chinh thuc trong Logic Tool manual (6F6S0341, muc 5.2.7):
    'Loop No. (upper 3 digits) + Sheet No. (lower 2 digits)'."""
    if len(code) != 5 or not code.isdigit():
        return None, None
    return code[:3], code[3:]


def create_schema(conn):
    conn.execute("DROP TABLE IF EXISTS signal_index")
    conn.execute("DROP TABLE IF EXISTS meta")
    conn.execute("DROP TABLE IF EXISTS page_headers")
    conn.execute("""
        CREATE TABLE signal_index (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL,
            page_index INTEGER NOT NULL,
            role TEXT NOT NULL,          -- 'produced' hoac 'consumed'
            line_name TEXT,
            row_lid TEXT,
            bbox TEXT,                   -- JSON [x0,y0,x1,y1] tren trang do, co the null
            loop_no TEXT
        )
    """)
    conn.execute("CREATE INDEX idx_code_role ON signal_index(code, role)")
    conn.execute("""
        CREATE TABLE page_headers (
            page_index INTEGER PRIMARY KEY,
            loop TEXT,
            sheet TEXT
        )
    """)
    conn.execute("CREATE INDEX idx_loop_sheet ON page_headers(loop, sheet)")
    conn.execute("""
        CREATE TABLE meta (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)
    conn.commit()


def build_index_for_pdf(pdf_path, db_path, progress_callback=None):
    """
    progress_callback(current_page, total_pages, num_indexed_rows) -> None
    Se duoc goi dinh ky trong luc chay, dung de cap nhat progress bar tren UI.
    Tra ve dict thong ke: {total_pages, ok_pages, skipped_pages, num_entries, elapsed_sec}
    """
    t0 = time.time()
    doc = fitz.open(pdf_path)
    total = len(doc)

    try:
        conn = sqlite3.connect(db_path)
        create_schema(conn)
    except sqlite3.OperationalError as e:
        return {
            "error": (
                f"Khong the ghi vao file index '{db_path}'.\n"
                f"File co the dang bi mo boi chuong trinh khac (DB Browser, antivirus quet, "
                f"hoac 1 cua so app khac dang chay). Dong cac chuong trinh do roi thu lai.\n"
                f"Chi tiet loi: {e}"
            )
        }

    ok_pages = 0
    skipped_pages = []
    num_entries = 0

    for i in range(total):
        page = doc[i]
        res = extract.process_page(page, i)
        if "error" in res:
            skipped_pages.append(i)
        else:
            ok_pages += 1
            loop, sheet = get_page_loop_sheet(page)
            loop_no = loop
            if loop is not None:
                conn.execute(
                    "INSERT OR REPLACE INTO page_headers (page_index, loop, sheet) VALUES (?, ?, ?)",
                    (i, loop, sheet),
                )
            for row in res["input_rows"]:
                codes = extract.numeric_codes(row.get("from", []))
                if not codes:
                    continue
                line_name = " / ".join(row.get("line_name", []))
                bbox = json.dumps(row.get("bbox")) if row.get("bbox") else None
                for code in codes:
                    conn.execute(
                        "INSERT INTO signal_index (code, page_index, role, line_name, row_lid, bbox, loop_no) "
                        "VALUES (?, ?, 'consumed', ?, ?, ?, ?)",
                        (code, i, line_name, row.get("lid", ""), bbox, loop_no),
                    )
                    num_entries += 1
            for row in res["output_rows"]:
                codes = extract.numeric_codes(row.get("to", []))
                if not codes:
                    continue
                line_name = " / ".join(row.get("line_name", []))
                bbox = json.dumps(row.get("bbox")) if row.get("bbox") else None
                for code in codes:
                    conn.execute(
                        "INSERT INTO signal_index (code, page_index, role, line_name, row_lid, bbox, loop_no) "
                        "VALUES (?, ?, 'produced', ?, ?, ?, ?)",
                        (code, i, line_name, row.get("lid", ""), bbox, loop_no),
                    )
                    num_entries += 1

        if progress_callback and (i % 20 == 0 or i == total - 1):
            progress_callback(i + 1, total, num_entries)

    conn.execute("INSERT OR REPLACE INTO meta VALUES ('pdf_path', ?)", (os.path.abspath(pdf_path),))
    conn.execute("INSERT OR REPLACE INTO meta VALUES ('built_at', ?)", (str(time.time()),))
    conn.execute("INSERT OR REPLACE INTO meta VALUES ('total_pages', ?)", (str(total),))
    conn.commit()
    conn.close()

    elapsed = time.time() - t0
    return {
        "total_pages": total,
        "ok_pages": ok_pages,
        "skipped_pages": skipped_pages,
        "num_entries": num_entries,
        "elapsed_sec": elapsed,
    }


def find_page_by_code(db_path, code):
    """
    Giai phap CHINH XAC (khong con mo ho) de tim trang tu 1 ma 5 chu so:
    giai ma truc tiep thanh Loop+Sheet (theo dung cong thuc chinh thuc cua Toshiba),
    roi tra bang page_headers -> luon ra DUNG 1 trang (hoac None neu khong map duoc).

    Day la thay the CHINH XAC HON cho lookup_code() kieu cu (von tim kiem toan van ban
    va bi hieu lam la "trung lap" - thuc ra ma nay la dia chi TRANG, khong phai dia chi
    diem tin hieu duy nhat, nen 1 trang dich hoan toan co the duoc nhieu trang khac cung
    tro toi, dieu do la BINH THUONG, khong phai loi du lieu).
    """
    loop, sheet = decode_sheet_code(code)
    if loop is None:
        return None
    conn = sqlite3.connect(db_path)
    cur = conn.execute(
        "SELECT page_index FROM page_headers WHERE loop=? AND sheet=?", (loop, sheet)
    )
    row = cur.fetchone()
    conn.close()
    return row[0] if row else None


def find_matching_row_on_page(db_path, page_index, line_name_hint):
    """Sau khi nhay toi 1 trang, tim dong Input co Line Name khop nhat voi dong nguon
    (de goi y highlight dung dong, vi 1 trang co the co nhieu dong)."""
    conn = sqlite3.connect(db_path)
    cur = conn.execute(
        "SELECT line_name, row_lid, bbox FROM signal_index WHERE page_index=? AND role='consumed'",
        (page_index,),
    )
    rows = cur.fetchall()
    conn.close()
    if not line_name_hint:
        return None
    hint = line_name_hint.strip().upper()
    for line_name, row_lid, bbox in rows:
        if line_name and line_name.strip().upper() == hint:
            return {"line_name": line_name, "row_lid": row_lid,
                    "bbox": json.loads(bbox) if bbox else None}
    return None
    """Tra cuu 1 ma tin hieu, tra ve list cac dict {page_index, line_name, row_lid, bbox, loop_no}."""
    conn = sqlite3.connect(db_path)
    cur = conn.execute(
        "SELECT page_index, line_name, row_lid, bbox, loop_no FROM signal_index WHERE code=? AND role=?",
        (code, role),
    )
    results = []
    for page_index, line_name, row_lid, bbox, loop_no in cur.fetchall():
        results.append({
            "page_index": page_index,
            "line_name": line_name,
            "row_lid": row_lid,
            "bbox": json.loads(bbox) if bbox else None,
            "loop_no": loop_no,
        })
    conn.close()
    return results


def producer_count(db_path, code):
    """Dem so trang KHAC NHAU cung claim la nguon san sinh (role='produced') cho 1 ma.
    >1 nghia la ma nay bi TRUNG LAP (khong dang tin cay tuyet doi) - dung de canh bao nguoi dung."""
    conn = sqlite3.connect(db_path)
    cur = conn.execute(
        "SELECT COUNT(DISTINCT page_index) FROM signal_index WHERE code=? AND role='produced'",
        (code,),
    )
    n = cur.fetchone()[0]
    conn.close()
    return n


if __name__ == "__main__":
    pdf_path = sys.argv[1] if len(sys.argv) > 1 else "123.pdf"
    db_path = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(pdf_path)[0] + ".index.db"

    def report(cur, total, n):
        print(f"  ... trang {cur}/{total}, da index {n} muc", end="\r")

    stats = build_index_for_pdf(pdf_path, db_path, progress_callback=report)
    print()
    print("HOAN TAT build index:")
    print(f"  Tong so trang       : {stats['total_pages']}")
    print(f"  Trang xu ly duoc    : {stats['ok_pages']}")
    print(f"  Trang bo qua        : {len(stats['skipped_pages'])} "
          f"(vd: {stats['skipped_pages'][:10]})")
    print(f"  Tong so muc index   : {stats['num_entries']}")
    print(f"  Thoi gian           : {stats['elapsed_sec']:.1f}s")
    print(f"  File index luu tai  : {db_path}")