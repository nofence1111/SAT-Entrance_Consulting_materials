"""대학별 전형시행계획 PDF에서 '1~9등급' 점수표를 기계적으로 뽑아 data/2028/수능환산표_기계추출.csv 로 저장한다.

대학마다 표 모양이 달라 "어느 전형·모집단위의 표인지"를 프로그램이 판단하지 않는다.
대신 표 바로 앞의 원문 줄(표 앞 문맥)과 행 라벨을 그대로 함께 싣는다. 읽는 사람이 문맥과 원문 쪽을 보고 판단한다.

- 대상: 글자가 있는 PDF. 머리줄이 1~9등급(또는 1~9)인 표 가운데, 표 앞 문맥·행 라벨에 '영어' 또는 '한국사'가 나오는 것.
  (학생부 석차등급 9등급 환산표도 문맥에 두 낱말이 있으면 섞여 들어온다. `학생부문맥` 열로 표시한다.)
- 읽는 방법 두 가지를 모두 쓴다.
  ① 표 칸: pdfplumber 로 칸 단위로 읽는다. 가로로 합쳐진 칸(None)은 왼쪽 값으로 채우고 `합쳐진칸`에 표시한다.
  ② 글자 줄: 선이 없는 표는 머리줄 아래 줄에서 값을 읽는다. 값이 정확히 9개인 줄만 등급에 배정하고,
     9개가 아닌 줄은 등급 칸을 비운 채 `원문줄`만 싣는다(합쳐진 칸일 수 있어 배정하지 않음).
- 값은 원문 표기 그대로다. 풀이·계산하지 않는다. 전형시행계획 기준이므로 모집요강이 나오면 다시 대조해야 한다.
- 스캔본·hwp·hwpx 와, 이 방법으로 표를 찾지 못한 대학은 수능환산표_기계추출_검증.json 의 목록에 남긴다.

사용법: python3 scripts/build_hwansan_auto.py
"""
import csv
import json
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "sources/2028/대학별_전형시행계획"
OUT = ROOT / "data/2028"
NUM = re.compile(r"만점|[-−–]?\d+(?:\.\d+)?점?")
HEAD9 = re.compile(r"1\s*등급.*2\s*등급.*3\s*등급.*4\s*등급.*5\s*등급.*6\s*등급.*7\s*등급.*8\s*등급.*9\s*등급|(?<![\d.])1\s+2\s+3\s+4\s+5\s+6\s+7\s+8\s+9(?![\d.])")
NAESIN = re.compile(r"석차등급|학생부|교과성적|이수단위|이수학점|성취도")
G9 = [str(i) for i in range(1, 10)]


def cellnorm(c):
    return (c or "").replace("\n", "").replace(" ", "").replace("−", "-").replace("–", "-")


def area(label, ctx):
    """행 라벨 → 가까운 문맥 줄 순서로 '영어'/'한국사' 가운데 하나만 나오는 첫 곳을 따른다."""
    for where, text in [("행 라벨", label)] + [("문맥", c) for c in reversed(ctx)]:
        e, h = "영어" in text, "한국사" in text
        if e != h:
            return ("영어" if e else "한국사"), where
        if e and h:
            return "영어·한국사 함께 나옴(확인 필요)", where
    return "", ""


