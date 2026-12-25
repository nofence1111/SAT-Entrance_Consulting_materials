"""그림으로 읽어 등급에 배정한 값(scripts/hwansan_auto_picture.json)을 PDF 글자의 '위치'로 다시 대조한다.

그림 판독과 다른 방법의 확인이다. 값 낱말의 가로 위치가, 배정한 등급 범위(합쳐진 칸이면 그 범위)의 머리줄(1~9등급) 가운데와 맞는지 본다.
머리줄이 1~9등급 꼴이 아닌 표(예: '1~2', '8이하')는 이 방법으로 확인할 수 없어 '위치 대조 불가'로 남긴다.

사용법: python3 scripts/check_hwansan_picture.py   → data/2028/수능환산표_기계추출_검증.json 의 '그림 확인'에 결과를 적는다.
"""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "sources/2028/대학별_전형시행계획"
OUT = ROOT / "data/2028"
HEAD = re.compile(r"^([1-9])(등급)?$")


def runs(vals):
    out = []
    for i, v in enumerate(vals):
        if out and out[-1][0] == v:
            out[-1][2] = i
        else:
            out.append([v, i, i])
    return out


def check(words, line, vals):
    lines = defaultdict(list)
    for w in words:
        lines[round(w["top"] / 4)].append(w)
    toks = set(line.split())
    flat = line.replace(" ", "")
    same = [k for k in lines if "".join(w["text"] for w in sorted(lines[k], key=lambda w: w["x0"])).replace(" ", "").replace("\x00", "") == flat]       # 일부 PDF 는 글자 사이에 NUL 이 들어 있다
    key = same[0] if len(same) == 1 else max(lines, key=lambda k: sum(1 for w in lines[k] if w["text"] in toks) - 0.01 * abs(len(lines[k]) - len(toks)))
    row = sorted(lines[key], key=lambda w: w["x0"])
    if sum(1 for w in row if w["text"] in toks) < max(2, len(toks) * 0.5):
        return "위치 대조 불가(줄을 찾지 못함)"
    top = row[0]["top"]
    heads = []                                           # 위쪽 줄에서 1~9가 차례로 놓인 머리줄 묶음
    for k in sorted(lines, reverse=True):
        l = sorted(lines[k], key=lambda w: w["x0"])
        if not (0 < top - l[0]["top"] < 260):
            continue
        g = [(int(HEAD.match(w["text"]).group(1)), (w["x0"] + w["x1"]) / 2) for w in l if HEAD.match(w["text"])]
        for s in range(len(g) - 8):
            if [n for n, _ in g[s:s + 9]] == list(range(1, 10)):
                heads.append([c for _, c in g[s:s + 9]])
        if heads and top - l[0]["top"] > 60:               # 가까운 머리줄을 찾았으면 더 위로 가지 않는다(옆 표의 머리줄은 몇 줄 안에 있다)
            break
    if not heads:
        return "위치 대조 불가(1~9등급 머리줄을 찾지 못함)"
    for h in heads:
        tol = (h[8] - h[0]) / 8 * 0.6
        ok = True
        for v, a, b in runs(vals):
            want = (h[a] + h[b]) / 2
            first = v.split()[0]
            if not any(w["text"] == first and abs((w["x0"] + w["x1"]) / 2 - want) <= tol for w in row):
                # 여러 낱말 값('감점 없음')은 낱말 묶음의 가운데로 다시 본다
                ws = [w for w in row if w["text"] in v.split()]
                mid = (min(w["x0"] for w in ws) + max(w["x1"] for w in ws)) / 2 if ws and len(v.split()) > 1 else None
                if mid is None or abs(mid - want) > tol * 1.5:
                    ok = False
                    break
        if ok:
            return "위치 일치"
    return "위치 불일치"


def main():
    man = json.loads((ROOT / "scripts/hwansan_auto_picture.json").read_text(encoding="utf-8"))
    stat, detail = Counter(), []
    cache = {}
    for m in man:
        for x in m["결과"]:
            if x["판정"] != "등급별 값":
                continue
            if x.get("머리줄") == "묶음":
                stat["위치 대조 불가(머리줄이 '1~2'처럼 등급 묶음으로 된 표)"] += 1
                continue
            k = (m["근거자료"], m["PDF쪽"])
            if k not in cache:
                with pdfplumber.open(SRC / k[0]) as pdf:
                    cache[k] = pdf.pages[k[1] - 1].extract_words()
            res = check(cache[k], m["원문줄"], x["값"])
            stat[res] += 1
            if res != "위치 일치":
                detail.append([res, m["근거자료"].split("_")[0], m["PDF쪽"], x["영역"], " ".join(x["값"])])
    vp = OUT / "수능환산표_기계추출_검증.json"
    summary = json.loads(vp.read_text(encoding="utf-8"))
    summary["그림 확인"]["글자 위치 대조"] = {"결과": dict(stat), "위치 일치가 아닌 행": detail}
    vp.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary["그림 확인"]["글자 위치 대조"], ensure_ascii=False, indent=1))
    return 1 if stat["위치 불일치"] else 0


if __name__ == "__main__":
    sys.exit(main())
