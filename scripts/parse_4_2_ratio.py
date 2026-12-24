"""대교협 「2028학년도 대학입학전형시행계획 주요사항(4-2)」 중 '전형별 전형요소 반영비율' 표 → CSV 변환.

원문 표의 한 행(대학·전형·모집단위 묶음·선발 단계)을 그대로 한 행으로 옮겨 data/2028/전형요소.csv 로 저장하고,
4-1 변환본(모집인원.csv)과 대조한 검증 결과를 data/2028/전형요소_검증.json 으로 남긴다.

- 단계별 전형은 원문대로 1단계 행과 2단계 행이 따로 있다. 1단계 행의 '선발비율(%)'은 모집인원 대비 1단계 선발 배수(예: 400 = 4배수)이며,
  모집인원이 비어 있는 행은 원문도 비어 있다(같은 전형·모집단위의 다른 단계 행에 적혀 있다).
- 모든 칸을 글자 좌표(열의 x 범위 × 가로선으로 나눈 y 범위)로 읽는다. 세로로 병합된 칸은 걸쳐 있는 모든 행에 같은 값을 준다.
- 줄바꿈으로 나뉜 글자는 붙여 읽는다(글자는 그대로, 띄어쓰기는 원문과 다를 수 있다).
- 비율 값은 원문에 적힌 글자 그대로 옮기며 계산하지 않는다.

사용법: python3 scripts/parse_4_2_ratio.py
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pdfplumber

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_4_2_min import PAGE_OFFSET, PDF, PERIODS, cell_text, clean, norm, segments, split_units  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data/2028"
HEAD0 = ["대학명", "지역", "캠퍼스", "모집시기", "정원구분", "전형유형", "전형명", "모집단위", "모집인원", "선발방법", "선발비율(%)", "전형요소 반영비율(%)"]
SUB = ["학생부", "수능", "면접", "논술", "1단계성적", "실기", "서류", "기타"]
ELEMS = ["학생부", "수능", "면접", "논술", "1단계성적", "실기", "서류", "기타"]
FIELDS = ["대학명", "지역", "캠퍼스", "모집시기", "정원구분", "전형유형", "전형명", "모집단위", "모집인원", "선발방법", "선발비율"] + ELEMS
LAST_PAGE = 462           # 이 표가 끝나는 쪽 다음(0부터 셈). 그 뒤는 '최저학력기준' 표다.
_REF = None


def columns(t):
    xs = []
    for k in range(19):
        cell = next((r.cells[k] for r in list(t.rows[2:]) + [t.rows[1], t.rows[0]] if r.cells[k]), None)
        if cell is None:
            return None
        xs.append((cell[0], cell[2]))
    return xs


def ref_columns():
    global _REF
    if _REF is None:
        with pdfplumber.open(PDF) as pdf:
            _REF = columns(pdf.pages[200].find_tables()[0])
    return _REF


def parse_page(n):
    with pdfplumber.open(PDF) as pdf:
        page = pdf.pages[n]
        rows, total, used = [], 0, 0
        words = page.extract_words(keep_blank_chars=False)
        for t in page.find_tables():
            text = t.extract()
            if len(text) < 2 or len(text[0]) != 19:
                continue
            if [clean(c) for c in text[0][:12]] != HEAD0 or [clean(c) for c in text[1][11:]] != SUB:
                continue
            xs = columns(t) or ref_columns()
            body_top, body_bottom = t.rows[1].bbox[3], t.bbox[3]
            inside = [w for w in words if t.bbox[0] - 1 <= (w["x0"] + w["x1"]) / 2 <= t.bbox[2] + 1 and body_top - 0.5 <= (w["top"] + w["bottom"]) / 2 <= body_bottom + 0.5]
            total += sum(len(w["text"]) for w in inside)
            segs = [segments(page, words, xs[k], body_top, body_bottom) for k in range(19)]
            seen = set()
            for r in t.rows[2:]:
                own = [c for c in r.cells[8:19] if c]
                if not own:
                    continue
                top, bottom = max(c[1] for c in own), min(c[3] for c in own)
                mid = (top + bottom) / 2
                d = {"원문쪽": n + 1}
                for k, key in enumerate(FIELDS):
                    seg = next(((a, b, tx) for a, b, tx in segs[k] if a <= mid <= b), None)
                    d[key] = seg[2] if seg else ""
                    if seg and (k, seg[0]) not in seen:      # 병합 칸의 글자는 한 번만 센다
                        seen.add((k, seg[0]))
                        used += len(seg[2])
                rows.append(d)
        return rows, total, used


def main():
    with ProcessPoolExecutor() as ex:
        pages = list(ex.map(parse_page, range(4, LAST_PAGE), chunksize=8))
    total, used = sum(p[1] for p in pages), sum(p[2] for p in pages)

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

    # ---- 검증: 4-1 변환본과 대조 ----
    db = defaultdict(lambda: defaultdict(list))
    totals = defaultdict(lambda: defaultdict(set))    # 4-1의 '전형합계(원문)': 전형 전체 모집인원(모집단위별 인원을 따로 정하지 않은 전형 등)
    by_adm = defaultdict(set)
    region_of, canon = {}, {}
    with open(OUT / "모집인원.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            k = (r["대학명"], r["캠퍼스"], r["모집시기"], r["정원구분"], norm(r["전형명"]))
            db[k][norm(r["모집단위"])].append(int(r["모집인원"]))
            if r["전형합계(원문)"].replace(",", "").isdigit():
                totals[k][norm(r["모집단위"])].add(int(r["전형합계(원문)"].replace(",", "")))
            by_adm[k[2:]].add(k[:2])
            region_of[k[:2]] = r["지역"]
            canon[(r["대학명"], norm(r["모집단위"]))] = r["모집단위"]
    names, regions = {k[0] for k in region_of}, set(region_of.values())
    order = list(dict.fromkeys(r["대학명"] for r in rows))
    before = {u: (order[i - 1] if i else "") for i, u in enumerate(order)}     # 원문에서 바로 앞에 실린 대학
    strip = lambda t: t.replace("(", "").replace(")", "")
    loose, raw_adm = defaultdict(set), {}                                       # 괄호 표기만 다른 전형명(닫는 괄호 누락 등)을 찾기 위한 색인
    with open(OUT / "모집인원.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            k = (r["대학명"], r["캠퍼스"], r["모집시기"], r["정원구분"], norm(r["전형명"]))
            loose[k[:4] + (strip(k[4]),)].add(k)
            raw_adm[k] = r["전형명"]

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

    def fits(key, units, cnt):
        ref = db.get(key)
        if ref is None:
            return None
        if any(norm(u) not in ref for u in units):
            return "units"
        if cnt is None:
            return "nocount"
        if sum(sum(ref[norm(u)]) for u in units) == cnt:
            return "ok"
        if len(units) == 1 and len(ref[norm(units[0])]) > 1 and cnt in ref[norm(units[0])]:
            return "split"
        if any(cnt in totals[key][norm(u)] for u in units):
            return "total"
        return "count"

    stats, issues, fixes = Counter(), [], []
    for r in rows:
        r["비고"], r["대조"] = "", ""
        groups = split_units(r["모집단위"])
        r["_groups"] = groups
        units = [u for _, us in groups for u in us]
        r["계열"] = ",".join(dict.fromkeys(g for g, _ in groups if g))
        raw = r["모집인원"].replace(",", "")
        if not (r["모집시기"] in PERIODS and r["정원구분"] in ("정원내", "정원외") and (raw == "" or raw.isdigit())):
            r["대조"] = "형식오류"
            r["모집단위목록"] = r["모집단위"]
            continue
        cnt = int(raw) if raw else None
        if r["대학명"] not in names:
            for g in regions:
                if r["대학명"].endswith(g) and r["대학명"][:-len(g)] in names:
                    fixes.append({"쪽": r["원문쪽"], "읽힌 값": r["대학명"], "바로잡음": r["대학명"][:-len(g)], "사유": "대학명 칸에 지역 글자가 겹쳐 인쇄됨"})
                    r["대학명"], r["지역"] = r["대학명"][:-len(g)], r["지역"] or g
                    break
        key = (r["대학명"], r["캠퍼스"], r["모집시기"], r["정원구분"], norm(r["전형명"]))
        groups = [(g, rejoin(us, r["대학명"])) for g, us in groups]
        units = [u for _, us in groups for u in us]
        res = fits(key, units, cnt)
        if res is None:
            alt = loose.get(key[:4] + (strip(key[4]),), set())
            if len(alt) == 1 and fits(next(iter(alt)), units, cnt) not in (None, "units"):
                key = next(iter(alt))
                res = fits(key, units, cnt)
                r["비고"] = f"전형명의 괄호 표기가 자료마다 다름: 4-2 '{r['전형명']}', 4-1 '{raw_adm[key]}'. 같은 전형으로 보고 대조함."
        if res in (None, "units"):
            good = ("ok", "split", "total") if cnt is not None else ("nocount",)
            # 앞 대학의 마지막 행들이 다음 대학 이름 칸 아래 인쇄된 경우만 바로잡는다(바로 앞에 실린 대학으로만).
            cands = [uc for uc in by_adm.get(key[2:], ()) if uc[0] == before.get(r["대학명"]) and fits(uc + key[2:], units, cnt) in good]
            if len(cands) > 1:
                r["비고"] = "4-1에서 전형명·모집단위" + ("·인원" if cnt is not None else "") + "이 맞는 대학이 여럿임: " + ", ".join(sorted(u for u, _ in cands)) + "."
            if len(cands) == 1:
                u, c = cands[0]
                r["비고"] = (f"원문(4-2) {r['원문쪽'] - PAGE_OFFSET}쪽에는 '{r['대학명']}' 이름 칸 아래 인쇄되어 있으나, 4-1에서 전형명·모집단위" + ("·인원" if cnt is not None else "")
                           + f"이 일치하는 대학은 {u}뿐이라 {u}로 적음. 모집요강 확인 필요")
                fixes.append({"쪽": r["원문쪽"], "읽힌 값": r["대학명"], "바로잡음": u, "전형명": r["전형명"], "사유": "원문 이름 칸 병합 오류 추정(4-1 대조)"})
                r["대학명"], r["캠퍼스"], r["지역"] = u, c, region_of[(u, c)]
                key = (u, c) + key[2:]
                res = fits(key, units, cnt)
                r["보정"] = True
        r["모집단위목록"] = " / ".join((g + ": " if g else "") + ", ".join(canon.get((r["대학명"], norm(u)), u) for u in us) for g, us in groups)
        r["대조"] = {None: "4-1에 전형 없음", "units": "모집단위 불일치", "count": "인원 불일치", "ok": "일치", "split": "일치(같은 모집단위가 여러 행으로 나뉨)",
                   "total": "일치(4-1의 전형 총 모집인원과 같음)", "nocount": "일치(인원 칸 빈 행: 전형·모집단위만 대조)"}[res]
        r["_key"], r["_cnt"] = key, cnt
    # 한 전형이 여러 행으로 나뉘어 적힌 경우: 그 전형의 4-2 인원 합이 4-1의 전형 총 모집인원(또는 모집단위별 인원의 합)과 같으면 일치로 본다
    whole = defaultdict(int)
    for r in rows:
        if r.get("_cnt") is not None:
            whole[r["_key"]] += r["_cnt"]
    for r in rows:
        if r["대조"] == "인원 불일치":
            ref = db[r["_key"]]
            cand = {sum(sum(v) for v in ref.values())} | {t for v in totals[r["_key"]].values() for t in v}
            if whole[r["_key"]] in cand:
                r["대조"] = "일치(전형의 행 인원 합이 4-1의 전형 전체 인원과 같음)"
        if r["대조"].startswith("일치") and r.get("보정"):
            r["대조"] += " · 대학명 4-1 기준"
    for r in rows:
        if not r["대조"].startswith("일치"):
            r["비고"] = (r["비고"] + " " if r["비고"] else "") + "4-1(전형별 모집인원)의 같은 대학에서 이 전형명·모집단위·인원 조합을 찾지 못함. 원문 표기 불일치 가능성, 모집요강 확인 필요"
            issues.append({"쪽": r["원문쪽"], "대학": r["대학명"], "캠퍼스": r["캠퍼스"], "시기": r["모집시기"], "정원": r["정원구분"],
                           "전형명": r["전형명"], "모집단위": r["모집단위목록"][:80], "4-2 인원": r["모집인원"], "문제": r["대조"]})
        stats[r["대조"].split(" · ")[0]] += 1

    cols = ["대학명", "지역", "캠퍼스", "모집시기", "정원구분", "전형유형", "전형명", "계열", "모집단위목록", "모집인원", "선발방법", "선발비율"] \
        + ["비율_" + x for x in ELEMS] + ["4-1대조", "비고", "원문쪽", "PDF쪽"]
    with open(OUT / "전형요소.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            r["PDF쪽"], r["원문쪽"] = r["원문쪽"], r["원문쪽"] - PAGE_OFFSET
            w.writerow([r.get({"4-1대조": "대조"}.get(c, c[3:] if c.startswith("비율_") else c), "") for c in cols])
    num = lambda s: float(s) if s.replace(".", "", 1).isdigit() else None
    odd = [r for r in rows if any(r[x] and num(r[x]) is None for x in ELEMS + ["선발비율"])]
    sums = Counter()
    for r in rows:
        v = [num(r[x]) for x in ELEMS if r[x]]
        sums["합 100" if v and None not in v and abs(sum(v) - 100) < 0.01 else ("비율 칸 모두 빈 행" if not v else "합이 100이 아닌 행")] += 1
    summary = {
        "원문": PDF.name, "행수": len(rows), "대학수": len({r["대학명"] for r in rows}),
        "쪽번호 기준": "아래 '쪽'은 PDF 파일의 쪽 번호(인쇄된 쪽 번호 + 3)",
        "쪽범위": [min(r["PDF쪽"] for r in rows), max(r["PDF쪽"] for r in rows)] if rows else None,
        "표 본문 글자 수": total, "칸에 배정된 글자 수": used,
        "선발방법": dict(Counter(r["선발방법"] for r in rows)), "모집인원 칸이 빈 행": sum(1 for r in rows if not r["모집인원"]),
        "전형요소 비율의 합": dict(sums), "숫자가 아닌 비율 값이 있는 행": len(odd),
        "4-1대조": dict(stats), "대학명 바로잡음": fixes, "문제목록": issues,
    }
    (OUT / "전형요소_검증.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("문제목록", "대학명 바로잡음")}, ensure_ascii=False, indent=1))
    print("대학명 바로잡음", len(fixes), "문제", len(issues))
    return 0


if __name__ == "__main__":
    sys.exit(main())
