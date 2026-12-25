"""대학별 전형시행계획 PDF에서 '1~9등급' 점수표를 기계적으로 뽑아 data/2028/수능환산표_기계추출.csv 로 저장한다.

대학마다 표 모양이 달라 "어느 전형·모집단위의 표인지"를 프로그램이 판단하지 않는다.
대신 표 바로 앞의 원문 줄(표 앞 문맥)과 행 라벨을 그대로 함께 싣는다. 읽는 사람이 문맥과 원문 쪽을 보고 판단한다.

- 대상: 글자가 있는 PDF. 머리줄이 1~9등급(또는 1~9)인 표 가운데, 표 앞 문맥·행 라벨에 '영어' 또는 '한국사'가 나오는 것.
  (학생부 석차등급 9등급 환산표도 문맥에 두 낱말이 있으면 섞여 들어온다. `학생부문맥` 열로 표시한다.)
- 머리줄 아래 글자 줄에서 값을 읽는다. 값이 정확히 9개인 줄만 등급에 배정한다.
  9개가 아닌 줄은 합쳐진 칸일 수 있어 등급 칸을 비운 채 `원문줄`만 싣는다(배정하지 않음).
  pdfplumber 로 읽은 표 칸 9개와 같으면 `읽은방법`에 '글자 줄·표 칸 모두 일치'로 적는다.
- `영역추정`은 행 라벨·머리줄, 없으면 머리줄 바로 위 한 줄에 '영어'·'한국사' 중 하나만 있을 때만 적는다. 비어 있으면 문맥을 읽고 판단한다.
- 값은 원문 표기 그대로다. 풀이·계산하지 않는다. 전형시행계획 기준이므로 모집요강이 나오면 다시 대조해야 한다.
- 등급에 배정하지 못한 행은 apply_hwansan_picture.py 가 그림으로 읽은 결과로 채운다.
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


def area(label, above):
    """행 라벨, 없으면 머리줄 바로 위 한 줄에 '영어'/'한국사' 가운데 하나만 나올 때만 적는다. 그 밖에는 비워 둔다(문맥을 읽고 판단)."""
    for where, text in (("행 라벨", label), ("머리줄 바로 위 줄", above)):
        e, h = "영어" in text, "한국사" in text
        if e != h:
            return ("영어" if e else "한국사"), where
        if e and h:
            return "", ""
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
            # 표 칸(pdfplumber): 등급 칸 9개가 모두 채워진 행만 '대조용'으로 모은다.
            # 빈 칸(None)을 옆 값으로 채우지 않는다 — 표 선을 잘못 읽어 마지막 칸이 빠지는 경우가 있어 틀린 값이 된다.
            cellrows = []
            for t in pdf.pages[pi - 1].extract_tables():
                cols = None
                for r in t:
                    cells = [cellnorm(c) for c in r]
                    stripped = [c.replace("등급", "") for c in cells]
                    pos = [k for k, c in enumerate(stripped) if c in G9]
                    if [stripped[k] for k in pos] == G9:
                        cols = pos
                        continue
                    if cols is not None and len(r) > cols[-1] and all(cells[k] for k in cols):
                        cellrows.append([cells[k] for k in cols])
            # 글자 줄: 머리줄 아래의 값 줄
            for i in heads:
                seen = False
                for j in range(i + 1, min(i + 13, len(lines))):
                    line = lines[j]
                    if HEAD9.search(line):
                        break
                    toks = [x.replace("−", "-").replace("–", "-") for x in NUM.findall(line)]
                    label = re.sub(r"\s+", " ", NUM.sub("", line)).strip(" ·:|")
                    if len(toks) < 2:
                        if seen and len(line.strip()) > 30:
                            break                       # 표가 끝나고 글이 시작됨(짧은 줄은 '영어' 같은 행 라벨일 수 있어 넘어감)
                        continue
                    if re.match(r"\s*(\d+[).]|[①-⑳⦁※▪-])", line):
                        if seen:
                            break
                        continue                        # 번호·기호로 시작하는 줄은 표 행이 아니라 글
                    if len(label) > 24 or toks == G9 or "호" in label or re.search(r"학년도|이상|미만|~|시행계획|표준편차|원점수", line):
                        if seen:
                            break
                        continue
                    seen = True
                    ok = len(toks) == 9
                    how = "글자 줄" if ok else "글자 줄(값이 9개가 아님: 합쳐진 칸일 수 있어 등급에 배정하지 않음)"
                    if ok:
                        # 첫 값부터 줄 끝까지 값과 빈칸만 있어야 한다(라벨 속 숫자가 값으로 섞이는 것을 막음)
                        rest = NUM.sub("", line[NUM.search(line).start():]).strip()
                        nums = [float(x.replace("점", "").replace("만점", "0")) for x in toks]
                        if rest:
                            ok, how = False, "글자 줄(값 사이에 글자가 있어 등급에 배정하지 않음)"
                        elif nums != sorted(nums) and nums != sorted(nums, reverse=True):
                            ok, how = False, "글자 줄(값이 등급 순서대로 늘거나 줄지 않아 등급에 배정하지 않음)"
                    if ok and toks in cellrows:
                        how = "글자 줄·표 칸 모두 일치"
                    below = " ".join(x.strip() for x in lines[i:i + 13])     # 행 라벨('영어' 등)이 표 중간 줄에 따로 있는 경우를 위해
                    rows.append(dict(base, PDF쪽=pi, 행라벨=label, 값=toks if ok else [""] * 9, 읽은방법=how, 문맥=page_ctx(i), 머리줄=lines[i].strip()[:160], 원문줄=line.strip()[:200], 아래=below))
    out = []
    for r in rows:
        blob = " ".join(r["문맥"] + [r["머리줄"], r["행라벨"], r["아래"]])
        if "영어" not in blob and "한국사" not in blob:
            continue
        r["영역추정"], r["영역근거"] = area(r["행라벨"] + " " + r["머리줄"], r["문맥"][-1] if r["문맥"] else "")
        r["학생부문맥"] = "있음" if NAESIN.search(" ".join(r["문맥"] + [r["행라벨"]])) else ""
        out.append(r)
    return f.name, n, chars, out


def main():
    files = sorted(SRC.iterdir())
    pdfs = [f for f in files if f.suffix == ".pdf"]
    with ProcessPoolExecutor() as ex:
        res = list(ex.map(parse, pdfs))
    cols = ["대학명", "지역", "캠퍼스", "PDF쪽", "영역추정", "영역근거", "행라벨", *[f"{i}등급" for i in range(1, 10)], "읽은방법", "학생부문맥", "표 앞 문맥(원문)", "머리줄(원문)", "원문줄", "근거자료"]
    rows = [r for _, _, _, rs in res for r in rs]
    with open(OUT / "수능환산표_기계추출.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in rows:
            w.writerow([r["대학명"], r["지역"], r["캠퍼스"], r["PDF쪽"], r["영역추정"], r["영역근거"], r["행라벨"], *r["값"], r["읽은방법"], r["학생부문맥"],
                        " / ".join(r["문맥"]), r["머리줄"], r["원문줄"], r["근거자료"]])
    scan = [name for name, n, chars, _ in res if chars / n < 300]
    none = [name for name, n, chars, rs in res if not rs and name not in scan]
    summary = {
        "기준": "대학별 2028학년도 대학입학전형시행계획(1차수). 모집요강 발표 후 재대조 필요",
        "파일 수": {"PDF": len(pdfs), "hwp": sum(f.suffix == ".hwp" for f in files), "hwpx": sum(f.suffix == ".hwpx" for f in files)},
        "행수": len(rows), "표가 뽑힌 파일 수": sum(1 for _, _, _, rs in res if rs),
        "읽은방법": dict(Counter(r["읽은방법"] for r in rows)), "영역추정": dict(Counter(r["영역추정"] or "(비움: 문맥 참조)" for r in rows)),
        "학생부 문맥이 있는 행": sum(1 for r in rows if r["학생부문맥"]),
        "처리하지 못한 파일": {"스캔본(글자 없음)": scan, "hwp·hwpx": [f.name for f in files if f.suffix != ".pdf"], "글자 PDF인데 해당 표를 찾지 못함": none},
    }
    (OUT / "수능환산표_기계추출_검증.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "처리하지 못한 파일"}, ensure_ascii=False, indent=1))
    print({k: len(v) for k, v in summary["처리하지 못한 파일"].items()})
    import apply_hwansan_picture                       # 등급에 배정하지 못한 행을 그림으로 읽은 결과로 채운다
    return apply_hwansan_picture.main()


if __name__ == "__main__":
    sys.exit(main())
