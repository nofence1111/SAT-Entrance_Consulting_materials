"""「2028 모집단위별 반영과목 및 대학별 권장과목 자료집」 PART 02(대학별 권장과목) → data/2028/권장과목.csv

원문 표(대학명 | 모집단위 | 반영과목: 핵심과목·권장과목 | 비고)를 글자 위치로 기계적으로 옮긴다.
- 글자 하나하나를 그 글자가 놓인 칸에 배정한다(칸 = 원문 표의 선으로 둘러싸인 네모). 어느 칸에도 못 넣은 글자는 검증 파일에 남긴다.
- 세로로 합쳐진 칸(여러 모집단위에 같은 과목)은 같은 글을 각 행에 적고 `합쳐진 칸`에 열 이름을 적는다.
- 핵심과목·권장과목 두 칸이 하나로 합쳐진 글은 어느 쪽인지 나누지 않고 `핵심·권장 구분 없는 글`에 둔다.
- 줄바꿈: 원문 PDF의 줄 끝에 띄어쓰기 글자가 있으면 띄운다. 없으면 칸 너비를 채워 넘어간 줄은 붙이고, 일부러 바꾼 줄은
  대학명·모집단위 칸에서는 띄우고 과목·비고 칸에서는 ' ⏎ '로 표시한다(줄바꿈이 과목 묶음을 나누는 곳이 있어서. 이 구분은 추정).
이 자료집은 '필수 이수 기준'이 아닌 참고 자료이고(머리말), 대학 발표에 따라 바뀔 수 있다. 값을 풀이·보정하지 않는다.

사용법: python3 scripts/parse_gwonjang.py
"""
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
SRC = "sources/참고자료_교하고_진로진학자료실/2026.01.12_2028 모집단위별 반영과목 및 대학별 권장과목 자료집.pdf"
NAME = "2028 모집단위별 반영과목 및 대학별 권장과목 자료집(2025. 9. 30. 발표 자료 기준)"
OUT = ROOT / "data/2028/권장과목.csv"
FIRST, LAST = 31, 126          # PART 02 표가 있는 PDF 쪽
BG_SEP = " ‖ "                 # 한 모집단위 줄 옆에서 비고 칸만 여러 줄로 나뉜 곳의 칸 구분 표시(원문 글자가 아님)
BREAK = " ⏎ "                  # 과목·비고 칸에서 일부러 바꾼 줄을 나타내는 표시(원문 글자가 아님)
CELL_PAD = 5.1                 # 칸 안쪽 여백(한글 문서 기본값 1.8mm). 줄이 칸 너비를 채웠는지 볼 때만 쓴다
PRINT_OFFSET = 6               # 인쇄 쪽 = PDF 쪽 − 6 (PDF 31쪽 = 인쇄 25쪽)
COLS = ["대학명", "캠퍼스 표기(원문)", "대학명(원문)", "권역", "지역", "모집단위1(원문)", "모집단위2(원문)", "핵심과목(원문)", "권장과목(원문)",
        "핵심·권장 구분 없는 글(원문)", "비고(원문)", "비고 칸 수", "합쳐진 칸", "쪽 넘김 확인", "근거자료", "PDF쪽", "인쇄쪽"]


# 자료집의 약칭을 이 저장소 데이터(주요사항 4-1)의 대학명으로 잇는다. 아래 밖의 약칭은 '○○대' → '○○대학교'로 잇고,
# 이은 이름이 4-1에 없으면 변환을 멈춘다. 괄호(춘천, 천안 등)는 캠퍼스 표기로 따로 둔다(4-1의 본교/제2캠퍼스와 잇지 않음).
ALIAS = {"POSTECH": "포항공과대학교", "덕성여대": "덕성여자대학교", "서울과기대": "서울과학기술대학교", "한국체대": "한국체육대학교",
         "건국대(글로컬)": "건국대학교(글로컬)", "한양대(ERICA)": "한양대학교(ERICA)"}
LISTS = (("2028학년도 모집단위별 반영과목 및 권장과목 발표 대학", "발표 대학"), ("2028학년도 모집단위별 권장 이수과목 미지정 대학", "권장 이수과목 미지정 대학"),
         ("학생부종합전형 미실시에 따른 자료집 제외 대학", "학생부종합전형 미실시에 따른 자료집 제외 대학"))
