"""
Signal Graph (Giai doan 1) - dung do thi tin hieu XUYEN TRANG cho UCS Logic Reader.

Khac voi tinh nang "nhay trang" (1 hop, 2 dau moi), module nay xay san mot do thi
day du: chon 1 tin hieu -> BFS 2 chieu (upstream = nguon nuoi no, downstream = no
nuoi ai) tren toan bo file, ke ca node he ngoai (VP1/UCS/tai lieu khac) va cac
diem ra macro.

Mo hinh du lieu (Phase 1):
  - NODE tin hieu  = (page_index, line_name). Neu 1 ten xuat hien vua o Input vua o
    Output cung 1 trang => GOM lam 1 node (tin hieu di xuyen qua trang = pass-through).
  - NODE terminal  = he ngoai / trang ngoai file / tag macro, khong di tiep duoc.
  - CANH (edge)    = suy ra tu cot From/To:
       * From code 5 so -> giai ma Loop+Sheet -> trang nguon  => canh (nguon -> node)
       * To   code 5 so -> giai ma Loop+Sheet -> trang dich   => canh (node -> dich)
       * token khong phai 5 so (VP1, UCS, 7M6S2591, ten macro) => canh toi terminal he ngoai
    Do tin cay:
       'high' = giai ma ra trang co trong file VA khop dung ten tin hieu tren trang do
       'med'  = ra dung trang nhung khong khop duoc ten (noi toi node terminal cua trang)
       'ext'  = tro ra ngoai file / he ngoai (terminal)

Han che Phase 1 (co y, minh bach): quan he NOI TRANG qua tung gate/junction CHUA duoc
truy vet (do phai doc net ve vector) - se lam o Phase 2. Vi vay 1 chuoi doi hoi buoc
"doi ten tin hieu ngay trong trang" (qua gate) se bi dut tai trang do.

Chay doc lap (kiem thu):
    python signal_graph.py 123.pdf 123.graph.db
"""
from __future__ import annotations

import os
import re
import sys
import json
import sqlite3
import time
from typing import Dict, List, Optional, Set, Tuple

import fitz

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract  # noqa: E402
import build_index  # noqa: E402  (tai dung get_page_loop_sheet)

NUM5_RE = re.compile(r"^\d{5}$")
SEQ_LABEL_RE = re.compile(r"^-?\s*\d+$")  # line_name kieu "- 00403" (khong co y nghia ten)

# Cac marker he thong hay dinh kem trong cot line_name/to, khong phai ten tin hieu that.
SYSTEM_MARKERS = {"UCS", "VP1", "VP2", "DCS", "MFT"}


# ----------------------------- Helpers -----------------------------

def _norm_addr(loop: Optional[str], sheet: Optional[str]) -> Optional[Tuple[str, str]]:
    """Chuan hoa (loop, sheet) ve dang (3 chu so, 2 chu so) de so khop nhat quan."""
    if loop is None or sheet is None:
        return None
    try:
        return (f"{int(loop):03d}", f"{int(sheet):02d}")
    except ValueError:
        return (loop.strip(), sheet.strip())


def _decode_addr(code: str) -> Optional[Tuple[str, str]]:
    """Ma 5 so -> (loop 3 so, sheet 2 so). Theo cong thuc chinh thuc Toshiba."""
    if not NUM5_RE.match(code):
        return None
    return (code[:3], code[3:])


def row_label(row: dict) -> str:
    """Rut ten hien thi cho 1 dong Input/Output.
    - Bo cac marker he thong (UCS/VP1...).
    - Neu ten chi la so thu tu ('- 00403') thi dung lid thay the.
    """
    parts = [p.strip() for p in row.get("line_name", []) if p.strip() not in SYSTEM_MARKERS]
    label = " ".join(p for p in parts if p).strip()
    lid = str(row.get("lid", "")).strip()
    if not label or SEQ_LABEL_RE.match(label):
        if lid and lid.upper() != "LID":
            return lid
    return label


