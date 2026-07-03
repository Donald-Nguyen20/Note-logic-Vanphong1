"""
Prototype: trich xuat du lieu co cau truc tu file Logic Chart PDF (Toshiba TOSMAP).
Giai doan 1 + mot phan Giai doan 2 (nhan dien node, junction dot).
"""
import fitz
import json
import re
import sys
from collections import defaultdict

RED = 16711680  # 0xff0000

GATE_KEYWORDS = {
    "OR": "OR gate",
    "A": "AND gate",
    "DT": "Delay Timer (on-delay)",
    "DTD": "Delay Timer (dropout/off-delay)",
    "Tb": "Ramp block",
    "H/": "Hold / Rate limiter",
    "H": "Hold / Rate limiter",
    "I": "Integrator",
    "T": "Timer (generic)",
    "RCR": "Register/Recode block",
    "ADL": "Analog Data Link (TAG macro out)",
    "DALM": "Digital Alarm (TAG macro out)",
    "DDL1": "Digital Data Link (TAG macro out)",
    "F(X)": "Characterization / Linearization block",
}


def get_columns(page):
    """Detect vertical divider x-positions to define table columns.
    Only keep verticals spanning most of the table height (~460-560pt),
    to avoid picking up internal gate-box edges inside the Logic Chart region."""
    drawings = page.get_drawings()
    verticals = set()
    for d in drawings:
        r = d["rect"]
        if r.width < 0.5 and r.height > 400:
            verticals.add(round(r.x0, 1))
    return sorted(verticals)


def get_all_spans(page):
    td = page.get_text("dict")
    spans = []
    for block in td["blocks"]:
        if "lines" not in block:
            continue
        for line in block["lines"]:
            for span in line["spans"]:
                t = span["text"]
                if t.strip():
                    spans.append({
                        "text": t,
                        "x0": span["bbox"][0], "y0": span["bbox"][1],
                        "x1": span["bbox"][2], "y1": span["bbox"][3],
                        "color": span["color"],
                    })
    return spans


def cluster_rows(anchor_spans, tol=3.0):
    """Group anchor spans (e.g. LID column) into rows by y proximity."""
    anchor_spans = sorted(anchor_spans, key=lambda s: s["y0"])
    rows = []
    for s in anchor_spans:
        if rows and abs(s["y0"] - rows[-1][-1]["y0"]) <= tol:
            rows[-1].append(s)
        else:
            rows.append([s])
    return rows


def extract_side_table(spans, col_bounds, side):
    """
    side = 'left' -> columns: line_name, from, lid
    side = 'right' -> columns: lid, to, line_name
    col_bounds: dict with x-ranges per column name
    """
    def in_col(s, name):
        x0, x1 = col_bounds[name]
        return x0 <= (s["x0"] + s["x1"]) / 2 < x1

    if side == "left":
        col_names = ["line_name", "from", "lid"]
    else:
        col_names = ["lid", "to", "line_name"]

    cols = {c: [s for s in spans if in_col(s, c)] for c in col_names}

    anchor_col = "lid"
    anchor_rows = cluster_rows(cols[anchor_col], tol=2.0)

    records = []
    for i, row_spans in enumerate(anchor_rows):
        y_top = row_spans[0]["y0"] - 2
        y_bot = anchor_rows[i + 1][0]["y0"] - 2 if i + 1 < len(anchor_rows) else row_spans[0]["y0"] + 40
        rec = {"lid": dedupe_repeated(" ".join(s["text"] for s in sorted(row_spans, key=lambda s: s["x0"])))}
        row_all_spans = list(row_spans)
        for c in col_names:
            if c == anchor_col:
                continue
            vals = [s for s in cols[c] if y_top <= s["y0"] < y_bot]
            vals.sort(key=lambda s: (s["y0"], s["x0"]))
            rec[c] = [v["text"] for v in vals]
            row_all_spans.extend(vals)
        rec["y"] = row_spans[0]["y0"]
        xs0 = [s["x0"] for s in row_all_spans]
        ys0 = [s["y0"] for s in row_all_spans]
        xs1 = [s["x1"] for s in row_all_spans]
        ys1 = [s["y1"] for s in row_all_spans]
        rec["bbox"] = [min(xs0), min(ys0), max(xs1), max(ys1)] if row_all_spans else None
        records.append(rec)
    return records


def dedupe_repeated(text):
    """PDF nay hay ve de 2 lop cung 1 chu (VD 'HAI09B-Y1 HAI09B-Y1') -> rut gon lai 1 lan."""
    parts = text.split()
    if len(parts) == 2 and parts[0] == parts[1]:
        return parts[0]
    # truong hop nhieu token lap chan-le giong nhau
    if len(parts) % 2 == 0 and len(parts) > 0:
        half = len(parts) // 2
        if parts[:half] == parts[half:]:
            return " ".join(parts[:half])
    return text


NUMERIC_CODE_RE = re.compile(r"^\d{5}$")


def numeric_codes(text_list):
    """Loc ra cac ma dia chi tin hieu 5 chu so hop le tu 1 danh sach text."""
    return [t for t in text_list if NUMERIC_CODE_RE.match(t.strip())]


