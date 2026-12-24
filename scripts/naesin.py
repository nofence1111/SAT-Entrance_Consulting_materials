"""학생부 교과 분석: 과목별 성적에서 교과군별·학기별 평균등급을 계산한다.

  python3 scripts/naesin.py students/홍길동.json

계산 방법(고정): 단위수(학점) 가중 평균 = Σ(등급 × 단위수) ÷ Σ(단위수), 소수 셋째 자리에서 반올림.
석차등급(1~5)과 단위수가 모두 있는 과목만 넣는다. 성취도만 있는 과목(등급 없음)은 넣지 않고 개수만 알려 준다.
이 값은 학생부를 그대로 평균한 것이다. 대학별 반영 교과·학년별 비율·환산점수가 아니므로 대학의 학생부 반영방법을 대신하지 않는다.
"""
import json
import sys
from collections import OrderedDict
from decimal import Decimal, ROUND_HALF_UP

GROUPS = ["국어", "수학", "영어", "사회", "과학", "기타"]
COMBOS = OrderedDict([
    ("전 교과", GROUPS),
    ("국·영·수·사·과", ["국어", "수학", "영어", "사회", "과학"]),
    ("국·영·수·사", ["국어", "수학", "영어", "사회"]),
    ("국·영·수·과", ["국어", "수학", "영어", "과학"]),
])


def group_of(subject):
    g = (subject.get("교과") or "").replace(" ", "")
    for k in ("국어", "수학", "영어", "과학"):
        if g.startswith(k):
            return k
    if "사회" in g or g in ("한국사", "역사", "도덕"):
        return "사회"
    return "기타"


def usable(x):
    g, u = x.get("등급"), x.get("단위수")
    return isinstance(g, (int, float)) and not isinstance(g, bool) and 1 <= g <= 5 and isinstance(u, (int, float)) and not isinstance(u, bool) and u > 0


def mean(items):
    """(평균등급 문자열, 과목 수, 단위수 합). 과목이 없으면 평균은 None."""
    units = sum(Decimal(str(x["단위수"])) for x in items)
    if not items or units == 0:
        return None, 0, 0
    total = sum(Decimal(str(x["등급"])) * Decimal(str(x["단위수"])) for x in items)
    avg = (total / units).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return str(avg), len(items), float(units) if units % 1 else int(units)


def analyze(student):
    subjects = (student.get("학생부") or {}).get("과목별") or []
    ok = [dict(x, _군=group_of(x)) for x in subjects if usable(x)]
    skipped = [x for x in subjects if not usable(x)]
    by_group = OrderedDict((g, mean([x for x in ok if x["_군"] == g])) for g in GROUPS)
    combos = OrderedDict((name, mean([x for x in ok if x["_군"] in gs])) for name, gs in COMBOS.items())
    terms = sorted({(x.get("학년"), x.get("학기")) for x in ok}, key=lambda t: (t[0] or 0, t[1] or 0))
    by_term = OrderedDict((f"{y}학년 {t}학기", mean([x for x in ok if (x.get("학년"), x.get("학기")) == (y, t)])) for y, t in terms)
    return {"과목수": len(ok), "제외": len(skipped), "제외과목": [f"{x.get('학년')}-{x.get('학기')} {x.get('과목')}" for x in skipped],
            "교과군별": by_group, "조합별": combos, "학기별": by_term,
            "계산방법": "단위수 가중 평균(Σ등급×단위수÷Σ단위수), 석차등급 있는 과목만, 소수 셋째 자리 반올림"}


def markdown(a):
    if not a["과목수"]:
        return "과목별 성적(등급·단위수)이 입력되지 않아 교과 분석을 할 수 없습니다."
    row = lambda k, v: f"| {k} | {v[0] if v[0] is not None else '–'} | {v[1]} | {v[2]} |"
    out = ["### 학생부 교과 분석 (내신 5등급제)", f"계산: {a['계산방법']} · 반영 {a['과목수']}과목" + (f" · 제외 {a['제외']}과목(등급 또는 단위수 없음)" if a["제외"] else ""), "",
           "| 구분 | 평균등급 | 과목 수 | 단위수 합 |", "|---|---|---|---|"]
    out += [row(k, v) for k, v in a["조합별"].items()]
    out += [row(k + " 교과", v) for k, v in a["교과군별"].items() if v[1]]
    out += ["", "| 학기 | 평균등급 | 과목 수 | 단위수 합 |", "|---|---|---|---|"] + [row(k, v) for k, v in a["학기별"].items()]
    out += ["", "※ 학생부를 그대로 평균한 값이다. 대학별 반영 교과·학년별 비율·환산점수와 다르므로, 대학별 유불리는 각 대학의 학생부 반영방법으로 따로 확인한다."]
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    print(markdown(analyze(json.load(open(sys.argv[1], encoding="utf-8")))))