def _is_header_row(row: dict) -> bool:
    """Dong tieu de bang ('LID / Line Name / From / To') - bo qua."""
    lid = str(row.get("lid", "")).strip().upper()
    if lid == "LID":
        return True
    names = [p.strip() for p in row.get("line_name", [])]
    return names == ["Line Name"]


# ----------------------------- Schema -----------------------------

def create_schema(conn: sqlite3.Connection) -> None:
    conn.execute("DROP TABLE IF EXISTS nodes")
    conn.execute("DROP TABLE IF EXISTS edges")
    conn.execute("DROP TABLE IF EXISTS meta")
    conn.execute("""
        CREATE TABLE nodes (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            kind       TEXT NOT NULL,      -- 'signal' | 'external' | 'offpage' | 'page'
            label      TEXT NOT NULL,
            page_index INTEGER,            -- signal: trang; page: trang dich; else NULL
            sides      TEXT,               -- signal: 'in'/'out'/'in,out'
            lid        TEXT,
            bbox       TEXT,               -- JSON [x0,y0,x1,y1] tren trang (neu co)
            loop       TEXT,
            sheet      TEXT
        )
    """)
    conn.execute("CREATE INDEX idx_nodes_label ON nodes(label)")
    conn.execute("CREATE INDEX idx_nodes_page ON nodes(page_index)")
    conn.execute("""
        CREATE TABLE edges (
            src        INTEGER NOT NULL,   -- nguon (chay tin hieu)
            dst        INTEGER NOT NULL,   -- dich
            kind       TEXT NOT NULL,      -- 'cross' | 'external'
            confidence TEXT NOT NULL,      -- 'high' | 'med' | 'ext'
            label      TEXT                -- ma / ten token sinh ra canh
        )
    """)
    conn.execute("CREATE INDEX idx_edges_src ON edges(src)")
    conn.execute("CREATE INDEX idx_edges_dst ON edges(dst)")
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    conn.commit()


# ----------------------------- Build -----------------------------

class _NodeStore:
    """Cap phat id node + de-dup trong luc build (giu trong RAM cho nhanh)."""

    def __init__(self):
        self.rows: List[tuple] = []          # (id, kind, label, page, sides, lid, bbox, loop, sheet)
        self._signal: Dict[Tuple[int, str], int] = {}   # (page, label) -> id
        self._signal_sides: Dict[int, Set[str]] = {}
        self._terminal: Dict[Tuple[str, str], int] = {}  # (kind, label) -> id
        self._next = 1

    def signal(self, page: int, label: str, side: str, lid: str,
               bbox, loop, sheet) -> int:
        key = (page, label)
        nid = self._signal.get(key)
        if nid is None:
            nid = self._next
            self._next += 1
            self._signal[key] = nid
            self._signal_sides[nid] = set()
            self.rows.append([nid, "signal", label, page, "", lid,
                              json.dumps(bbox) if bbox else None, loop, sheet])
        self._signal_sides[nid].add(side)
        return nid

    def terminal(self, kind: str, label: str, page: Optional[int] = None,
                 loop=None, sheet=None) -> int:
        key = (kind, label)
        nid = self._terminal.get(key)
        if nid is None:
            nid = self._next
            self._next += 1
            self._terminal[key] = nid
            self.rows.append([nid, kind, label, page, None, None, None, loop, sheet])
        return nid

    def finalize_sides(self) -> None:
        for row in self.rows:
            if row[1] == "signal":
                row[4] = ",".join(sorted(self._signal_sides.get(row[0], set())))