def extract_logic_chart_nodes(page, col_bounds):
    """Extract rectangle-based nodes (gates/blocks) in the Logic Chart column,
    classify by nearby text, and find associated red LID number."""
    x0, x1 = col_bounds["logic"]
    drawings = page.get_drawings()
    spans = get_all_spans(page)
    chart_spans = [s for s in spans if x0 <= (s["x0"] + s["x1"]) / 2 < x1]

    # candidate rectangles: stroked paths with small-ish bbox (gate boxes)
    rects = []
    for d in drawings:
        r = d["rect"]
        if d["type"] == "s" and 4 < r.width < 40 and 4 < r.height < 40:
            rects.append(r)

    def spans_inside(r, pad=1.5):
        return [s for s in chart_spans
                if r.x0 - pad <= (s["x0"] + s["x1"]) / 2 <= r.x1 + pad
                and r.y0 - pad <= (s["y0"] + s["y1"]) / 2 <= r.y1 + pad]

    nodes = []
    seen_rects = set()
    for r in rects:
        key = (round(r.x0, 1), round(r.y0, 1))
        if key in seen_rects:
            continue
        seen_rects.add(key)
        inside = spans_inside(r)
        inside_sorted = sorted(inside, key=lambda s: (round(s["y0"], 0), s["x0"]))
        label_texts = [s["text"] for s in inside_sorted if s["color"] != RED]
        red_texts = [s["text"] for s in inside_sorted if s["color"] == RED]
        label = "".join(label_texts).strip()
        gate_type = None
        # try exact match first, then substring match (longest keyword first to
        # avoid 'A' matching inside 'ADL')
        if label in GATE_KEYWORDS:
            gate_type = GATE_KEYWORDS[label]
        else:
            for kw in sorted(GATE_KEYWORDS, key=len, reverse=True):
                if kw in label:
                    gate_type = GATE_KEYWORDS[kw] + " (nhan ghep)"
                    break
        if label_texts or red_texts:
            nodes.append({
                "bbox": [round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1)],
                "label": label,
                "gate_type": gate_type,
                "lid_red": red_texts,
            })
    return nodes


def extract_junction_dots(page, col_bounds):
    x0, x1 = col_bounds["logic"]
    drawings = page.get_drawings()
    dots = []
    for d in drawings:
        r = d["rect"]
        if d.get("fill") is not None and r.width < 4 and r.height < 4 and r.width > 0:
            if x0 <= r.x0 <= x1:
                dots.append([round(r.x0, 1), round(r.y0, 1)])
    # de-dup near-identical points
    uniq = []
    for p in dots:
        if not any(abs(p[0]-q[0]) < 0.5 and abs(p[1]-q[1]) < 0.5 for q in uniq):
            uniq.append(p)
    return uniq


def process_page(page, page_index):
    xs = get_columns(page)
    # Expect 9 dividers as observed: left border, LN/From, From/LID, LID/Chart,
    # Chart/LID2, LID2/To, To/LN2, LN2/rightborder(inner), outer
    if len(xs) < 8:
        return {"error": f"unexpected column structure, dividers found: {xs}"}

    col_bounds = {
        "line_name_l": (xs[0], xs[1]),
        "from": (xs[1], xs[2]),
        "lid_l": (xs[2], xs[3]),
        "logic": (xs[3], xs[4]),
        "lid_r": (xs[4], xs[5]),
        "to": (xs[5], xs[6]),
        "line_name_r": (xs[6], xs[-1]),
    }

    spans = get_all_spans(page)

    left_bounds = {"line_name": col_bounds["line_name_l"], "from": col_bounds["from"], "lid": col_bounds["lid_l"]}
    right_bounds = {"lid": col_bounds["lid_r"], "to": col_bounds["to"], "line_name": col_bounds["line_name_r"]}

    left_table = extract_side_table(spans, left_bounds, "left")
    right_table = extract_side_table(spans, right_bounds, "right")
    nodes = extract_logic_chart_nodes(page, col_bounds)
    dots = extract_junction_dots(page, col_bounds)

    return {
        "page_index": page_index,
        "column_dividers": xs,
        "input_rows": left_table,
        "output_rows": right_table,
        "logic_nodes": nodes,
        "junction_dots": dots,
        "num_input_rows": len(left_table),
        "num_output_rows": len(right_table),
        "num_nodes": len(nodes),
        "num_classified_nodes": len([n for n in nodes if n["gate_type"]]),
        "num_junction_dots": len(dots),
    }


def main(pdf_path, out_path):
    doc = fitz.open(pdf_path)
    results = []
    for i, page in enumerate(doc):
        res = process_page(page, i)
        results.append(res)
        print(f"--- Trang {i+1}/{len(doc)} ---")
        if "error" in res:
            print("  LOI:", res["error"])
            continue
        print(f"  Input rows (trai): {res['num_input_rows']}")
        print(f"  Output rows (phai): {res['num_output_rows']}")
        print(f"  Logic nodes tim thay: {res['num_nodes']} (phan loai duoc: {res['num_classified_nodes']})")
        print(f"  Junction dots: {res['num_junction_dots']}")

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\nDa luu JSON chi tiet: {out_path}")


if __name__ == "__main__":
    import os
    script_dir = os.path.dirname(os.path.abspath(__file__))
    default_pdf = os.path.join(script_dir, "123.pdf")
    default_out = os.path.join(script_dir, "output.json")
    pdf_path = sys.argv[1] if len(sys.argv) > 1 else default_pdf
    out_path = sys.argv[2] if len(sys.argv) > 2 else default_out
    main(pdf_path, out_path)
