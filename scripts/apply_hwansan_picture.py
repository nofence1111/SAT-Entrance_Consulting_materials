"""기계 추출 표(수능환산표_기계추출.csv)에서 등급에 배정하지 못한 행을 원문 쪽 그림으로 읽은 결과로 채운다.

build_hwansan_auto.py 가 표를 만든 뒤 끝에서 이 스크립트를 부른다(따로 돌려도 된다. 이미 반영된 표에 다시 돌려도 결과가 같다).
그림으로 읽은 결과는 scripts/hwansan_auto_picture.json 에 있다(근거자료·PDF쪽·원문줄로 행을 찾는다).

- '등급별 값': 원문 쪽 그림을 보고 합쳐진 칸의 범위를 확인해 1~9등급에 옮긴 값. 합쳐진 칸은 같은 값을 각 등급에 적고 비고에 범위를 밝힌다.
  값은 원문 표기 그대로다('만점', '감점 없음', '-' 등). 한 줄에 표가 둘 읽힌 행은 행을 하나 더 만든다.
- 그 밖의 판정(등급 간 점수 차 행, 수능 영어·한국사 등급표 아님, 표제·설명 줄, 2027학년도 값 행)은 등급 칸을 비워 둔다.
- 대조: 옮긴 값(이웃한 같은 값은 한 번으로 줄임)이 그 행의 원문줄에 같은 순서로 낱말 그대로 있어야 한다.

사용법: python3 scripts/apply_hwansan_picture.py
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data/2028"
G = [f"{i}등급" for i in range(1, 10)]
ADD = ["그림확인", "그림확인 비고"]


def in_order(vals, line):
    want = [w for i, v in enumerate(vals) if i == 0 or v != vals[i - 1] for w in v.split()]
    it = iter(line.split())
    return all(any(t == w for t in it) for w in want)


def main():
    path = OUT / "수능환산표_기계추출.csv"
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rd = csv.DictReader(fh)
        cols = [c for c in rd.fieldnames if c not in ADD]
        rows = [r for r in rd if r.get("그림확인") != "등급별 값(한 줄에 표가 둘: 추가한 행)"]
    man = {}
    for m in json.loads((ROOT / "scripts/hwansan_auto_picture.json").read_text(encoding="utf-8")):
        man[(m["근거자료"], str(m["PDF쪽"]), m["원문줄"])] = m["결과"]
    i_src = cols.index("근거자료")
    cols = cols[:i_src] + ADD + cols[i_src:]
    out, used, bad, stat = [], set(), [], Counter()
    for r in rows:
        key = (r["근거자료"], r["PDF쪽"], r["원문줄"])
        res = man.get(key)
        if res is None or (r["1등급"] and not r.get("그림확인")):
            if not r["1등급"]:
                bad.append(("그림 확인 결과가 없는 미배정 행",) + key)
            r.setdefault("그림확인", ""), r.setdefault("그림확인 비고", "")
            out.append(r)
            continue
        used.add(key)
        for n, x in enumerate(res):
            q = dict(r)
            q["그림확인"], q["그림확인 비고"] = x["판정"], x["비고"]
            for g, v in zip(G, x["값"]):
                q[g] = v
            if x["판정"] == "등급별 값":
                if not in_order(x["값"], r["원문줄"]):
                    bad.append(("옮긴 값이 원문줄에 순서대로 없음",) + key)
                q["영역추정"], q["영역근거"] = x["영역"], "그림 확인"
                q["읽은방법"] = "그림(원문 쪽을 그림으로 읽어 등급에 배정)"
                if n:
                    q["그림확인"] = "등급별 값(한 줄에 표가 둘: 추가한 행)"
            stat[q["그림확인"]] += 1
            out.append(q)
    bad += [("입력에 있으나 표에서 찾지 못한 행",) + k for k in man if k not in used]
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(out)
    vp = OUT / "수능환산표_기계추출_검증.json"
    summary = json.loads(vp.read_text(encoding="utf-8"))
    summary["행수"] = len(out)
    keep = summary.get("그림 확인", {}).get("글자 위치 대조")       # check_hwansan_picture.py 가 적은 결과는 남긴다
    summary["그림 확인"] = {"대상(등급에 배정하지 못한 행)": len(used), "판정": dict(stat), "등급 칸이 빈 행": sum(1 for r in out if not r["1등급"]),
                        "대조": "옮긴 값이 원문줄에 같은 순서로 있는지 확인", "문제": bad}
    if keep:
        summary["그림 확인"]["글자 위치 대조"] = keep
    vp.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary["그림 확인"], ensure_ascii=False, indent=1), "행수", len(out))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