def parse(f):
    m = re.match(r"(.+?)\[(.+?)\]\[(.+?)\]", f.name)
    base = dict(대학명=m.group(1), 지역=m.group(2), 캠퍼스=m.group(3), 근거자료=f.name)
    rows = []
    with pdfplumber.open(f) as pdf:
        n = len(pdf.pages)
        chars = 0
        for pi in range(1, n + 1):
            text = subprocess.run(["pdftotext", "-layout", "-f", str(pi), "-l", str(pi), str(f), "-"], capture_output=True, text=True).stdout
            chars += len(text.strip())
            lines = text.splitlines()
            heads = [i for i, l in enumerate(lines) if HEAD9.search(l)]
            if not heads:
                continue
            page_ctx = lambda i: [x.strip()[:160] for x in lines[max(0, i - 14):i] if x.strip()][-6:]
            got = []                                   # 이 쪽에서 표 칸으로 읽은 값 묶음
            # ① 표 칸
            for t in pdf.pages[pi - 1].extract_tables():
                cols, label_carry = None, ""
                for r in t:
                    cells = [cellnorm(c) for c in r]
                    stripped = [c.replace("등급", "") for c in cells]
                    pos = [k for k, c in enumerate(stripped) if c in G9]
                    if [stripped[k] for k in pos] == G9:
                        cols, label_carry = pos, ""
                        continue
                    if cols is None or len(r) <= cols[-1]:
                        continue
                    raw = [r[k] for k in cols]
                    if all(c is None or not cellnorm(c) for c in raw):
                        continue
                    vals, last, merged = [], "", False
                    for c in raw:
                        if c is None or not cellnorm(c):
                            merged = True
                        else:
                            last = cellnorm(c)
                        vals.append(last)
                    label = " ".join(cellnorm(c) for k, c in enumerate(r) if k < cols[0] and c)
                    label_carry = label or label_carry
                    got.append((vals, label or label_carry, merged))
            # 표 칸으로 읽은 행의 문맥: 값이 같은 글자 줄을 찾아 그 위의 줄을 쓴다
            used = set()
            for vals, label, merged in got:
                sq = [v for k, v in enumerate(vals) if k == 0 or v != vals[k - 1]]
                at = next((j for j, l in enumerate(lines) if j not in used and [x.replace("−", "-").replace("–", "-") for x in NUM.findall(l)][-len(sq):] == sq
                           and len(NUM.findall(l)) >= len(sq)), None)
                if at is not None:
                    used.add(at)
                hd = max([h for h in heads if at is None or h <= at], default=heads[0])
                ctx = page_ctx(hd)
                rows.append(dict(base, PDF쪽=pi, 행라벨=label, 값=vals, 읽은방법="표 칸" + ("" if at is not None else "(같은 값의 글자 줄을 찾지 못함)"), 합쳐진칸="있음(왼쪽 값으로 채움)" if merged else "",
                                 문맥=ctx, 머리줄=lines[hd].strip()[:160], 원문줄=lines[at].strip()[:200] if at is not None else ""))
            # ② 글자 줄 (표 칸으로 읽히지 않은 것)
            for i in heads:
                for j in range(i + 1, min(i + 14, len(lines))):
                    if HEAD9.search(lines[j]):
                        break
                    if j in used:
                        continue
                    toks = [x.replace("−", "-").replace("–", "-") for x in NUM.findall(lines[j])]
                    if len(toks) < 2:
                        continue
                    label = NUM.sub("", lines[j]).strip(" ·:|")
                    label = re.sub(r"\s+", " ", label)
                    rows.append(dict(base, PDF쪽=pi, 행라벨=label, 값=toks if len(toks) == 9 else [""] * 9, 읽은방법="글자 줄" if len(toks) == 9 else "글자 줄(값이 9개가 아니어서 등급에 배정하지 않음)",
                                     합쳐진칸="", 문맥=page_ctx(i), 머리줄=lines[i].strip()[:160], 원문줄=lines[j].strip()[:200]))
    out = []
    for r in rows:
        a, where = area(r["행라벨"], r["문맥"] + [r["머리줄"]])
        if not a:
            continue
        r["영역추정"], r["영역근거"] = a, where
        r["학생부문맥"] = "있음" if NAESIN.search(" ".join(r["문맥"] + [r["행라벨"]])) else ""
        out.append(r)
    return f.name, n, chars, out


def main():
    files = sorted(SRC.iterdir())
    pdfs = [f for f in files if f.suffix == ".pdf"]
    with ProcessPoolExecutor() as ex:
        res = list(ex.map(parse, pdfs))
    cols = ["대학명", "지역", "캠퍼스", "PDF쪽", "영역추정", "영역근거", "행라벨", *[f"{i}등급" for i in range(1, 10)], "읽은방법", "합쳐진칸", "학생부문맥", "표 앞 문맥(원문)", "머리줄(원문)", "원문줄", "근거자료"]
    rows = [r for _, _, _, rs in res for r in rs]
    with open(OUT / "수능환산표_기계추출.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in rows:
            w.writerow([r["대학명"], r["지역"], r["캠퍼스"], r["PDF쪽"], r["영역추정"], r["영역근거"], r["행라벨"], *r["값"], r["읽은방법"], r["합쳐진칸"], r["학생부문맥"],
                        " / ".join(r["문맥"]), r["머리줄"], r["원문줄"], r["근거자료"]])
    scan = [name for name, n, chars, _ in res if chars / n < 300]
    none = [name for name, n, chars, rs in res if not rs and name not in scan]
    summary = {
        "기준": "대학별 2028학년도 대학입학전형시행계획(1차수). 모집요강 발표 후 재대조 필요",
        "파일 수": {"PDF": len(pdfs), "hwp": sum(f.suffix == ".hwp" for f in files), "hwpx": sum(f.suffix == ".hwpx" for f in files)},
        "행수": len(rows), "표가 뽑힌 파일 수": sum(1 for _, _, _, rs in res if rs),
        "읽은방법": dict(Counter(r["읽은방법"] for r in rows)), "영역추정": dict(Counter(r["영역추정"] for r in rows)),
        "합쳐진 칸이 있는 행": sum(1 for r in rows if r["합쳐진칸"]), "학생부 문맥이 있는 행": sum(1 for r in rows if r["학생부문맥"]),
        "처리하지 못한 파일": {"스캔본(글자 없음)": scan, "hwp·hwpx": [f.name for f in files if f.suffix != ".pdf"], "글자 PDF인데 해당 표를 찾지 못함": none},
    }
    (OUT / "수능환산표_기계추출_검증.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "처리하지 못한 파일"}, ensure_ascii=False, indent=1))
    print({k: len(v) for k, v in summary["처리하지 못한 파일"].items()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