LIST_PAGE = 4


def data_name(raw, known):
    raw = re.sub(r"\s", "", raw)      # 대학명 칸 안의 줄바꿈('한양대 / (ERICA)')은 이름을 이을 때 무시한다
    if raw in ALIAS:
        name, campus = ALIAS[raw], ""
    else:
        base, _, rest = raw.partition("(")
        name, campus = (base if base.endswith("학교") else base + "학교"), rest.rstrip(")")
    if name not in known:
        raise SystemExit(f"대학명을 잇지 못함: {raw!r} → {name!r}")
    return name, campus


def univ_lists(pdf):
    """PDF 4쪽의 세 목록(발표 대학 / 권장 이수과목 미지정 대학 / 자료집 제외 대학)을 옮긴다."""
    out, kind = [], None
    for ln in pdf.pages[LIST_PAGE - 1].extract_text_lines():
        t = ln["text"].strip()
        hit = [k for h, k in LISTS if t.replace(" ", "") == h.replace(" ", "")]
        if hit:
            kind = hit[0]
        elif t.startswith("※"):
            kind = None
        elif kind:
            out += [(kind, w) for w in t.split()]
    return out


def edges(vals, tol=2.5):
    out = []
    for v in sorted(vals):
        if not out or v - out[-1] > tol:
            out.append(v)
    return out


def idx(es, v, tol=2.5):
    for i, e in enumerate(es):
        if abs(e - v) <= tol:
            return i
    raise ValueError(v)


def cell_text(chars, bbox, mark=" "):
    """칸 안 글자를 줄로 묶어 글로 만든다.
    줄 끝(또는 다음 줄 처음)에 띄어쓰기 글자가 있으면 띄운다. 없을 때는, 다음 줄 첫 글자가 들어갈 자리가 없던 줄(칸 너비를 채워
    낱말 중간에서 넘어간 줄)이면 붙이고, 자리가 남았는데 바뀐 줄(일부러 바꾼 줄)이면 띄운다."""
    lines = []
    for ch in sorted(chars, key=lambda c: (round(c["top"]), c["x0"])):
        if lines and abs(lines[-1][0]["top"] - ch["top"]) < 0.5 * ch["size"]:
            lines[-1].append(ch)
        else:
            lines.append([ch])
    lines = [sorted(L, key=lambda c: c["x0"]) for L in sorted(lines, key=lambda L: L[0]["top"])]
    lines = [L for L in lines if "".join(c["text"] for c in L).strip()]
    inner = (bbox[2] - bbox[0]) - 2 * CELL_PAD
    out = ""
    for k, L in enumerate(lines):
        s = "".join(c["text"] for c in L)
        if out:
            if out[-1].isspace() or s[0].isspace():
                out = out.rstrip() + " "
            else:
                prev = [c for c in lines[k - 1] if c["text"].strip()]
                first = next(c for c in L if c["text"].strip())
                room = inner - (prev[-1]["x1"] - prev[0]["x0"])
                # 자리가 남았는데 줄이 바뀜, 또는 다음 줄이 '-', '*', '○○:' 같은 머리로 시작함 = 일부러 바꾼 줄
                if room >= first["x1"] - first["x0"] or re.match(r"[-*※▶]|[^,:：()]{1,12}[:：]", s.strip()):
                    out += mark
        out += s.lstrip() if out else s
    return re.sub(r"\s+", " ", out).strip()


def note(row, text):
    row["쪽 넘김 확인"] = (row["쪽 넘김 확인"] + " / " if row["쪽 넘김 확인"] else "") + text


