"""대교협 「2028학년도 대학입학전형시행계획 주요사항(4-2)」 중 '최저학력기준' 표 → CSV 변환.

원문 표의 한 행(대학·전형·모집단위 묶음)을 그대로 한 행으로 옮겨 data/2028/수능최저.csv 로 저장하고,
4-1 변환본(모집인원.csv)과 대조한 검증 결과를 data/2028/수능최저_검증.json 으로 남긴다.

- 대학명 칸은 쪽마다 세로로 병합되어 있고, '세부내용' 칸은 표 인식에서 빠지므로
  두 칸 모두 글자 좌표(열의 x 범위 × 행의 y 범위)로 직접 읽는다.
- 줄바꿈으로 나뉜 글자는 줄이 칸 폭을 꽉 채웠으면 붙이고, 아니면 띄어 쓴다.
  따라서 세부내용의 띄어쓰기는 원문과 다를 수 있다(글자는 그대로).

사용법: python3 scripts/parse_4_2_min.py
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
PDF = ROOT / "sources/2028/kcue_자료집/2028학년도 대학입학전형시행계획 주요사항(4-2).pdf"
OUT = ROOT / "data/2028"
HEAD0 = ["대학명", "지역", "캠퍼스", "모집시기", "정원구분", "전형유형", "전형명", "모집단위", "모집인원", "학생부"]
SUB = ["국어", "", "수학", "", "영어", "탐구영역", "", "제2외국어/한문", "한국사", "반영영역수", "세부내용"]
FIELDS = ["지역", "캠퍼스", "모집시기", "정원구분", "전형유형", "전형명", "모집단위", "모집인원", "학생부",
          "국어_반영", "국어_과목", "수학_반영", "수학_과목", "영어_반영", "탐구_반영", "탐구_과목",
          "제2외국어한문_반영", "한국사_반영", "반영영역수", "세부내용"]
PERIODS = {"수시", "정시(가)", "정시(나)", "정시(다)", "전형기간자율"}


def clean(s):
    return (s or "").replace("\n", "").strip()


def spread(line):
    """양쪽 맞춤 때문에 글자가 한 자씩 떨어져 인쇄된 줄인가(한 글자짜리 덩어리가 4개 이상 이어짐). 그런 줄은 글자를 모두 붙인다."""
    run = 0
    for w in line:
        run = run + 1 if len(w["text"]) == 1 else 0
        if run >= 4:
            return True
    return False


def cell_text(words, x0, x1, top, bottom, glue=False):
    """칸 안의 글자를 줄 단위로 모아 잇는다. glue=True 면 줄 사이를 무조건 붙인다."""
    sel = [w for w in words
           if x0 - 0.5 <= (w["x0"] + w["x1"]) / 2 <= x1 + 0.5 and top - 0.5 <= (w["top"] + w["bottom"]) / 2 <= bottom + 0.5]
    if not sel:
        return ""
    sel.sort(key=lambda w: (w["top"], w["x0"]))
    lines = []
    for w in sel:
        if lines and abs(w["top"] - lines[-1][0]["top"]) < 3:
            lines[-1].append(w)
        else:
            lines.append([w])
    out = ""
    for i, line in enumerate(lines):
        line.sort(key=lambda w: w["x0"])
        text = (" " if not glue and not spread(line) else "").join(w["text"] for w in line)
        if i == 0:
            out = text
            continue
        prev = lines[i - 1]
        size = prev[-1]["bottom"] - prev[-1]["top"]
        full = (x1 - prev[-1]["x1"]) < size * 1.2      # 앞줄이 칸 오른쪽 끝까지 찼는가
        out += ("" if (glue or full) else " ") + text
    return out


PAGE_OFFSET = 3           # PDF 파일의 쪽 번호 - 책에 인쇄된 쪽 번호. '원문쪽' 열은 인쇄된 쪽 번호다.
FIRST_PAGE = 462          # '최저학력기준' 표가 시작되는 쪽(0부터 셈)
_REF = None


def columns(t):
    """21개 열의 x 범위. 머리행은 칸이 병합되어 있어 본문 행 → 둘째 머리행 → 첫 머리행 순으로 찾는다."""
    xs = []
    for k in range(21):
        cell = next((r.cells[k] for r in list(t.rows[2:]) + [t.rows[1], t.rows[0]] if r.cells[k]), None)
        if cell is None:
            return None
        xs.append((cell[0], cell[2]))
    return xs


def ref_columns():
    global _REF
    if _REF is None:
        with pdfplumber.open(PDF) as pdf:
            _REF = columns(pdf.pages[FIRST_PAGE].find_tables()[0])
    return _REF


def segments(page, words, x, top, bottom):
    """세로로 병합된 칸을 가로선으로 나눠 [(위, 아래, 글자)] 로 돌려준다."""
    ys = {round(top, 1), round(bottom, 1)}
    for e in page.edges:
        if e["orientation"] == "h" and e["x0"] <= x[0] + 3 and e["x1"] >= x[1] - 3 and top - 1 <= e["top"] <= bottom + 1:
            ys.add(round(e["top"], 1))
    ys = sorted(ys)
    ys = [y for i, y in enumerate(ys) if i == 0 or y - ys[i - 1] > 1.5]
    return [(a, b, cell_text(words, x[0], x[1], a, b, glue=True)) for a, b in zip(ys, ys[1:])]


def parse_page(n):
    with pdfplumber.open(PDF) as pdf:
        page = pdf.pages[n]
        rows = []
        tables = page.find_tables()
        if not tables:
            return rows
        words = page.extract_words(keep_blank_chars=False)
        for t in tables:
            text = t.extract()
            if len(text) < 2 or len(text[0]) != 21:
                continue
            if [clean(c) for c in text[0][:10]] != HEAD0 or [clean(c) for c in text[1][10:]] != SUB:
                continue
            xs = columns(t)
            if xs is None:
                xs = ref_columns()               # 열 위치를 못 잡은 쪽: 기준 쪽의 열 위치를 쓴다
            body_top, body_bottom = t.rows[1].bbox[3], t.bbox[3]
            merged = [segments(page, words, xs[k], body_top, body_bottom) for k in range(3)]
            for r in t.rows[2:]:
                own = [c for c in r.cells[3:9] if c]
                if not own:
                    continue
                top, bottom = max(c[1] for c in own), min(c[3] for c in own)
                vals = []
                for k in range(1, 21):
                    glue = k != 20            # 세부내용 칸만 띄어쓰기를 살린다
                    vals.append(cell_text(words, xs[k][0], xs[k][1], top, bottom, glue=glue))
                d = dict(zip(FIELDS, vals))
                mid = (top + bottom) / 2
                for k, key in enumerate(("대학명", "지역", "캠퍼스")):
                    d[key] = next((tx for a, b, tx in merged[k] if a <= mid <= b), "")
                d["원문쪽"] = n + 1
                rows.append(d)
        return rows


def norm(s):
    return re.sub(r"[\s·･∙ㆍ.]", "", s)


LABEL = re.compile(r"((?:인문사회|자연과학|공학|예체능|의약|광역|교육|의학|기타)계열)\s*:")


def split_commas(rest):
    parts, depth, cur = [], 0, ""
    for ch in rest:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    if cur:
        parts.append(cur)
    return [p.strip() for p in parts if p.strip()]


def split_units(s):
    """'공학계열: 건축학부,건축공학과인문사회계열: 경영학과' → [('공학계열', [...]), ('인문사회계열', [...])]"""
    ms = list(LABEL.finditer(s))
    if not ms:
        return [("", split_commas(s))]
    out = []
    if ms[0].start() > 0:
        out.append(("", split_commas(s[:ms[0].start()])))
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(s)
        out.append((m.group(1), split_commas(s[m.end():end])))
    return out


def main():
    with pdfplumber.open(PDF) as pdf:
        npages = len(pdf.pages)
    with ProcessPoolExecutor() as ex:
        pages = list(ex.map(parse_page, range(FIRST_PAGE, npages), chunksize=8))

    rows, univ, region, campus = [], "", "", ""
    for prow in pages:
        for r in prow:
            if r["대학명"] and r["대학명"] != univ:
                univ, region, campus = r["대학명"], "", ""
            r["대학명"] = univ
            region = r["지역"] or region
            campus = r["캠퍼스"] or campus
            r["지역"], r["캠퍼스"] = region, campus
            rows.append(r)

    # ---- 검증: 4-1 변환본과 대조 ----
    db = defaultdict(lambda: defaultdict(list))      # (대학,캠퍼스,시기,정원,전형명) → 모집단위 → [인원…]
    by_adm = defaultdict(set)                         # (시기,정원,전형명) → {(대학,캠퍼스)}
    region_of, canon = {}, {}
    with open(OUT / "모집인원.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            k = (r["대학명"], r["캠퍼스"], r["모집시기"], r["정원구분"], norm(r["전형명"]))
            db[k][norm(r["모집단위"])].append(int(r["모집인원"]))
            by_adm[k[2:]].add(k[:2])
            region_of[k[:2]] = r["지역"]
            canon[(r["대학명"], norm(r["모집단위"]))] = r["모집단위"]
    names = {k[0] for k in region_of}
    regions = set(region_of.values())

    def fits(key, units, cnt):
        """4-1의 해당 전형에 모집단위가 모두 있고 인원이 맞는가. 'split' = 같은 모집단위가 여러 행(권역 등)으로 나뉜 경우."""
        ref = db.get(key)
        if ref is None:
            return None
        if any(norm(u) not in ref for u in units):
            return "units"
        if sum(sum(ref[norm(u)]) for u in units) == cnt:
            return "ok"
        if len(units) == 1 and len(ref[norm(units[0])]) > 1 and cnt in ref[norm(units[0])]:
            return "split"
        return "count"

    stats, issues, fixes = Counter(), [], []
    split_sum = defaultdict(int)
    for r in rows:
        r["비고"] = ""
        groups = split_units(r["모집단위"])
        units = [u for _, us in groups for u in us]
        r["계열"] = ",".join(dict.fromkeys(g for g, _ in groups if g))
        if not (r["모집시기"] in PERIODS and r["정원구분"] in ("정원내", "정원외") and r["모집인원"].replace(",", "").isdigit()):
            r["대조"] = "형식오류"
            continue
        cnt = int(r["모집인원"].replace(",", ""))
        # (가) 대학명 칸에 지역 글자가 섞여 읽힌 경우
        if r["대학명"] not in names:
            for g in regions:
                if r["대학명"].endswith(g) and r["대학명"][:-len(g)] in names:
                    fixes.append({"쪽": r["원문쪽"], "읽힌 값": r["대학명"], "바로잡음": r["대학명"][:-len(g)], "사유": "대학명 칸에 지역 글자가 겹쳐 인쇄됨"})
                    r["대학명"], r["지역"] = r["대학명"][:-len(g)], r["지역"] or g
                    break
        key = (r["대학명"], r["캠퍼스"], r["모집시기"], r["정원구분"], norm(r["전형명"]))
        res = fits(key, units, cnt)
        # (나) 원문 4-2의 이름 칸 병합이 잘못되어 다른 대학 이름 아래 인쇄된 행: 4-1에서 전형명·모집단위·인원이 맞는 대학이 하나뿐이면 그 대학으로 적는다
        if res in (None, "units"):
            cands = [uc for uc in by_adm.get(key[2:], ()) if fits(uc + key[2:], units, cnt) in ("ok", "split")]
            if len(cands) > 1:
                r["비고"] = "4-1에서 전형명·모집단위·인원이 맞는 대학이 여럿임: " + ", ".join(sorted(u for u, _ in cands)) + "."
            if len(cands) == 1:
                u, c = cands[0]
                r["비고"] = f"원문(4-2) {r['원문쪽'] - PAGE_OFFSET}쪽에는 '{r['대학명']}' 이름 칸 아래 인쇄되어 있으나, 4-1에서 전형명·모집단위·인원이 일치하는 대학은 {u}뿐이라 {u}로 적음. 모집요강 확인 필요"
                fixes.append({"쪽": r["원문쪽"], "읽힌 값": r["대학명"], "바로잡음": u, "전형명": r["전형명"], "사유": "원문 이름 칸 병합 오류 추정(4-1 대조)"})
                r["대학명"], r["캠퍼스"], r["지역"] = u, c, region_of[(u, c)]
                key = (u, c) + key[2:]
                res = fits(key, units, cnt)
                r["보정"] = True
        r["key"], r["units"], r["cnt"] = key, units, cnt
        r["모집단위목록"] = " / ".join((g + ": " if g else "") + ", ".join(canon.get((r["대학명"], norm(u)), u) for u in us) for g, us in groups)
        r["대조"] = {None: "4-1에 전형 없음", "units": "모집단위 불일치", "count": "인원 불일치", "ok": "일치", "split": "split"}[res]
        if res == "split":
            split_sum[(key, norm(units[0]))] += cnt
    for r in rows:
        if r["대조"] == "split":
            total = sum(db[r["key"]][norm(r["units"][0])])
            r["대조"] = "일치(같은 모집단위가 여러 행으로 나뉨)" if split_sum[(r["key"], norm(r["units"][0]))] <= total else "인원 불일치"
        if r["대조"] == "일치" and r.get("보정"):
            r["대조"] = "일치(대학명 4-1 기준)"
        if not r["대조"].startswith("일치"):
            r["비고"] = (r["비고"] + " " if r["비고"] else "") + "4-1(전형별 모집인원)의 같은 대학에서 이 전형명·모집단위·인원 조합을 찾지 못함. 원문 표기 불일치 가능성, 모집요강 확인 필요"
        if not r["세부내용"]:
            r["비고"] = (r["비고"] + " " if r["비고"] else "") + "원문의 세부내용 칸이 비어 있음(반영영역수만 기재). 모집요강 확인 필요"
        stats[r["대조"]] += 1
        if not r["대조"].startswith("일치"):
            issues.append({"쪽": r["원문쪽"], "대학": r["대학명"], "캠퍼스": r["캠퍼스"], "시기": r["모집시기"], "정원": r["정원구분"],
                           "전형명": r["전형명"], "모집단위": r.get("모집단위목록", r["모집단위"])[:80], "4-2 인원": r["모집인원"], "문제": r["대조"]})

    cols = ["대학명", "지역", "캠퍼스", "모집시기", "정원구분", "전형유형", "전형명", "계열", "모집단위목록", "모집인원", "학생부",
            "국어_반영", "국어_과목", "수학_반영", "수학_과목", "영어_반영", "탐구_반영", "탐구_과목",
            "제2외국어한문_반영", "한국사_반영", "반영영역수", "세부내용", "4-1대조", "비고", "원문쪽", "PDF쪽"]
    with open(OUT / "수능최저.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            r["PDF쪽"], r["원문쪽"] = r["원문쪽"], r["원문쪽"] - PAGE_OFFSET
            w.writerow([r.get(c if c != "4-1대조" else "대조", "") for c in cols])
    summary = {
        "원문": PDF.name, "행수": len(rows), "대학수": len({r["대학명"] for r in rows}),
        "쪽번호 기준": "아래 '쪽'은 PDF 파일의 쪽 번호(인쇄된 쪽 번호 + 3)",
        "쪽범위": [min(r["PDF쪽"] for r in rows), max(r["PDF쪽"] for r in rows)] if rows else None,
        "4-1대조": dict(stats), "세부내용_빈칸": sum(1 for r in rows if not r["세부내용"]),
        "대학명 바로잡음": fixes, "문제목록": issues,
    }
    (OUT / "수능최저_검증.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("문제목록", "대학명 바로잡음")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
