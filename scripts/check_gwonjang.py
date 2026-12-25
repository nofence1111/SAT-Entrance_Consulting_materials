"""data/2028/권장과목.csv 를 다른 추출기(pdftotext)의 글자와 견준다 — parse_gwonjang.py(pdfplumber)와 독립된 대조.

쪽마다(쪽을 넘어 이은 곳은 두 쪽을 묶어) 표에 실린 글자 종류별 개수가 원문 쪽의 글자 개수를 넘지 않는지,
본다(빠진 글자는 parse_gwonjang.py의 칸 배정 검사가 본다). 합쳐진 칸의 글은 한 번만 센다.
사용법: python3 scripts/check_gwonjang.py
"""
import csv
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PDF = ROOT / "sources/참고자료_교하고_진로진학자료실/2026.01.12_2028 모집단위별 반영과목 및 대학별 권장과목 자료집.pdf"
TEXT = ("대학명(원문)", "모집단위1(원문)", "모집단위2(원문)", "핵심과목(원문)", "권장과목(원문)", "핵심·권장 구분 없는 글(원문)", "비고(원문)")
bare = lambda s: re.sub(r"[\s⏎‖]", "", s)


def main():
    rows = list(csv.DictReader(open(ROOT / "data/2028/권장과목.csv", encoding="utf-8-sig", newline="")))
    spec = json.loads((ROOT / "scripts/gwonjang_page_joins.json").read_text(encoding="utf-8"))
    pair = {op["앞쪽"]: op["뒤쪽"] for k in ("잇기", "행 합치기") for op in spec[k]}
    pages = sorted({int(r["PDF쪽"]) for r in rows})
    groups = [[p, pair[p]] if p in pair else [p] for p in pages if p not in pair.values()]
    head = Counter(bare("대학명모집단위(계열,단과대,학과)반영과목핵심과목권장과목비고"))
    bad = most = 0
    for g in groups:
        text = subprocess.run(["pdftotext", "-layout", "-f", str(g[0]), "-l", str(g[-1]), str(PDF), "-"], capture_output=True, text=True).stdout
        src, mine = Counter(bare(text)), Counter()
        part = [r for r in rows if int(r["PDF쪽"]) in g]
        for k in TEXT:
            prev = None
            for r in part:
                if r[k] and r[k] != prev:      # 이어지는 행의 같은 글(합쳐진 칸·쪽마다 다시 적힌 대학명)은 한 번만 센다
                    mine.update(bare(r[k]))
                prev = r[k]
        over = {c: (src[c], mine[c]) for c in mine if mine[c] > src[c]}
        left = sum((src - mine - head - head - head - head).values())
        most = max(most, left)
        if over:
            bad += 1
            print(f"PDF {g}쪽: 표에 더 많은 글자 {dict(list(over.items())[:6])}")
    print(f"대조한 쪽 {len(pages)} · 표의 글자가 원문보다 많은 쪽 묶음 {bad} · 원문에 남는 글자(쪽 머리글·제목, 같은 글이 거듭 적힌 칸)는 쪽 묶음당 최대 {most}자")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
