"""대교협 「2028학년도 대학입학전형시행계획 주요사항(4-1) 전형별 모집인원」 PDF → CSV 변환.

원문 표의 한 행(대학·캠퍼스·모집시기·정원구분·전형유형·전형명)을 모집단위별로 펼쳐
data/2028/모집인원.csv 로 저장하고, 원문 '합계'·'소계' 값과 대조한 검증 결과를
data/2028/모집인원_검증.json 으로 남긴다.

사용법: python3 scripts/parse_4_1.py
"""
import csv
import json
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
PDF = ROOT / "sources/2028/kcue_자료집/2028학년도 대학입학전형시행계획 주요사항(4-1).pdf"
OUT = ROOT / "data/2028"
PAGE_OFFSET = 3          # PDF 파일의 쪽 번호 - 책에 인쇄된 쪽 번호 (표지·목차 3쪽). '원문쪽' 열은 인쇄된 쪽 번호다.
HEADER = ["대학명", "지역", "캠퍼스", "모집시기", "정원구분", "전형유형", "전형명", "모집단위별 모집인원", "합계"]


def clean(s):
    return (s or "").replace("\n", "").strip()


def words_in(words, x0, x1, top, bottom):
    """열 범위(x)와 행 범위(y) 안에 중심이 들어오는 글자들을 읽는 순서대로 이어 붙인다."""
    sel = [w for w in words
           if x0 - 1 <= (w["x0"] + w["x1"]) / 2 <= x1 + 1 and top - 0.5 <= (w["top"] + w["bottom"]) / 2 <= bottom + 0.5]
    sel.sort(key=lambda w: (round(w["top"]), w["x0"]))
    return "".join(w["text"] for w in sel)


def parse_page(n):
    """한 쪽을 읽어 행 목록을 돌려준다. 행 = dict(kind, page, cells..., y)."""
    with pdfplumber.open(PDF) as pdf:
        page = pdf.pages[n]
        tables = page.find_tables()
        if not tables:
            return []
        words = page.extract_words(keep_blank_chars=False)
        out = []
        for t in tables:
            text = t.extract()
            if not text or [clean(c) for c in text[0]] != HEADER:
                continue
            head = t.rows[0].cells
            name_x = (head[0][0], head[0][2])
            sum_x = (head[8][0], head[8][2])
            body_top = t.rows[1].bbox[1] if len(t.rows) > 1 else None
            body_bottom = t.rows[-1].bbox[3]
            # 대학명 칸은 세로로 병합되어 있어 글자의 y 위치로 블록에 귀속시킨다.
            names = [w for w in words
                     if body_top is not None and name_x[0] - 1 <= (w["x0"] + w["x1"]) / 2 <= name_x[1] + 1
                     and body_top <= (w["top"] + w["bottom"]) / 2 <= body_bottom]
            for i in range(1, len(t.rows)):
                r = t.rows[i]
                # 지역·캠퍼스 칸은 세로 병합되므로, 병합되지 않는 칸(모집시기~모집단위)으로 행 높이를 잡는다.
                own = [cell for cell in r.cells[3:8] if cell]
                if not own:
                    own = [cell for cell in r.cells if cell]
                top = max(cell[1] for cell in own)
                bottom = min(cell[3] for cell in own)
                c = [clean(v) for v in text[i]]
                out.append({
                    "page": n + 1, "top": top, "bottom": bottom,
                    "지역": c[1], "캠퍼스": c[2], "모집시기": c[3], "정원구분": c[4],
                    "전형유형": c[5], "전형명": c[6], "units": c[7],
                    "합계": words_in(words, sum_x[0], sum_x[1], top, bottom),
                    "names": [(w["text"], (w["top"] + w["bottom"]) / 2) for w in names],
                })
        return out


UNIT_RE = re.compile(r"(.+?):(\d+)(?:,|$)")


def split_units(s):
    """'학과A:3,학과B:5' → [('학과A',3),('학과B',5)] ; 해석되지 않은 꼬리는 rest 로 돌려준다."""
    res, pos = [], 0
    for m in UNIT_RE.finditer(s):
        if m.start() != pos:
            break
        res.append((m.group(1).strip(), int(m.group(2))))
        pos = m.end()
    return res, s[pos:]


def join_name(tokens):
    """대학명 칸의 글자를 줄(y) 순서로 이어 붙인다. 글자가 한 자씩 떨어져 두 줄로 인쇄된 쪽이 있어 y 로 줄을 먼저 나눈다."""
    lines = []
    for t, y in sorted(tokens, key=lambda v: v[1]):      # 안정 정렬: 같은 줄 안의 순서(x)는 유지
        if lines and abs(y - lines[-1][0]) < 4:
            lines[-1][1].append(t)
        else:
            lines.append((y, [t]))
    name = "".join("".join(ts) for _, ts in lines)
    m = re.fullmatch(r"(.+?)\1+", name)                  # 캠퍼스별로 이름 칸이 나뉘어 같은 이름이 거듭 인쇄된 쪽
    return m.group(1) if m else name