def apply_page_joins(rows, problems, stats):
    """칸이 쪽을 넘어 나뉜 곳을 gwonjang_page_joins.json(그림으로 본 검토 결과)에 따라 잇거나 표시한다."""
    spec = json.loads((ROOT / "scripts/gwonjang_page_joins.json").read_text(encoding="utf-8"))
    subject = ("핵심과목(원문)", "권장과목(원문)", "핵심·권장 구분 없는 글(원문)")
    page = lambda p, u: [r for r in rows if r["PDF쪽"] == p and r["대학명(원문)"] == u]

    for op in spec["잇기"]:
        A, B, col = page(op["앞쪽"], op["대학"]), page(op["뒤쪽"], op["대학"]), op["열"]
        a, b = A[-1][col], B[0][col]
        if not (a.endswith(op["앞글 끝"]) and b.startswith(op["뒷글 처음"])):
            problems.append(f"쪽 잇기: PDF {op['앞쪽']}→{op['뒤쪽']}쪽 글이 검토 때와 다름")
            continue
        for r in [x for x in A if x[col] == a] + [x for x in B if x[col] == b]:
            r[col] = a + op["사이"] + b
            note(r, f"{col.split('(')[0]} 칸이 PDF {op['앞쪽']}~{op['뒤쪽']}쪽에 걸쳐 나뉘어 있어 두 쪽의 글을 이음(그림으로 확인)")
            stats["쪽을 넘어 나뉜 칸을 이은 행"] += 1

    for op in spec["행 합치기"]:
        A, B = page(op["앞쪽"], op["대학"]), page(op["뒤쪽"], op["대학"])
        a, b = A[-1], B[0]
        col = "핵심·권장 구분 없는 글(원문)"
        if not (a["모집단위1(원문)"] == b["모집단위1(원문)"] == op["모집단위1"] and a[col].endswith(op["앞글 끝"]) and b[col].startswith(op["뒷글 처음"])):
            problems.append(f"행 합치기: PDF {op['앞쪽']}→{op['뒤쪽']}쪽 글이 검토 때와 다름")
            continue
        a["모집단위2(원문)"] += " " + b["모집단위2(원문)"]
        a[col] += BREAK + b[col]
        a["비고(원문)"] += BG_SEP + b["비고(원문)"]
        a["비고 칸 수"] += b["비고 칸 수"]
        note(a, f"한 묶음이 PDF {op['앞쪽']}~{op['뒤쪽']}쪽에 걸쳐 나뉘어 있어 두 쪽의 줄(모집단위2·과목·비고)을 한 행으로 이음(그림으로 확인)")
        rows.remove(b)
        stats["쪽을 넘어 나뉜 묶음을 한 행으로 합침"] += 1

    for op in spec["글이 나뉜 것으로 보임(추정, 잇지 않음)"]:
        A, B, col = page(op["앞쪽"], op["대학"]), page(op["뒤쪽"], op["대학"]), op["열"]
        a, b = A[-1][col], B[0][col]
        for r, other in [(x, op["뒤쪽"]) for x in A if x[col] == a] + [(x, op["앞쪽"]) for x in B if x[col] == b]:
            note(r, f"비고 글이 PDF {op['앞쪽']}쪽과 {op['뒤쪽']}쪽에 나뉘어 적힌 것으로 보임(그림으로 본 추정, 잇지 않음) — PDF {other}쪽의 비고도 함께 읽을 것")
            stats["비고 글이 두 쪽에 나뉜 것으로 보이는 행(표시)"] += 1

    for op in spec["비고 빈 칸(앞 쪽 주석이 이어진 것으로 보임, 추정)"]:
        src = [r["비고(원문)"] for r in page(op["주석쪽"], op["대학"]) if r["비고(원문)"] not in ("", "-")]
        n = 0
        for r in page(op["쪽"], op["대학"]):
            if r["비고(원문)"]:
                break
            note(r, f"원문의 비고 칸이 비어 있음. PDF {op['주석쪽']}쪽의 비고 주석 칸이 쪽을 넘어 이어진 것으로 보이나(그림으로 본 추정) 원문에 글이 없어 채우지 않음 — PDF {op['주석쪽']}쪽 비고를 함께 확인")
            n += 1
        if not n or not src:
            problems.append(f"비고 빈 칸 표시: PDF {op['쪽']}쪽 {op['대학']} 에서 대상 행이나 주석을 찾지 못함")
        stats["비고 빈 칸에 쪽 넘김 표시한 행"] += n

    for op in spec["쪽 안의 비고 빈 칸(위 칸 주석이 해당하는지 원문만으로 알 수 없음)"]:
        for r in page(op["쪽"], op["대학"])[-op["맨 아래 행 수"]:]:
            if r["비고(원문)"]:
                problems.append(f"쪽 안 비고 빈 칸 표시: PDF {op['쪽']}쪽 대상 행의 비고가 비어 있지 않음")
            note(r, "원문의 비고 칸이 비어 있음(선으로 나뉜 빈 칸). 바로 위 행들의 비고 주석이 이 행에도 해당하는지는 원문만으로 알 수 없음")
            stats["쪽 안 비고 빈 칸 표시 행"] += 1

    # 쪽 맨 위에서 과목 칸이 빈 행: 앞 쪽 마지막 행의 합쳐진 칸이 쪽을 넘어 이어진 것으로 보이는 자리다(원문에는 글이 없다). 채우지 않고 표시만 한다.
    for i, row in enumerate(rows):
        if any(row[k] for k in subject):
            continue
        j = i
        while j > 0 and rows[j - 1]["PDF쪽"] == row["PDF쪽"] and not any(rows[j - 1][k] for k in subject):
            j -= 1
        top = j == 0 or rows[j - 1]["PDF쪽"] != row["PDF쪽"]
        if top and j > 0 and rows[j - 1]["대학명(원문)"] == row["대학명(원문)"] and rows[j - 1]["PDF쪽"] == row["PDF쪽"] - 1:
            note(row, f"원문의 과목 칸이 비어 있음. 앞 쪽(PDF {row['PDF쪽'] - 1}쪽) 마지막 행의 칸이 쪽을 넘어 이어진 것으로 보이나(그림으로 본 추정) "
                      "원문에 글이 없어 채우지 않음 — 두 쪽을 열어 확인")
            stats["과목 빈 칸에 쪽 넘김 표시한 행"] += 1
        else:
            problems.append(f"PDF {row['PDF쪽']}쪽: 과목 칸이 모두 빈 행(쪽 넘김 아님) {row['모집단위1(원문)']}")


