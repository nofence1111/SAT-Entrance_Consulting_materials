"""대교협 「2028학년도 대학입학전형시행계획 주요사항(4-4) 대학수학능력시험 반영방법」 PDF → CSV 변환.

원문 표의 한 행(대학·전형·모집단위 묶음)을 그대로 한 행으로 옮겨 data/2028/수능반영.csv 로 저장하고,
4-1 변환본(모집인원.csv)과 대조한 검증 결과를 data/2028/수능반영_검증.json 으로 남긴다.

- 비율 칸의 괄호는 원문 일러두기대로 '선택 반영'(괄호 없음 = 필수 반영)을 뜻하므로 괄호를 그대로 둔다.
- 대학명·지역·캠퍼스 칸(세로 병합)과 세부내용 칸은 글자 좌표로 직접 읽는다.
- 세부내용의 글자는 원문 그대로이나 줄바꿈 자리의 띄어쓰기는 원문과 다를 수 있다.

사용법: python3 scripts/parse_4_4.py   (4-1 변환본이 먼저 있어야 한다)
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pdfplumber

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_4_2_min import PERIODS, cell_text, clean, norm, segments, split_units  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PDF = ROOT / "sources/2028/kcue_자료집/2028학년도 대학입학전형시행계획 주요사항(4-4).pdf"
OUT = ROOT / "data/2028"
PAGE_OFFSET = 3           # PDF 파일의 쪽 번호 - 책에 인쇄된 쪽 번호. '원문쪽' 열은 인쇄된 쪽 번호다.
NCOL = 20
HEAD0 = ["대학교", "지역", "캠퍼스", "모집시기", "정원구분", "전형유형", "전형명", "모집단위", "수능성적활용지표"]
SUB = ["국어", "", "수학", "", "영어", "탐구", "", "제2외국어/한문", "한국사", "반영영역수", "세부내용"]
FIELDS = ["대학명", "지역", "캠퍼스", "모집시기", "정원구분", "전형유형", "전형명", "모집단위", "활용지표",
          "국어_비율", "국어_과목", "수학_비율", "수학_과목", "영어_비율", "탐구_비율", "탐구_과목",
          "제2외국어한문_비율", "한국사_비율", "반영영역수", "세부내용"]
LOOSE = {19}              # 띄어쓰기를 살리는 칸(세부내용). 나머지 칸은 글자를 모두 붙인다.
RATIO = {9, 11, 13, 14, 16, 17}   # 비율 칸: 이웃 칸의 값과 한 덩어리로 붙어 인쇄된 곳이 있어 글자 단위로 읽는다
_REF = None


def columns(t):
    """20개 열의 x 범위. 머리행은 칸이 병합되어 있어 본문 행 → 둘째 머리행 → 첫 머리행 순으로 찾는다."""
    xs = []
    for k in range(NCOL):
        cell = next((r.cells[k] for r in list(t.rows[2:]) + [t.rows[1], t.rows[0]] if r.cells[k]), None)
        if cell is None:
            return None
        xs.append((cell[0], cell[2]))
    return xs


def cell_chars(chars, x0, x1, top, bottom):
    sel = [c for c in chars if x0 <= (c["x0"] + c["x1"]) / 2 < x1 and top <= (c["top"] + c["bottom"]) / 2 < bottom]
    sel.sort(key=lambda c: (round(c["top"] / 3), c["x0"]))
    return "".join(c["text"] for c in sel)


def is_target(text):
    return (len(text) >= 2 and len(text[0]) == NCOL
            and [clean(c) for c in text[0][:9]] == HEAD0 and [clean(c) for c in text[1][9:]] == SUB)


def ref_columns():
    global _REF
    if _REF is None:
        with pdfplumber.open(PDF) as pdf:
            for page in pdf.pages[4:12]:
                for t in page.find_tables():
                    if is_target(t.extract()) and columns(t):
                        _REF = columns(t)
                        return _REF
    return _REF


def parse_page(n):
    """한 쪽의 행 목록과 글자 배정 점검 결과(본문 글자 수, 어느 칸에도 들지 못한 글자 수)를 돌려준다."""
    with pdfplumber.open(PDF) as pdf:
        page = pdf.pages[n]
        rows, total, missed = [], 0, 0
        tables = page.find_tables()
        words = page.extract_words(keep_blank_chars=False) if tables else []
        chars = [c for c in page.chars if c["text"].strip()] if tables else []
        for t in tables:
            if not is_target(t.extract()):
                continue
            xs = columns(t) or ref_columns()
            body_top, body_bottom = t.rows[1].bbox[3], t.bbox[3]
            merged = [segments(page, words, xs[k], body_top, body_bottom) for k in range(3)]
            bands = []
            for r in t.rows[2:]:
                own = [c for c in r.cells[3:9] if c]
                if not own:
                    continue
                top, bottom = max(c[1] for c in own), min(c[3] for c in own)
                bands.append((top, bottom))
                mid = (top + bottom) / 2
                vals = [next((tx for a, b, tx in merged[k] if a <= mid <= b), "") for k in range(3)]
                vals += [cell_chars(chars, xs[k][0], xs[k][1], top, bottom) if k in RATIO
                         else cell_text(words, xs[k][0], xs[k][1], top, bottom, glue=k not in LOOSE) for k in range(3, NCOL)]
                d = dict(zip(FIELDS, vals))
                d["PDF쪽"] = n + 1
                rows.append(d)
            for w in words:
                cx, cy = (w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2
                if body_top < cy < body_bottom and xs[3][0] <= cx <= xs[NCOL - 1][1]:
                    total += 1
                    if not (any(a - 0.5 <= cx <= b + 0.5 for a, b in xs[3:]) and any(a - 0.5 <= cy <= b + 0.5 for a, b in bands)):
                        missed += 1
        return rows, total, missed


def main():
    with pdfplumber.open(PDF) as pdf:
        npages = len(pdf.pages)
    with ProcessPoolExecutor() as ex:
        pages = list(ex.map(parse_page, range(4, npages), chunksize=8))
    words_total = sum(p[1] for p in pages)
    words_missed = sum(p[2] for p in pages)

    rows, univ, region, campus = [], "", "", ""
    for prow, _, _ in pages:
        for r in prow:
            if r["대학명"] and r["대학명"] != univ:
                univ, region, campus = r["대학명"], "", ""
            r["대학명"] = univ
            region = r["지역"] or region
            campus = r["캠퍼스"] or campus
            r["지역"], r["캠퍼스"] = region, campus
            rows.append(r)

    # ---- 검증: 4-1 변환본과 대조 (4-4에는 모집인원 열이 없어 대학·전형명·모집단위의 존재만 대조한다) ----
    db = defaultdict(dict)                 # (대학,캠퍼스,시기,정원,전형명) → {모집단위: 인원합}
    by_adm = defaultdict(set)
    region_of, canon = {}, {}
    with open(OUT / "모집인원.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            k = (r["대학명"], r["캠퍼스"], r["모집시기"], r["정원구분"], norm(r["전형명"]))
            u = norm(r["모집단위"])
            db[k][u] = db[k].get(u, 0) + int(r["모집인원"])
            by_adm[k[2:]].add(k[:2])
            region_of[k[:2]] = r["지역"]
            canon[(r["대학명"], u)] = r["모집단위"]
    names = {k[0] for k in region_of}
    regions = set(region_of.values())

    def rejoin(parts, univ):
        """이름 안에 쉼표가 든 모집단위(예: '외식조리학부 외식,조리경영전공')가 쉼표에서 잘린 경우 4-1 표기에 맞춰 다시 잇는다."""
        out, i = [], 0
        while i < len(parts):
            if i + 1 < len(parts) and (univ, norm(parts[i])) not in canon and (univ, norm(parts[i] + "," + parts[i + 1])) in canon:
                out.append(parts[i] + "," + parts[i + 1])
                i += 2
            else:
                out.append(parts[i])
                i += 1
        return out

    def fits(key, units):
        ref = db.get(key)
        if ref is None:
            return None
        return "ok" if all(norm(u) in ref for u in units) else "units"

    stats, issues, fixes = Counter(), [], []
    for r in rows:
        r["비고"] = ""
        r["원문쪽"] = r["PDF쪽"] - PAGE_OFFSET
        groups = [(g, rejoin(us, r["대학명"])) for g, us in split_units(r["모집단위"])]
        units = [u for _, us in groups for u in us]
        r["계열"] = ",".join(dict.fromkeys(g for g, _ in groups if g))
        if not (r["모집시기"] in PERIODS and r["정원구분"] in ("정원내", "정원외")):
            r["대조"], r["모집단위목록"], r["4-1 모집인원 합"] = "형식오류", r["모집단위"], ""
        else:
            if r["대학명"] not in names:      # 대학명 칸에 지역 글자가 겹쳐 인쇄된 경우
                for g in regions:
                    if r["대학명"].endswith(g) and r["대학명"][:-len(g)] in names:
                        fixes.append({"쪽": r["PDF쪽"], "읽힌 값": r["대학명"], "바로잡음": r["대학명"][:-len(g)], "사유": "대학명 칸에 지역 글자가 겹쳐 인쇄됨"})
                        r["대학명"], r["지역"] = r["대학명"][:-len(g)], r["지역"] or g
                        break
            key = (r["대학명"], r["캠퍼스"], r["모집시기"], r["정원구분"], norm(r["전형명"]))
            res = fits(key, units)
            if res != "ok":
                # 원문의 이름 칸 병합이 잘못되어 다른 대학 이름 아래 인쇄된 행: 4-1에서 전형명·모집단위가 모두 맞는 대학이 하나뿐일 때만 그 대학으로 적는다
                cands = [uc for uc in by_adm.get(key[2:], ()) if fits(uc + key[2:], units) == "ok"]
                if len(cands) == 1:
                    u, c = cands[0]
                    r["비고"] = (f"원문(4-4) {r['원문쪽']}쪽에는 '{r['대학명']}' 이름 칸 아래 인쇄되어 있으나, 4-1에서 전형명·모집단위가 "
                                f"모두 일치하는 대학은 {u}뿐이라 {u}로 적음. 모집요강 확인 필요")
                    fixes.append({"쪽": r["PDF쪽"], "읽힌 값": r["대학명"], "바로잡음": u, "전형명": r["전형명"], "사유": "원문 이름 칸 병합 오류 추정(4-1 대조)"})
                    r["대학명"], r["캠퍼스"], r["지역"] = u, c, region_of[(u, c)]
                    key, res = (u, c) + key[2:], "fixed"
                elif len(cands) > 1:
                    r["비고"] = "4-1에서 전형명·모집단위가 맞는 대학이 여럿임: " + ", ".join(sorted(u for u, _ in cands)) + "."
            r["대조"] = {None: "4-1에 전형 없음", "units": "모집단위 불일치", "ok": "일치", "fixed": "일치(대학명 4-1 기준)"}[res]
            r["모집단위목록"] = " / ".join((g + ": " if g else "") + ", ".join(canon.get((r["대학명"], norm(u)), u) for u in us) for g, us in groups)
            r["4-1 모집인원 합"] = sum(db[key][norm(u)] for u in units) if res in ("ok", "fixed") else ""
        if not r["대조"].startswith("일치"):
            r["비고"] = (r["비고"] + " " if r["비고"] else "") + "4-1(전형별 모집인원)의 같은 대학에서 이 전형명·모집단위 조합을 찾지 못함. 원문 표기 불일치 가능성, 모집요강 확인 필요"
            issues.append({"쪽": r["PDF쪽"], "대학": r["대학명"], "캠퍼스": r["캠퍼스"], "시기": r["모집시기"], "정원": r["정원구분"],
                           "전형명": r["전형명"], "모집단위": r["모집단위목록"][:80], "문제": r["대조"]})
        stats[r["대조"]] += 1

    cols = ["대학명", "지역", "캠퍼스", "모집시기", "정원구분", "전형유형", "전형명", "계열", "모집단위목록", "4-1 모집인원 합",
            "활용지표", "국어_비율", "국어_과목", "수학_비율", "수학_과목", "영어_비율", "탐구_비율", "탐구_과목",
            "제2외국어한문_비율", "한국사_비율", "반영영역수", "세부내용", "4-1대조", "비고", "원문쪽", "PDF쪽"]
    with open(OUT / "수능반영.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([r.get(c if c != "4-1대조" else "대조", "") for c in cols])
    summary = {
        "원문": PDF.name, "자료기준일": "2026-10-20", "행수": len(rows), "대학수": len({r["대학명"] for r in rows}),
        "쪽번호 기준": "아래 '쪽'은 PDF 파일의 쪽 번호(인쇄된 쪽 번호 + 3)",
        "쪽범위": [min(r["PDF쪽"] for r in rows), max(r["PDF쪽"] for r in rows)] if rows else None,
        "표 본문 글자 수": words_total, "어느 칸에도 배정되지 않은 글자 수": words_missed,
        "모집시기별 행수": dict(Counter(r["모집시기"] for r in rows)),
        "활용지표별 행수": dict(Counter(r["활용지표"] for r in rows)),
        "반영영역수별 행수": dict(Counter(r["반영영역수"] for r in rows)),
        "세부내용 빈칸": sum(1 for r in rows if not r["세부내용"]),
        "4-1대조": dict(stats), "대학명 바로잡음": fixes, "문제목록": issues,
    }
    (OUT / "수능반영_검증.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("문제목록", "대학명 바로잡음")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