def build_graph_db(pdf_path: str, db_path: str, progress_callback=None) -> dict:
    """Xay graph DB. progress_callback(cur, total) neu co.
    Tra ve dict thong ke hoac {'error': ...}."""
    t0 = time.time()
    doc = fitz.open(pdf_path)
    total = len(doc)

    # --- Pass 1: dia chi tung trang (Loop, Sheet) ---
    addr2page: Dict[Tuple[str, str], int] = {}
    page_addr: Dict[int, Tuple[str, str]] = {}
    for i in range(total):
        loop, sheet = build_index.get_page_loop_sheet(doc[i])
        a = _norm_addr(loop, sheet)
        if a:
            addr2page[a] = i
            page_addr[i] = a

    # --- Pass 2: build nodes + luu tam rows de noi canh o pass 3 ---
    store = _NodeStore()
    # moi phan tu: (node_id, side, tokens)  side in {'in','out'}
    row_tokens: List[Tuple[int, str, List[str]]] = []

    for i in range(total):
        res = extract.process_page(doc[i], i)
        if "error" in res:
            continue
        a = page_addr.get(i)
        loop, sheet = (a if a else (None, None))
        for row in res["input_rows"]:
            if _is_header_row(row):
                continue
            label = row_label(row)
            if not label:
                continue
            nid = store.signal(i, label, "in", str(row.get("lid", "")),
                               row.get("bbox"), loop, sheet)
            toks = [t for t in row.get("from", []) if str(t).strip()]
            if toks:
                row_tokens.append((nid, "in", toks))
        for row in res["output_rows"]:
            if _is_header_row(row):
                continue
            label = row_label(row)
            if not label:
                continue
            nid = store.signal(i, label, "out", str(row.get("lid", "")),
                               row.get("bbox"), loop, sheet)
            toks = [t for t in row.get("to", []) if str(t).strip()]
            if toks:
                row_tokens.append((nid, "out", toks))

        if progress_callback and (i % 20 == 0 or i == total - 1):
            progress_callback(i + 1, total)

    store.finalize_sides()

    # index nhanh: (page, label) da co san trong store._signal
    signal_by_key = store._signal

    # --- Pass 3: noi canh ---
    edges: Set[Tuple[int, int, str, str, str]] = set()

    def label_of(nid: int) -> str:
        # rows theo thu tu id-1
        return store.rows[nid - 1][2]

    for nid, side, tokens in row_tokens:
        this_label = label_of(nid)
        for tok in tokens:
            tok = str(tok).strip()
            addr = _decode_addr(tok)
            if addr is not None:
                target_page = addr2page.get(addr)
                if target_page is not None:
                    # khop dung ten tren trang dich?
                    tgt = signal_by_key.get((target_page, this_label))
                    if tgt is not None:
                        conf = "high"
                        other = tgt
                    else:
                        # ra dung trang nhung khong khop ten -> node terminal cua trang
                        other = store.terminal(
                            "page", f"{addr[0]}-{addr[1]} (tr.{target_page + 1})",
                            page=target_page, loop=addr[0], sheet=addr[1])
                        conf = "med"
                else:
                    # trang khong co trong file nay
                    other = store.terminal(
                        "offpage", f"{addr[0]}-{addr[1]}", loop=addr[0], sheet=addr[1])
                    conf = "ext"
                if side == "out":
                    edges.add((nid, other, "cross", conf, tok))
                else:
                    edges.add((other, nid, "cross", conf, tok))
            else:
                # token khong phai ma 5 so -> he ngoai / macro / tai lieu khac
                term = store.terminal("external", tok)
                if side == "out":
                    edges.add((nid, term, "external", "ext", tok))
                else:
                    edges.add((term, nid, "external", "ext", tok))

    # --- Ghi DB ---
    try:
        conn = sqlite3.connect(db_path)
        create_schema(conn)
    except sqlite3.OperationalError as e:
        return {"error": (
            f"Khong ghi duoc graph DB '{db_path}'.\n"
            f"File co the dang bi mo boi chuong trinh khac. Dong roi thu lai.\nChi tiet: {e}"
        )}

    conn.executemany(
        "INSERT INTO nodes (id, kind, label, page_index, sides, lid, bbox, loop, sheet) "
        "VALUES (?,?,?,?,?,?,?,?,?)", store.rows)
    conn.executemany(
        "INSERT INTO edges (src, dst, kind, confidence, label) VALUES (?,?,?,?,?)",
        list(edges))
    conn.execute("INSERT OR REPLACE INTO meta VALUES ('pdf_path', ?)", (os.path.abspath(pdf_path),))
    conn.execute("INSERT OR REPLACE INTO meta VALUES ('built_at', ?)", (str(time.time()),))
    conn.commit()
    conn.close()

    n_signal = sum(1 for r in store.rows if r[1] == "signal")
    return {
        "total_pages": total,
        "num_nodes": len(store.rows),
        "num_signal_nodes": n_signal,
        "num_terminal_nodes": len(store.rows) - n_signal,
        "num_edges": len(edges),
        "elapsed_sec": time.time() - t0,
    }