def parse():
    rows, problems, stats = [], [], Counter()
    shown, pending = Counter(), []      # 칸이 몇 행에 실렸는지(합쳐진 칸 표시용)
    region = area = ""
    with pdfplumber.open(ROOT / SRC) as pdf:
        for pno in range(FIRST, LAST + 1):
            page = pdf.pages[pno - 1]
            # 원문 표는 자료 행의 오른쪽 테두리 세로선이 없어 비고 칸이 닫히지 않는다. 가로선의 오른쪽 끝에 세로선을 보태 칸을 닫는다.
            right = {round(max(l["x0"], l["x1"]), 0) for l in page.lines if abs(l["top"] - l["bottom"]) < 1 and l["x1"] - l["x0"] > 100}
            right = [x for x in right if x >= max(right) - 2][:1] if right else []
            tables = sorted(page.find_tables(table_settings={"explicit_vertical_lines": right}), key=lambda t: t.bbox[1])
            chars = page.chars
            # 표 밖 글에서 권역·지역 제목을 찾는다(제목의 세로 위치를 함께 둔다).
            heads = []
            for ln in page.extract_text_lines():
                t = ln["text"].strip()
                if any(tb.bbox[1] - 1 <= ln["top"] <= tb.bbox[3] + 1 for tb in tables):
                    continue
                m = re.fullmatch(r"(Ⅰ|Ⅱ|Ⅲ|Ⅳ)\. (\S+)", t)
                if m:
                    heads.append((ln["top"], "권역", t))
                m = re.fullmatch(r"\d\. (\S+)", t)
                if m:
                    heads.append((ln["top"], "지역", m.group(1)))
            used = set()
            for t in tables:
                for top, kind, val in sorted(heads):
                    if top < t.bbox[1] and (top, kind) not in used:
                        used.add((top, kind))
                        if kind == "권역":
                            region = val
                        else:
                            area = val
                xs = edges([v for c in t.cells for v in (c[0], c[2])])
                ys = edges([v for c in t.cells for v in (c[1], c[3])])
                grid = {}
                cells = []
                for c in t.cells:
                    c0, c1, r0, r1 = idx(xs, c[0]), idx(xs, c[2]), idx(ys, c[1]), idx(ys, c[3])
                    mine = [ch for ch in chars if c[0] <= (ch["x0"] + ch["x1"]) / 2 < c[2] and c[1] <= (ch["top"] + ch["bottom"]) / 2 < c[3]]
                    cell = {"c": (c0, c1), "r": (r0, r1), "text": cell_text(mine, c), "lines": cell_text(mine, c, BREAK), "n": sum(1 for ch in mine if ch["text"].strip())}
                    cells.append(cell)
                    for r in range(r0, r1):
                        for cc in range(c0, c1):
                            if (r, cc) in grid:
                                problems.append(f"PDF {pno}쪽: 칸이 겹침 ({r},{cc})")
                            grid[(r, cc)] = cell
                inside = [ch for ch in chars if ch["text"].strip() and t.bbox[0] <= (ch["x0"] + ch["x1"]) / 2 < t.bbox[2] and t.bbox[1] <= (ch["top"] + ch["bottom"]) / 2 < t.bbox[3]]
                stats["표 안 글자 수"] += len(inside)
                stats["칸에 배정된 글자 수"] += sum(c["n"] for c in cells)
                nR, nC = len(ys) - 1, len(xs) - 1
                miss = [(r, c) for r in range(nR) for c in range(nC) if (r, c) not in grid]
                if miss:
                    problems.append(f"PDF {pno}쪽: 칸이 없는 자리 {miss[:6]}")
                    continue
                # 머리줄(2행)에서 열 역할의 가로 범위를 정한다. 자료 행의 칸 경계가 머리줄과 조금 어긋난 표가 있어,
                # 자료 칸은 열 번호가 아니라 '역할 범위를 절반 넘게 덮는가'로 역할을 정한다.
                span = {}
                for cell in cells:
                    h = cell["text"].replace(" ", "")
                    x0, x1 = xs[cell["c"][0]], xs[cell["c"][1]]
                    if cell["r"][0] == 0 and h == "대학명":
                        span["대학"] = (x0, x1)
                    elif cell["r"][0] == 0 and h.startswith("모집단위"):
                        span["모집"] = (x0, x1)
                    elif cell["r"][0] == 0 and h == "비고":
                        span["비고"] = (x0, x1)
                    elif cell["r"][0] == 1 and h == "핵심과목":
                        span["핵심"] = (x0, x1)
                    elif cell["r"][0] == 1 and h == "권장과목":
                        span["권장"] = (x0, x1)
                if set(span) != {"대학", "모집", "핵심", "권장", "비고"}:
                    problems.append(f"PDF {pno}쪽: 머리줄 열이 모자람 {sorted(span)}")
                    continue
                stats["표 수"] += 1
                prev = last_bg = None
                for r in range(2, nR):
                    line = []
                    for c in range(nC):
                        if grid[(r, c)] not in line:
                            line.append(grid[(r, c)])

                    def cover(role):
                        a0, a1 = span[role]
                        return [c for c in line if min(a1, xs[c["c"][1]]) - max(a0, xs[c["c"][0]]) > 0.5 * (a1 - a0)]
                    mo = [c for c in line if xs[c["c"][0]] >= span["모집"][0] - 3 and xs[c["c"][1]] <= span["모집"][1] + 3]
                    un, hk, gw, bg = cover("대학"), cover("핵심"), cover("권장"), cover("비고")
                    if not (len(un) == len(hk) == len(gw) == len(bg) == 1) or not 1 <= len(mo) <= 2 or len(set(map(id, un + mo + hk + gw + bg))) != len(line):
                        problems.append(f"PDF {pno}쪽 {r}행: 칸 구성을 읽지 못함 (대학 {len(un)}, 모집 {len(mo)}, 핵심 {len(hk)}, 권장 {len(gw)}, 비고 {len(bg)}, 줄의 칸 {len(line)})")
                        continue
                    un, hk, gw, bg = un[0], hk[0], gw[0], bg[0]
                    both = hk is gw
                    key = [id(x) for x in [un] + mo + [hk, gw]]
                    if key == prev:      # 비고 칸만 여러 줄로 나뉜 곳: 행을 늘리지 않고 비고 칸의 글을 순서대로 모두 적는다(같은 글도 줄이지 않음)
                        if bg is not last_bg:
                            rows[-1]["비고(원문)"] += BG_SEP + bg["lines"]
                            rows[-1]["비고 칸 수"] += 1
                            stats["비고 칸만 나뉜 줄(한 행에 모아 적음)"] += 1
                            last_bg = bg
                        continue
                    prev, last_bg = key, bg
                    named = [(nm, cell) for nm, cell in (("모집단위1", mo[0]), ("모집단위2", mo[1] if len(mo) > 1 else None),
                             ("핵심·권장 구분 없는 글" if both else "핵심과목", hk), ("권장과목", None if both else gw), ("비고", bg))
                             if cell is not None and cell["text"]]
                    for _, cell in named:
                        shown[id(cell)] += 1
                    pending.append(named)
                    rows.append({
                        "대학명(원문)": un["text"], "권역": region, "지역": area,
                        "모집단위1(원문)": mo[0]["text"], "모집단위2(원문)": mo[1]["text"] if len(mo) > 1 else "",
                        "핵심과목(원문)": "" if both else hk["lines"], "권장과목(원문)": "" if both else gw["lines"],
                        "핵심·권장 구분 없는 글(원문)": hk["lines"] if both else "", "비고(원문)": bg["lines"], "비고 칸 수": 1,
                        "합쳐진 칸": "", "쪽 넘김 확인": "", "근거자료": NAME, "PDF쪽": pno, "인쇄쪽": pno - PRINT_OFFSET,
                    })
                    if not un["text"]:
                        problems.append(f"PDF {pno}쪽 {r}행: 대학명 빈칸")
                    if not mo[0]["text"] and not (len(mo) > 1 and mo[1]["text"]):
                        problems.append(f"PDF {pno}쪽 {r}행: 모집단위 빈칸")
                # 자료 칸의 글이 빠짐없이 어느 행에든 실렸는지 확인한다.
                text_in_rows = set()
                for rr in rows:
                    if rr["PDF쪽"] == pno:
                        text_in_rows.update(v for k, v in rr.items() if k.endswith("(원문)"))
                        text_in_rows.update(rr["비고(원문)"].split(BG_SEP))
                for cell in cells:
                    if cell["r"][0] >= 2 and cell["text"] and cell["text"] not in text_in_rows and cell["lines"] not in text_in_rows:
                        problems.append(f"PDF {pno}쪽: 행에 실리지 않은 칸의 글 {cell['text'][:30]!r}")
    for row, named in zip(rows, pending):
        row["합쳐진 칸"] = ", ".join(nm for nm, cell in named if shown[id(cell)] > 1)
    apply_page_joins(rows, problems, stats)
    return rows, problems, stats


