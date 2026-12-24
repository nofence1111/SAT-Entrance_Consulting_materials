"""대교협 「2028학년도 대학입학전형시행계획 주요사항(4-3)」 '학생부 반영방법' 표 → CSV 변환.

원문 표의 한 행(대학·전형·모집단위 묶음)을 그대로 한 행으로 옮겨 data/2028/학생부반영.csv 로 저장하고,
4-1 변환본(모집인원.csv)과 대조한 검증 결과를 data/2028/학생부반영_검증.json 으로 남긴다.

- 열: 대학교, 지역, 캠퍼스, 모집시기, 전형유형, 전형명, 모집단위, 모집인원, 반영과목, 반영교과 상세 및 반영방법, 점수산출 활용지표.
  원문에 정원구분 열이 없어, 4-1에서 같은 대학·시기·전형명·모집단위를 찾아 `정원구분(4-1 기준)` 열에 적는다(못 찾으면 빈칸).
- 모든 칸을 글자 좌표(열의 x 범위 × 가로선으로 나눈 y 범위)로 읽는다. 세로로 병합된 칸은 걸쳐 있는 모든 행에 같은 값을 준다.
- 한 행이 쪽을 넘어가면(다음 쪽 첫 행 또는 이 쪽 마지막 행의 모집시기·전형명 칸이 비어 있음) 앞뒤 조각을 이어 붙인다.
- 긴 글(반영과목, 상세 및 반영방법, 활용지표)은 줄이 칸 폭을 꽉 채웠으면 다음 줄과 붙이고 아니면 띄운다.
  따라서 띄어쓰기·줄바꿈은 원문과 다를 수 있다(글자는 그대로). 값을 풀이하거나 계산하지 않는다.

사용법: python3 scripts/parse_4_3.py
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pdfplumber

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_4_2_min import PAGE_OFFSET, PERIODS, clean, norm, split_units, spread  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PDF = ROOT / "sources/2028/kcue_자료집/2028학년도 대학입학전형시행계획 주요사항(4-3).pdf"
OUT = ROOT / "data/2028"
HEAD = ["대학교", "지역", "캠퍼스", "모집시기", "전형유형", "전형명", "모집단위", "모집인원", "반영과목", "반영교과 상세및 반영방법", "점수산출활용지표"]
FIELDS = ["대학명", "지역", "캠퍼스", "모집시기", "전형유형", "전형명", "모집단위", "모집인원", "반영과목", "상세및반영방법", "활용지표"]
LONG = {8, 9, 10}            # 띄어쓰기를 살려 읽는 열
KEYS = ["모집시기", "전형유형", "전형명", "모집단위", "모집인원"]


def read(words, x0, x1, top, bottom, glue):
    """칸 안의 글자 → (글, 마지막 줄이 칸 폭을 꽉 채웠는가, 글자 수)."""
    sel = [w for w in words if x0 - 0.5 <= (w["x0"] + w["x1"]) / 2 <= x1 + 0.5 and top - 0.5 <= (w["top"] + w["bottom"]) / 2 <= bottom + 0.5]
    if not sel:
        return "", False, 0
    sel.sort(key=lambda w: (w["top"], w["x0"]))
    lines = []
    for w in sel:
        if lines and abs(w["top"] - lines[-1][0]["top"]) < 3:
            lines[-1].append(w)
        else:
            lines.append([w])
    out, full = "", False
    for i, line in enumerate(lines):
        line.sort(key=lambda w: w["x0"])
        text = (" " if not glue and not spread(line) else "").join(w["text"] for w in line)
        out += ("" if (i == 0 or glue or full) else " ") + text
        size = line[-1]["bottom"] - line[-1]["top"]
        full = (x1 - line[-1]["x1"]) < size * 1.2
    return out, full, sum(len(w["text"]) for w in sel)


def bands(page, x, top, bottom):
    """이 열을 가로지르는 가로선으로 나눈 y 범위들."""
    ys = {round(top, 1), round(bottom, 1)}
    for e in page.edges:
        if e["orientation"] == "h" and e["x0"] <= x[0] + 3 and e["x1"] >= x[1] - 3 and top - 1 <= e["top"] <= bottom + 1:
            ys.add(round(e["top"], 1))
    ys = sorted(ys)
    ys = [y for i, y in enumerate(ys) if i == 0 or y - ys[i - 1] > 1.5]
    return list(zip(ys, ys[1:]))


def parse_page(n):
    with pdfplumber.open(PDF) as pdf:
        page = pdf.pages[n]
        rows, total, used = [], 0, 0
        for t in page.find_tables():
            if len(t.rows) < 2 or len(t.rows[0].cells) != 11 or any(c is None for c in t.rows[0].cells):
                continue
            words = page.extract_words(keep_blank_chars=False)
            xs = [(c[0], c[2]) for c in t.rows[0].cells]
            head_top, head_bottom = t.rows[0].bbox[1], t.rows[0].bbox[3]
            if [read(words, x0, x1, head_top, head_bottom, True)[0] for x0, x1 in xs] != [h.replace(" ", "") for h in HEAD]:
                continue
            body_bottom = t.bbox[3]
            total += sum(len(w["text"]) for w in words if xs[0][0] - 1 <= (w["x0"] + w["x1"]) / 2 <= xs[-1][1] + 1
                         and head_bottom - 0.5 <= (w["top"] + w["bottom"]) / 2 <= body_bottom + 0.5)
            cols = []
            for k in range(11):
                cols.append([(a, b) + read(words, xs[k][0], xs[k][1], a, b, k not in LONG) for a, b in bands(page, xs[k], head_bottom, body_bottom)])
                used += sum(c[4] for c in cols[k])
            for a, b in bands(page, xs[7], head_bottom, body_bottom):       # 행 = 모집인원 열의 칸
                mid = (a + b) / 2
                d = {"원문쪽": n + 1, "_full": {}, "_seg": {}}
                for k, key in enumerate(FIELDS):
                    seg = next((c for c in cols[k] if c[0] <= mid <= c[1]), None)
                    d[key] = seg[2] if seg else ""
                    d["_full"][key] = seg[3] if seg else False
                    d["_seg"][key] = (n, k, seg[0]) if seg else None
                rows.append(d)
        return rows, total, used


def main():
    with pdfplumber.open(PDF) as pdf:
        npages = len(pdf.pages)
    with ProcessPoolExecutor() as ex:
        pages = list(ex.map(parse_page, range(4, npages), chunksize=16))
    total, used = sum(p[1] for p in pages), sum(p[2] for p in pages)

    # ---- 쪽을 넘어간 행 잇기 ----
    # 조각 = 모집시기·전형유형·모집인원 칸이 모두 빈 행(전형명·모집단위·긴 글의 뒷부분만 있음)
    TEXT = ("전형명", "모집단위", "반영과목", "상세및반영방법", "활용지표")
    tight = {"전형명", "모집단위"}             # 공백 없이 읽는 열은 그대로 붙인다

    def glue(a, b, key, full):
        return a + ("" if (key in tight or full or not a or not b) else " ") + b

    rows, joined = [], 0
    carry = None                                  # 앞쪽 마지막 행이 조각이면 다음 쪽 첫 행 앞에 붙인다
    for prow, _, _ in pages:
        for i, r in enumerate(prow):
            if carry is not None:
                for key in TEXT:
                    r[key] = glue(carry[key], r[key], key, carry["_full"][key])
                for key in ("대학명", "지역", "캠퍼스"):
                    r[key] = r[key] or carry[key]
                r["원문쪽"] = carry["원문쪽"]
                carry, joined = None, joined + 1
            headless = not (r["모집시기"] or r["전형유형"] or r["모집인원"])
            if headless and i == 0 and rows:      # 쪽 맨 위의 조각 → 앞 행에 잇는다
                prev = rows[-1]
                for key in TEXT:
                    if r[key] and r["_seg"][key] != prev["_seg"][key]:
                        prev[key] = glue(prev[key], r[key], key, prev["_full"][key])
                        prev["_full"][key] = r["_full"][key]
                joined += 1
                continue
            if headless and i == len(prow) - 1:   # 쪽 맨 아래의 조각 → 다음 쪽 첫 행 앞에 잇는다
                carry = r
                continue
            rows.append(r)

    univ, region, campus = "", "", ""
    for r in rows:
        if r["대학명"] and r["대학명"] != univ:
            univ, region, campus = r["대학명"], "", ""
        r["대학명"] = univ
        region = r["지역"] or region
        campus = r["캠퍼스"] or campus
        r["지역"], r["캠퍼스"] = region, campus

    # ---- 검증: 4-1 변환본과 대조 ----
    strip = lambda t: t.replace("(", "").replace(")", "")
    db = defaultdict(lambda: defaultdict(list))
    totals = defaultdict(lambda: defaultdict(set))
    loose, raw_adm, canon, names = defaultdict(set), {}, {}, set()
    with open(OUT / "모집인원.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            k = (r["대학명"], r["캠퍼스"], r["모집시기"], r["정원구분"], norm(r["전형명"]))
            db[k][norm(r["모집단위"])].append(int(r["모집인원"]))
            if r["전형합계(원문)"].replace(",", "").isdigit():
                totals[k][norm(r["모집단위"])].add(int(r["전형합계(원문)"].replace(",", "")))
            loose[k[:4] + (strip(k[4]),)].add(k)
            raw_adm[k] = r["전형명"]
            canon[(r["대학명"], norm(r["모집단위"]))] = r["모집단위"]
            names.add(r["대학명"])

    def rejoin(parts, univ):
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

    rank = {"ok": 0, "split": 1, "total": 2, "nocount": 3, "count": 4, "units": 5, None: 6}
    label = {None: "4-1에 전형 없음", "units": "모집단위 불일치", "count": "인원 불일치", "ok": "일치", "split": "일치(같은 모집단위가 여러 행으로 나뉨)",
             "total": "일치(4-1의 전형 총 모집인원과 같음)", "nocount": "일치(인원 칸 빈 행: 전형·모집단위만 대조)"}
    stats, issues, odd = Counter(), [], []
    for r in rows:
        r["비고"], r["정원구분"] = "", ""
        raw = r["모집인원"].replace(",", "")
        groups = split_units(r["모집단위"])
        r["계열"] = ",".join(dict.fromkeys(g for g, _ in groups if g))
        if not (r["대학명"] in names and r["모집시기"] in PERIODS and (raw == "" or raw.isdigit())):
            r["대조"], r["모집단위목록"] = "형식오류", r["모집단위"]
        else:
            cnt = int(raw) if raw else None
            groups = [(g, rejoin(us, r["대학명"])) for g, us in groups]
            units = [u for _, us in groups for u in us]
            best = (rank[None], None, "")
            for quota in ("정원내", "정원외"):
                key = (r["대학명"], r["캠퍼스"], r["모집시기"], quota, norm(r["전형명"]))
                note = ""
                if key not in db:
                    alt = loose.get(key[:4] + (strip(key[4]),), set())
                    if len(alt) == 1:
                        key = next(iter(alt))
                        note = f"전형명의 괄호 표기가 자료마다 다름: 4-3 '{r['전형명']}', 4-1 '{raw_adm[key]}'. 같은 전형으로 보고 대조함."
                res = fits(key, units, cnt)
                if rank[res] < best[0]:
                    best = (rank[res], res, quota, note)
            res = best[1]
            if res is not None:
                r["정원구분"] = best[2]
                r["비고"] = best[3]
            r["대조"] = label[res]
            r["모집단위목록"] = " / ".join((g + ": " if g else "") + ", ".join(canon.get((r["대학명"], norm(u)), u) for u in us) for g, us in groups)
        if not r["대조"].startswith("일치"):
            r["비고"] = (r["비고"] + " " if r["비고"] else "") + "4-1(전형별 모집인원)의 같은 대학에서 이 전형명·모집단위·인원 조합을 찾지 못함. 원문 표기 불일치 가능성, 모집요강 확인 필요"
            issues.append({"쪽": r["원문쪽"], "대학": r["대학명"], "캠퍼스": r["캠퍼스"], "시기": r["모집시기"], "전형명": r["전형명"],
                           "모집단위": r["모집단위목록"][:80], "4-3 인원": r["모집인원"], "문제": r["대조"]})
        stats[r["대조"]] += 1
        # 괄호 짝: 반영과목은 '전학년[국어{…(…)}]' 꼴이라 쪽을 넘어가며 잘리면 짝이 맞지 않는다
        s = r["반영과목"] + r["모집단위"]
        if any(s.count(a) != s.count(b) for a, b in ("[]", "{}", "()")):
            odd.append({"쪽": r["원문쪽"], "대학": r["대학명"], "전형명": r["전형명"], "모집단위": r["모집단위목록"][:40], "끝": s[-30:]})
            r["비고"] = (r["비고"] + " " if r["비고"] else "") + "반영과목 또는 모집단위 칸의 괄호 짝이 맞지 않음(원문 표기 또는 쪽 넘김). 원문 확인 필요"

    cols = ["대학명", "지역", "캠퍼스", "모집시기", "정원구분(4-1 기준)", "전형유형", "전형명", "계열", "모집단위목록", "모집인원",
            "활용지표", "상세및반영방법", "반영과목", "4-1대조", "비고", "원문쪽", "PDF쪽"]
    with open(OUT / "학생부반영.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            r["PDF쪽"], r["원문쪽"] = r["원문쪽"], r["원문쪽"] - PAGE_OFFSET
            w.writerow([r.get({"4-1대조": "대조", "정원구분(4-1 기준)": "정원구분"}.get(c, c), "") for c in cols])
    summary = {
        "원문": PDF.name, "행수": len(rows), "대학수": len({r["대학명"] for r in rows}),
        "쪽번호 기준": "아래 '쪽'은 PDF 파일의 쪽 번호(인쇄된 쪽 번호 + 3)",
        "쪽범위": [min(r["PDF쪽"] for r in rows), max(r["PDF쪽"] for r in rows)] if rows else None,
        "표 본문 글자 수": total, "칸에 배정된 글자 수": used, "쪽을 넘어가 이어 붙인 조각 수": joined,
        "CSV에 실린 글자 수(공백 제외, 병합 칸은 행마다 반복)": sum(len(r[k].replace(" ", "")) for r in rows for k in FIELDS[3:]),
        "빈칸": {k: sum(1 for r in rows if not r[k]) for k in ("모집인원", "반영과목", "상세및반영방법", "활용지표")},
        "활용지표 상위": dict(Counter(r["활용지표"] for r in rows).most_common(12)),
        "정원구분(4-1 기준)": dict(Counter(r["정원구분"] or "(못 찾음)" for r in rows)),
        "반영과목·모집단위 괄호 짝이 맞지 않는 행": len(odd), "괄호 목록": odd[:200],
        "4-1대조": dict(stats), "문제목록": issues[:400],
    }
    (OUT / "학생부반영_검증.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("문제목록", "괄호 목록")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