# ----------------------------- Query / BFS -----------------------------

def _row_to_node(r) -> dict:
    return {
        "id": r[0], "kind": r[1], "label": r[2], "page_index": r[3],
        "sides": r[4], "lid": r[5],
        "bbox": json.loads(r[6]) if r[6] else None,
        "loop": r[7], "sheet": r[8],
    }


LLLSS_RE = re.compile(r"^(\d{2,3})-(\d{1,3})$")   # dang go tay 'Loop-Sheet', vd 103-57

_NODE_COLS = "id,kind,label,page_index,sides,lid,bbox,loop,sheet"


def search_start_nodes(db_path: str, query: str, limit: int = 50) -> List[dict]:
    """Tim node tin hieu de lam goc do thi.
    Chap nhan 3 kieu nhap:
      - ten tin hieu / LID  (VD 'TOT FUEL FLW')
      - ma 5 chu so         (VD '10357' = Loop 103 Sheet 57) -> tin hieu tren trang do
                              + tin hieu co From/To tham chieu ma nay
      - dang 'Loop-Sheet'   (VD '103-57')
    """
    if not os.path.exists(db_path):
        return []
    q = query.strip()
    conn = sqlite3.connect(db_path)
    rows: List[dict] = []
    seen: Set[int] = set()

    def add(cursor) -> None:
        for r in cursor.fetchall():
            if r[0] not in seen:
                seen.add(r[0])
                rows.append(_row_to_node(r))

    # 1) Neu la ma so / Loop-Sheet -> giai ma ra dia chi trang
    addr = None
    if NUM5_RE.match(q):
        addr = _decode_addr(q)
    else:
        m = LLLSS_RE.match(q)
        if m:
            addr = _norm_addr(m.group(1), m.group(2))
    if addr is not None:
        # (a) tin hieu nam tren dung trang do (Loop=?, Sheet=?)
        add(conn.execute(
            f"SELECT {_NODE_COLS} FROM nodes WHERE kind='signal' AND loop=? AND sheet=? "
            f"ORDER BY page_index LIMIT ?", (addr[0], addr[1], limit)))
        # (b) tin hieu co canh mang nhan = ma nay (tham chieu toi/tu ma)
        if NUM5_RE.match(q):
            add(conn.execute(
                f"SELECT {_NODE_COLS} FROM nodes WHERE kind='signal' AND id IN "
                f"(SELECT src FROM edges WHERE label=? UNION SELECT dst FROM edges WHERE label=?) "
                f"LIMIT ?", (q, q, limit)))

    # 2) Khop ten / LID (luon chay de bo sung)
    if len(rows) < limit:
        add(conn.execute(
            f"SELECT {_NODE_COLS} FROM nodes WHERE kind='signal' AND (label LIKE ? OR lid LIKE ?) "
            f"ORDER BY page_index LIMIT ?", (f"%{q}%", f"%{q}%", limit)))

    conn.close()
    return rows[:limit]


def get_node(db_path: str, node_id: int) -> Optional[dict]:
    conn = sqlite3.connect(db_path)
    cur = conn.execute(
        "SELECT id,kind,label,page_index,sides,lid,bbox,loop,sheet FROM nodes WHERE id=?",
        (node_id,))
    r = cur.fetchone()
    conn.close()
    return _row_to_node(r) if r else None