def main():
    rows, problems, stats = parse()
    with open(ROOT / "data/2028/모집인원.csv", encoding="utf-8-sig", newline="") as fh:
        known = {r["대학명"] for r in csv.DictReader(fh)}
    for r in rows:
        r["대학명"], r["캠퍼스 표기(원문)"] = data_name(r["대학명(원문)"], known)
    with pdfplumber.open(ROOT / SRC) as pdf:
        lists = univ_lists(pdf)
    have = {r["대학명"] for r in rows}
    with open(OUT.parent / "권장과목_대학구분.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["구분(원문 목록 제목)", "대학명(원문)", "대학별 권장과목 표(PART 02)에 행이 있는지", "근거자료", "PDF쪽"])
        for kind, name in lists:
            w.writerow([kind, name, "있음" if name in have or name.split("(")[0] in have else "없음", NAME, LIST_PAGE])
    with open(OUT, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    report = {"원문": SRC, "행 수": len(rows), "대학 수": len({r["대학명"] for r in rows}), "대학 표기 수(캠퍼스 구분 포함)": len({r["대학명(원문)"] for r in rows}), **stats,
              "PDF 4쪽 목록": dict(Counter(k for k, _ in lists)),
              "어느 칸에도 배정되지 않은 글자 수": stats["표 안 글자 수"] - stats["칸에 배정된 글자 수"],
              "대학별 행 수": dict(Counter(r["대학명(원문)"] for r in rows)), "문제": problems}
    (OUT.parent / "권장과목_검증.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print({k: v for k, v in report.items() if k not in ("대학별 행 수", "문제")})
    print("문제", len(problems))
    for p in problems[:40]:
        print("  -", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
