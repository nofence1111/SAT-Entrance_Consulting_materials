"""평균백분위 비교(참고) — 학생의 국어·수학·탐구 평균백분위를 2026학년도 어디가 정시 결과의 평균백분위 50%·70%와 나란히 본다.

어디가 화면에는 '평균백분위'의 계산 설명이 없다. 그래서 data/입결/어디가_2026학년도_정시결과.csv 의 값으로 확인했다(--check):
국어·수학·탐구가 모두 입력된 행에서는 평균백분위 = (국어 + 수학 + 탐구 평균) ÷ 3 과 0.5 이내로 같다(탐구 2과목이면 두 과목 평균, 1과목이면 그 값).
국어·수학·탐구 중 일부만 입력한 대학, 이 식과 맞지 않는 대학의 행은 영역 구성이 달라 학생 값과의 차이를 내지 않는다.

학생 평균백분위 = (국어 백분위 + 수학 백분위 + (통합사회 백분위 + 통합과학 백분위) ÷ 2) ÷ 3

언제나 참고다. 2026학년도는 선택형 수능(탐구 선택 2과목)이고 2028학년도는 통합형 수능(통합사회·통합과학)이라 백분위의 뜻이 같지 않다.
차이는 '학생 값 − 2026학년도 값'일 뿐이며 합격 가능성을 뜻하지 않는다. 판정 문구를 붙이지 않는다.

사용법
  python3 scripts/pyeonggyun.py --student students/<이름>.json --univ 건국대학교 [--unit 경영] [--period 정시(가)]
  python3 scripts/pyeonggyun.py --check        # 어디가 평균백분위가 위 식과 맞는지 전체 행 확인
"""
import argparse
import csv
import json
import sys
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JS_DB = ROOT / "data" / "입결" / "어디가_2026학년도_정시결과.csv"
CUTS = ("50%", "70%")
TOL = Decimal("0.51")


def D(x):
    try:
        return Decimal(str(x).strip())
    except Exception:
        return None


def one(x):
    return x.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def student_avg(suneung):
    """(평균백분위, 빠진 입력). 네 백분위가 모두 있어야 계산한다."""
    v = {a: D((suneung.get(a) or {}).get("백분위")) if (suneung.get(a) or {}).get("백분위") is not None else None for a in ("국어", "수학", "통합사회", "통합과학")}
    missing = [a for a, x in v.items() if x is None]
    if missing:
        return None, missing
    return (v["국어"] + v["수학"] + (v["통합사회"] + v["통합과학"]) / 2) / 3, []


def row_cut(x, cut):
    """어디가 한 행의 한 기준(50%·70%). (평균백분위, 영역 구성이 표준인지, 구성 설명)"""
    p = f"백분위{cut}_"
    avg = D(x[p + "평균백분위"]) if x[p + "평균백분위"].strip() else None
    if avg is None:
        return None, False, ""
    pos = lambda s: (D(s) if s.strip() else None) or None      # 0 은 화면의 미입력
    kor, mat = pos(x[p + "국어"]), pos(x[p + "수학"])
    t1 = [v for v in (pos(x[p + f"탐구1_{k}"]) for k in ("사탐", "과탐", "직탐")) if v]
    t2 = [v for v in (pos(x[p + f"탐구2_{k}"]) for k in ("사탐", "과탐", "직탐")) if v]
    if kor and mat and len(t1) <= 1 and len(t2) <= 1 and t1 + t2:
        ts = t1 + t2
        if abs((kor + mat + sum(ts) / len(ts)) / 3 - avg) <= TOL:
            return avg, True, f"국어·수학·탐구 {len(ts)}과목"
        return avg, False, "국어·수학·탐구가 입력돼 있으나 (국어+수학+탐구 평균)÷3 과 맞지 않음"
    have = [n for n, v in (("국어", kor), ("수학", mat), ("탐구", t1 + t2)) if v]
    return avg, False, "입력된 영역: " + ("·".join(have) if have else "없음") + (" (탐구 칸에 여러 계열 값)" if len(t1) > 1 or len(t2) > 1 else "")


def compare(me, x):
    """[(기준, 2026 평균백분위, 차이 또는 None, 설명)]. me 가 None 이면 차이를 내지 않는다."""
    out = []
    for cut in CUTS:
        avg, std, shape = row_cut(x, cut)
        if avg is None:
            continue
        out.append((cut, avg, one(me - avg) if (me is not None and std) else None, shape))
    return out


def sign(d):
    return ("+" if d > 0 else "") + format(d, "f")


def load():
    with open(JS_DB, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def check():
    c = Counter()
    for x in load():
        for cut in CUTS:
            avg, std, shape = row_cut(x, cut)
            if avg is not None:
                c["표준(식과 일치)" if std else ("맞지 않음" if shape.startswith("국어·수학·탐구가") else "영역 일부만 입력 등")] += 1
    print(json.dumps(dict(c), ensure_ascii=False, indent=1))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--student")
    ap.add_argument("--univ", nargs="*", default=[])
    ap.add_argument("--unit", nargs="*", default=[])
    ap.add_argument("--period", nargs="*", default=[])
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.check:
        return check()
    if not a.student or not a.univ:
        ap.error("--student 와 --univ 가 필요합니다")
    st = json.loads(Path(a.student).read_text(encoding="utf-8"))
    if st.get("확인완료") is not True:
        print("학생 입력이 확인되지 않았습니다(\"확인완료\": true 아님). 확인표로 확인을 받은 뒤 비교합니다.")
        return 2
    me, missing = student_avg(st["수능"])
    if me is None:
        print("평균백분위를 계산하지 않음 — 백분위 입력값 없음: " + ", ".join(missing))
        return 2
    kind = st["수능"].get("성적구분") or ""
    print(f"학생 평균백분위 {one(me)} = (국어 + 수학 + (통합사회 + 통합과학) ÷ 2) ÷ 3" + ("" if kind.startswith("실채점") else f"  [성적구분: {kind or '적혀 있지 않음'}]"))
    print("참고: 2026학년도 어디가 정시 결과(선택형 수능)와 2028학년도 통합형 수능은 체제가 달라 백분위의 뜻이 같지 않습니다. 차이는 학생 값 − 2026학년도 값이며 합격 가능성을 뜻하지 않습니다.\n")
    print("| 대학 | 시기 | 전형 | 모집단위 | 2026 평균백분위 50% | 차이 | 2026 평균백분위 70% | 차이 | 비고 |\n|---|---|---|---|---|---|---|---|---|")
    n = 0
    for x in load():
        if not all(any(k in x[f] for k in ks) for f, ks in (("대학명", a.univ), ("모집단위", a.unit), ("모집시기", a.period)) if ks):
            continue
        cmp_ = {c: (avg, d, sh) for c, avg, d, sh in compare(me, x)}
        if not cmp_:
            continue
        cells, notes = [], []
        for c in CUTS:
            if c in cmp_:
                avg, d, sh = cmp_[c]
                cells += [format(avg.normalize(), "f"), sign(d) if d is not None else "–"]
                if d is None and f"차이 계산 안 함({sh})" not in notes:
                    notes.append(f"차이 계산 안 함({sh})")
            else:
                cells += ["–", "–"]
        print(f"| {x['대학명']} | {x['모집시기']} | {x['전형명']} | {x['모집단위']} | " + " | ".join(cells) + f" | {'; '.join(notes)} |")
        n += 1
    print(f"\n{n}행 (출처: 대입정보포털 어디가 2026학년도 전형 결과, 수능위주전형)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