def bfs(db_path: str, start_id: int, depth: int = 4,
        direction: str = "both") -> Tuple[List[dict], List[dict]]:
    """BFS quanh start_id toi 'depth' buoc.
    direction: 'up' (chi nguon), 'down' (chi dich), 'both'.
    Tra ve (nodes, edges) da loc trong pham vi thu thap duoc.

    QUAN TRONG: chi lan (expand) qua node kind='signal'. Cac node terminal
    (external/offpage/page) la LA - thu thap de hien thi nhung KHONG di tiep,
    de tranh cac tin hieu khong lien quan bi noi gia qua 1 terminal dung chung
    (vd nhieu tin hieu cung tro toi 'VP1' hoac cung den tu 1 trang nguon)."""
    conn = sqlite3.connect(db_path)
    kind_of: Dict[int, str] = {r[0]: r[1] for r in conn.execute("SELECT id, kind FROM nodes")}

    visited: Set[int] = {start_id}
    frontier: Set[int] = {start_id}
    collected_edges: Set[Tuple[int, int, str, str, str]] = set()

    def consider(neigh: int, nxt: Set[int]) -> None:
        if neigh not in visited:
            visited.add(neigh)
            if kind_of.get(neigh) == "signal":   # chi tin hieu moi duoc lan tiep
                nxt.add(neigh)

    for _ in range(depth):
        if not frontier:
            break
        nxt: Set[int] = set()
        for nid in frontier:
            if kind_of.get(nid) != "signal":
                continue
            if direction in ("down", "both"):
                for e in conn.execute(
                        "SELECT src,dst,kind,confidence,label FROM edges WHERE src=?", (nid,)):
                    collected_edges.add(tuple(e))
                    consider(e[1], nxt)
            if direction in ("up", "both"):
                for e in conn.execute(
                        "SELECT src,dst,kind,confidence,label FROM edges WHERE dst=?", (nid,)):
                    collected_edges.add(tuple(e))
                    consider(e[0], nxt)
        frontier = nxt

    # Lay node
    nodes: List[dict] = []
    if visited:
        qmarks = ",".join("?" * len(visited))
        cur = conn.execute(
            f"SELECT id,kind,label,page_index,sides,lid,bbox,loop,sheet "
            f"FROM nodes WHERE id IN ({qmarks})", tuple(visited))
        nodes = [_row_to_node(r) for r in cur.fetchall()]
    conn.close()

    edges = [{"src": s, "dst": d, "kind": k, "confidence": c, "label": lb}
             for (s, d, k, c, lb) in collected_edges]
    return nodes, edges


# ----------------------------- CLI test -----------------------------

if __name__ == "__main__":
    pdf_path = sys.argv[1] if len(sys.argv) > 1 else "123.pdf"
    db_path = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(pdf_path)[0] + ".graph.db"

    def report(cur, total):
        print(f"  ... trang {cur}/{total}", end="\r")

    stats = build_graph_db(pdf_path, db_path, progress_callback=report)
    print()
    if "error" in stats:
        print("LOI:", stats["error"])
        sys.exit(1)
    print("HOAN TAT build Signal Graph:")
    for k, v in stats.items():
        print(f"  {k:20s}: {v}")

    # Demo: lay 1 tin hieu bat ky va BFS
    demo = search_start_nodes(db_path, "SPR O/L STM TEMP", limit=3)
    print("\nDemo search 'SPR O/L STM TEMP':")
    for n in demo:
        print("  node", n["id"], "| trang", (n["page_index"] or 0) + 1, "|", n["label"], "| sides", n["sides"])
    if demo:
        nodes, edges = bfs(db_path, demo[0]["id"], depth=4, direction="both")
        print(f"\nBFS quanh node {demo[0]['id']} (depth 4): {len(nodes)} nodes, {len(edges)} edges")
        by_id = {n["id"]: n for n in nodes}
        for e in edges[:20]:
            s = by_id.get(e["src"], {}).get("label", f"#{e['src']}")
            d = by_id.get(e["dst"], {}).get("label", f"#{e['dst']}")
            print(f"    [{e['confidence']:4s}] {s}  ->  {d}   ({e['label']})")