def main():
    with pdfplumber.open(PDF) as pdf:
        npages = len(pdf.pages)
    with ProcessPoolExecutor() as ex:
        pages = list(ex.map(parse_page, range(npages), chunksize=8))

    # 1) 쪽을 넘어 이어지는 행 합치기, 대학 블록(소계로 끝남) 나누기
    blocks, cur = [], {"rows": [], "names": [], "소계": None}
    for prow in pages:
        page_names = prow[0]["names"] if prow else []
        # 같은 쪽 안에서 소계 행의 y 로 구간을 나눠 대학명 글자를 귀속
        seg_start = prow[0]["top"] if prow else 0
        for r in prow:
            if r["지역"] == "소계":
                cur["names"].append(join_name([(t, y) for t, y in page_names if seg_start <= y <= r["bottom"]]))
                cur["소계"] = r["합계"]
                cur["소계쪽"] = r["page"]
                blocks.append(cur)
                cur = {"rows": [], "names": [], "소계": None}
                seg_start = r["bottom"]
                continue
            if not r["모집시기"] and cur["rows"]:
                # 앞쪽에서 넘어온 행의 나머지
                prev = cur["rows"][-1]
                for k in ("전형유형", "전형명", "units", "합계", "지역", "캠퍼스", "정원구분"):
                    if r[k] and (k in ("units", "전형명", "전형유형") or not prev[k]):
                        prev[k] += r[k]
                prev["이어짐"] = True
                continue
            cur["rows"].append(r)
        if prow:
            cur["names"].append(join_name([(t, y) for t, y in page_names if seg_start <= y <= prow[-1]["bottom"] + 1]))
    if cur["rows"]:
        blocks.append(cur)

    rows_out, plan_out, issues, pooled, summary, name_variants = [], [], [], [], [], []
    grand = 0
    for b in blocks:
        # 대학명은 쪽마다 반복 인쇄된다. 쪽별로 읽은 이름 가운데 가장 많이 나온 것을 쓴다.
        cands = Counter(n for n in b["names"] if n)
        univ = cands.most_common(1)[0][0] if cands else ""
        if len(cands) > 1:
            name_variants.append({"채택": univ, "쪽별로 읽힌 이름": dict(cands)})
        region = campus = ""
        total = 0
        parsed = []
        for r in b["rows"]:
            region = r["지역"] or region
            campus = r["캠퍼스"] or campus
            units, rest = split_units(r["units"])
            parsed.append((r, region, campus, units, rest))
        # 줄바꿈 때문에 띄어쓰기가 사라진 모집단위명은 같은 대학 안의 가장 흔한 표기로 맞춘다.
        variants = Counter(name for _, _, _, units, _ in parsed for name, _ in units)
        canon = {}
        for name, cnt in variants.items():
            k = name.replace(" ", "")
            best = canon.get(k)
            if best is None or (cnt, name.count(" ")) > (variants[best], best.count(" ")):
                canon[k] = name
        for r, region, campus, units, rest in parsed:
            units = [(canon[n.replace(" ", "")], v) for n, v in units]
            ssum = sum(v for _, v in units)
            try:
                stated = int(r["합계"].replace(",", ""))
            except ValueError:
                stated = None
            total += stated or 0
            note = ""
            if rest or stated is None or stated < ssum or (stated != ssum and r["정원구분"] != "정원외"):
                issues.append({"쪽": r["page"], "대학": univ, "전형명": r["전형명"], "원문합계": r["합계"],
                               "모집단위합": ssum, "해석못한부분": rest[:80]})
            elif stated != ssum:
                # 원문 일러두기: 모집단위별 인원을 지정하지 않고 전형 총 모집인원 범위에서 선발하는 정원외 전형
                note = "모집단위 합≠전형합계(정원외: 전형 총 모집인원 범위 내 선발)"
                pooled.append({"쪽": r["page"], "대학": univ, "전형명": r["전형명"], "원문합계": stated, "모집단위합": ssum})
            elif stated == 0:
                note = "수시 미충원 이월 선발 등(합계 0)"
            plan_out.append([univ, region, campus, r["모집시기"], r["정원구분"], r["전형유형"], r["전형명"],
                             stated, len(units), note, r["page"] - PAGE_OFFSET, r["page"]])
            for name, v in units:
                rows_out.append([univ, region, campus, r["모집시기"], r["정원구분"], r["전형유형"], r["전형명"],
                                 name, v, stated, note, r["page"] - PAGE_OFFSET, r["page"]])
        try:
            sub = int((b["소계"] or "").replace(",", ""))
        except ValueError:
            sub = None
        if sub != total or not univ:
            issues.append({"쪽": b.get("소계쪽"), "대학": univ, "소계원문": b["소계"], "행합계의합": total})
        summary.append({"대학": univ, "소계": sub, "전형수": len(b["rows"])})
        grand += total

    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "모집인원.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["대학명", "지역", "캠퍼스", "모집시기", "정원구분", "전형유형", "전형명", "모집단위", "모집인원",
                    "전형합계(원문)", "비고", "원문쪽", "PDF쪽"])
        w.writerows(rows_out)
    with open(OUT / "전형별_모집인원.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["대학명", "지역", "캠퍼스", "모집시기", "정원구분", "전형유형", "전형명", "전형합계(원문)",
                    "모집단위수", "비고", "원문쪽", "PDF쪽"])
        w.writerows(plan_out)
    report = {"원문": PDF.name, "자료기준일": "2026-10-20", "쪽수": npages, "대학수": len(blocks),
              "전형행수": len(plan_out), "모집단위행수": len(rows_out), "모집인원총합(대학 소계의 합)": grand,
              "대학 소계 일치": sum(1 for d in summary if d["소계"] is not None) - sum(1 for i in issues if "소계원문" in i),
              "오류건수": len(issues), "오류": issues, "대학명이 쪽마다 다르게 읽힌 경우": name_variants,
              "총원제 정원외 전형(모집단위 합≠전형합계, 원문 일러두기에 따른 정상)": len(pooled),
              "총원제 정원외 전형 목록": pooled, "대학별": summary}
    with open(OUT / "모집인원_검증.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print({k: v for k, v in report.items() if not isinstance(v, list)})
    for i in issues[:40]:
        print(i)
    return 0


if __name__ == "__main__":
    sys.exit(main())
