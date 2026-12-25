"""정시 수능 환산점수 계산(시범) — 시행계획에 산출식이 모두 적힌 전형만 계산한다.

- 식과 수치는 data/2028/수능환산식_시범.csv·수능환산식_확대.csv 의 `계산규칙`에서 읽는다. 등급별 점수는 시범 표는 수능환산표_시범.csv, 확대 표는 계산규칙의 `점수표`에 있다. 이 파일에는 수치를 적지 않는다.
- `계산상태`가 '계산 가능'이 아닌 행은 계산하지 않고 상태와 사유만 보여 준다.
- 결과는 모두 '전형시행계획 기준'이다. 모집요강이 나오면 다시 대조해야 한다.
- 학생 파일의 "확인완료"가 true 가 아니면 계산하지 않는다. 성적구분이 실채점(성적표)이 아니면 결과는 참고다.

사용법
  python3 scripts/hwansan_calc.py --student students/<이름>.json [--univ 연세대학교]
  python3 scripts/hwansan_calc.py --rows --univ 상지대학교   # 결과 화면 목록 파일의 "환산식"에 적을 전형·적용범위 이름 보기
  python3 scripts/hwansan_calc.py --selftest      # 원문 산출 예시 재현, 만점 확인
"""
import argparse
import csv
import json
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data/2028"
G = [f"{i}등급" for i in range(1, 10)]


def load(name):
    with open(DATA / name, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def grade_table(tables, cond):
    """수능환산표_시범.csv 에서 조건에 맞는 등급표 한 행을 찾는다. 한 행이 아니면 멈춘다."""
    hit = [r for r in tables if all(r[k] == v for k, v in cond.items())]
    if len(hit) != 1:
        raise ValueError(f"등급표를 한 행으로 찾지 못함: {cond} → {len(hit)}행")
    return [Decimal(hit[0][g]) for g in G]


def D(x):
    return Decimal(str(x))


def calc_group(rule, suneung):
    """묶음형 계산규칙(수능환산식_확대.csv, 뜻은 build_hwansan_formula2.py 머리말)을 적용한다."""
    ind, missing = rule["지표"], set()

    def raw(area):
        if area in rule["점수표"]:
            g = (suneung.get(area) or {}).get("등급")
            if g is None:
                missing.add(f"{area} 등급")
                return Decimal(0)
            return D(rule["점수표"][area][int(g) - 1])
        v = (suneung.get(area) or {}).get(ind)
        if v is None:
            missing.add(f"{area} {ind}")
            return Decimal(0)
        return D(v)

    def value(area):
        if area.startswith("탐구"):
            a, b = raw("통합사회"), raw("통합과학")
            if area == "탐구1":
                return max(a, b), "통합사회" if a >= b else "통합과학"
            return ((a + b) / 2, "탐구 2과목 평균") if area == "탐구평균" else (a + b, "탐구 2과목 합")
        return raw(area), area

    def pick(term):
        """후보를 점수가 높은 순으로 놓는다. 가중(탐구 가산 등)이 있으면 곱한 뒤 점수로, '선택'이 가중전이면 곱하기 전 점수로 고른다."""
        w, out = term.get("가중", {}), []
        for a in term["후보"]:
            v, label = value(a)
            out.append((v, v * D(w[a]), f"{label} {v} × {w[a]}") if a in w else (v, v, f"{label} {v}"))
        out.sort(key=lambda x: -(x[0] if term.get("선택") == "가중전" else x[1]))
        return [(x[1], x[2]) for x in out]

    if "다른읽기" in rule:
        alt = calc_group({**{k: v for k, v in rule.items() if k not in ("다른읽기", "따로")}, "유형": rule["다른읽기"]["유형"]}, suneung)[0]
    best = None
    for name, terms in rule["유형"].items():
        total, steps = Decimal(0), []
        for term in terms:
            vals = pick(term)
            part = Decimal(0)
            for (v, label), k in zip(vals, term["곱"]):
                part += v * D(k)
                steps.append(label + (f" × {k}" if D(k) != 1 else ""))
            if "상한" in term and part > D(term["상한"]):
                part = D(term["상한"])
                steps[-1] = f"{steps[-1]} → 상한 {term['상한']}"
            total += part
        text = " + ".join(steps)
        if "배율" in rule:
            a, b = rule["배율"]
            text = f"({text}) × {a}" + (f"/{b}" if b != 1 else "")
            total = total * D(a) / D(b)
        if "상수" in rule:
            total += D(rule["상수"])
            text += f" + {rule['상수']}"
        if "감점" in rule:
            m = raw(rule["감점"])
            total -= m
            text += f" − {rule['감점']} 감점 {m}"
        if "반올림" in rule:
            total = total.quantize(Decimal(1).scaleb(-rule["반올림"]), rounding=ROUND_HALF_UP)
        if best is None or total > best[0]:
            best = (total, (f"{name}: " if name else "") + text)
    if missing:
        return None, "", [], sorted(missing)
    extra = []
    if "다른읽기" in rule:
        extra.append((f"다른 읽기({rule['다른읽기']['이름']} — 원문만으로 배제할 수 없음, 모집요강 확인)", alt))
    for label, area in rule.get("따로", []):
        g = (suneung.get(area) or {}).get("등급")
        v = None if g is None else rule["점수표"][area][int(g) - 1]
        extra.append((label, None if g is None else f"{g}등급 값이 원문에 적혀 있지 않음" if v is None else D(v)))
    return best[0], best[1], extra, []


def calc(rule, suneung, tables):
    """계산규칙 하나를 학생 수능 성적에 적용한다. (값, 과정 글, 따로 보여 줄 항목, 빠진 입력) 을 돌려준다."""
    if "점수표" in rule:
        return calc_group(rule, suneung)

    def value(area, ind):
        s = suneung.get(area) or {}
        if ind == "등급점수":
            g = s.get("등급")
            if g is None:
                return None
            cond = rule["등급표"].get(area) or rule["등급표"]["*"]
            return grade_table(tables, cond)[int(g) - 1]
        v = s.get(ind)
        return None if v is None else D(v)

    missing, best = [], None
    for name, terms in rule["유형"].items():
        total, steps = Decimal(0), []
        for area, ind, k in terms:
            v = value(area, ind)
            if v is None:
                missing.append(f"{area} {ind if ind != '등급점수' else '등급'}")
                continue
            total += v * D(k)
            steps.append(f"{area} {ind} {v}" + (f" × {k}" if D(k) != 1 else ""))
        text = " + ".join(steps)
        if "배율" in rule:
            a, b = rule["배율"]
            text = f"({text}) × {a}/{b}"
            total = total * D(a) / D(b)
        if "반올림" in rule:
            total = total.quantize(Decimal(1).scaleb(-rule["반올림"]), rounding=ROUND_HALF_UP)
        if best is None or total > best[0]:
            best = (total, (f"{name}형: " if name else "") + text)
    if missing:
        return None, "", [], sorted(set(missing))
    extra = []
    if "다른읽기_배율뒤" in rule:      # 원문만으로 배제할 수 없는 다른 읽기: 등급 감점을 배율을 곱한 뒤에 뺀다
        area = rule["다른읽기_배율뒤"]
        d = value(area, "등급점수")
        a, b = rule["배율"]
        if d != 0:
            alt = best[0] + d * D(a) / D(b) - d      # 지금 값은 (… − d)×a/b. 다른 읽기는 (…)×a/b − d
            extra.append((f"다른 읽기({area} 감점 {d}을 배율 뒤에 뺌 — 원문만으로 배제할 수 없음, 모집요강 확인)", alt))
        else:
            extra.append((f"다른 읽기({area} 감점을 배율 뒤에 뺌)도 {area} 감점이 0이라 같은 값", best[0]))
    for label, area, cond in rule.get("따로", []):
        g = (suneung.get(area) or {}).get("등급")
        extra.append((label, None if g is None else grade_table(tables, cond)[int(g) - 1]))
    return best[0], best[1], extra, []


def fmt(x):
    """화면에 보일 때만 소수 넷째 자리까지로 줄인다(대학이 반올림 자리를 정한 식은 계산규칙의 '반올림'으로 이미 처리)."""
    if x == x.to_integral():
        return format(x.to_integral(), "f")
    short = x.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return format(short, "f").rstrip("0").rstrip(".") + ("(소수 넷째 자리까지 표시)" if short != x else "")


def rows_all():
    return load("수능환산식_시범.csv") + load("수능환산식_확대.csv")


def row_result(r, suneung, tables):
    """환산식 표의 한 행을 학생 성적으로 계산한 결과. '계산 가능'이 아니면 상태와 사유만 담는다."""
    row = {k: r[k] for k in ("대학명", "전형·표제(원문)", "적용범위(원문)", "단계", "계산상태", "상태 사유", "근거자료", "인쇄쪽", "비고")}
    if r["계산상태"] == "계산 가능":
        rule = json.loads(r["계산규칙"])
        val, how, extra, missing = calc(rule, suneung, tables)
        row.update(값=None if val is None else fmt(val), 만점=rule.get("만점"), 과정=how, 따로=[(a, b if b is None or isinstance(b, str) else fmt(b)) for a, b in extra], 빠진입력=missing)
    return row


def run(student, univ=None):
    tables = load("수능환산표_시범.csv")
    return [row_result(r, student["수능"], tables) for r in rows_all() if not univ or univ in r["대학명"]]


LINK_KEYS = {"전형·표제": "전형·표제(원문)", "적용범위": "적용범위(원문)", "단계": "단계", "PDF쪽": "PDF쪽"}


def find_link(rows, univ, link):
    """목록 파일의 "환산식" 하나에 맞는 행을 찾는다. 같은 대학에서 적은 이름이 모두 똑같은 행이 하나일 때만 돌려주고, 아니면 멈춘다."""
    if not link.get("전형·표제") or not link.get("적용범위") or set(link) - set(LINK_KEYS):
        raise ValueError(f"{univ}: \"환산식\"에는 전형·표제와 적용범위가 있어야 하고 {list(LINK_KEYS)} 밖의 이름은 쓸 수 없음: {link}")
    hit = [r for r in rows if r["대학명"] == univ and all(r[LINK_KEYS[k]] == v for k, v in link.items())]
    if len(hit) != 1:
        raise ValueError(f"{univ}: \"환산식\"에 맞는 행이 {len(hit)}개(하나여야 함, --rows 의 이름을 그대로 적을 것): {link}")
    return hit[0]


def selftest():
    tables = load("수능환산표_시범.csv")
    rules = {(r["대학명"], r["적용범위(원문)"], r["단계"]): json.loads(r["계산규칙"]) for r in load("수능환산식_시범.csv") if r["계산규칙"]}
    ok = True

    def check(name, got, want):
        nonlocal ok
        good = got == D(want)
        ok &= good
        print(("일치 " if good else "불일치 ") + f"{name}: 계산 {got} / 기대 {want}")

    # 1) 서강대 시행계획 33쪽 '5-6. 산출 예시'의 2유형(수능(지역균형)) — 원문 최종 점수 383.4
    ex = {"국어": {"백분위": 94}, "수학": {"백분위": 96}, "통합사회": {"백분위": 93}, "통합과학": {"백분위": 98}, "영어": {"등급": 3}, "한국사": {"등급": 5}}
    check("서강대 수능(지역균형) 원문 산출 예시", calc(rules[("서강대학교", "전 계열", "")], ex, tables)[0], "383.4")
    # 1-2) 서울대 2단계(사용자 확인 식) 손 계산: (94 + 96×1.2 + 93×0.5 + 98×0.3 − 2.0) × 60/300 = 283.1 × 0.2 = 56.62
    key = [k for k in rules if k[0] == "서울대학교" and k[1].startswith("인문대학")][0]
    check("서울대 2단계(인문대학 등) 손 계산", calc(rules[key], ex, tables)[0], "56.62")
    # 2) 만점 확인: 표준점수 만점(국어·수학 200, 탐구 100: 연세대 원문의 '표준점수 200점', '표준점수 100점'), 백분위 100, 모든 영역 1등급
    top = {a: {"표준점수": 200, "백분위": 100, "등급": 1} for a in ("국어", "수학")}
    top.update({a: {"표준점수": 100, "백분위": 100, "등급": 1} for a in ("통합사회", "통합과학")})
    top.update({"영어": {"등급": 1}, "한국사": {"등급": 1}})
    for key, rule in rules.items():
        check(f"만점 입력 {key[0]} {key[1][:14]} {key[2]}", calc(rule, top, tables)[0], rule["만점"])
    # 3) 확대 표: 원문 산출 예시
    more = {}
    for r in load("수능환산식_확대.csv"):
        if r["계산규칙"]:
            key = (r["대학명"], r["전형·표제(원문)"], r["적용범위(원문)"], r["PDF쪽"])
            assert key not in more, key
            more[key] = json.loads(r["계산규칙"])

    def pick(univ, scope):
        hit = [v for k, v in more.items() if k[0] == univ and k[2].startswith(scope)]
        assert len(hit) == 1, (univ, scope, len(hit))
        return hit[0]

    def st(kor, mat, eng, soc, sci, his=1):
        return {"국어": {"백분위": kor}, "수학": {"백분위": mat}, "영어": {"등급": eng}, "통합사회": {"백분위": soc}, "통합과학": {"백분위": sci}, "한국사": {"등급": his}}

    check("한국교원대 원문 예시 유형①(수학교육과)", calc(pick("한국교원대학교", "C그룹"), st(96, 100, 2, 100, 100), tables)[0], "391.9")
    check("한국교원대 원문 예시 유형②(음악교육과)", calc(pick("한국교원대학교", "D그룹"), st(90, 75, 2, 98, 100), tables)[0], "245.35")
    v, _, extra, _ = calc(pick("전주대학교", "전 모집단위"), st(80, 75, 4, 80, 75), tables)
    check("전주대 원문 예시(한국사 가산점 10 포함)", v + extra[0][1], "963.2")
    a = st(90, 88, 1, 86, 60)
    check("상명대(서울) 원문 예시 자유전공(예체능계열)", calc(pick("상명대학교", "인문계열 전 모집단위"), a, tables)[0], "929.3")
    check("상명대(서울) 원문 예시 애니메이션전공", calc(pick("상명대학교", "자연계열 전 모집단위"), st(88, 90, 1, 60, 86), tables)[0], "929.3")
    v, _, extra, _ = calc(pick("상명대학교", "인문계열 전 모집단위"), st(90, 88, 1, 86, 88), tables)
    check("상명대(서울) 다른 읽기 손 계산(가산 뒤 90.3 / 가산 전 선택 88)", v - extra[0][1], "2.3")
    more_sm = [v for k, v in more.items() if k[0] == "상명대학교" and k[2] == "자연계열"]
    assert len(more_sm) == 1
    check("상명대(천안) 원문 예시 자연계열", calc(more_sm[0], st(75, 75, 4, 60, 85, 3), tables)[0], "855.6")
    b = {"국어": {"표준점수": 130}, "수학": {"표준점수": 120}, "영어": {"등급": 3}, "통합사회": {"표준점수": 65}, "통합과학": {"표준점수": 60}, "한국사": {"등급": 1}}
    for scope, want in (("일반전형 해당학과", "570"), ("일반전형 약학과", "558"), ("실기특별전형", "325")):
        check(f"경성대 원문 예시 {scope}", calc(pick("경성대학교", scope), b, tables)[0], want)
    # 4) 확대 표: 만점 입력
    for key, rule in more.items():
        if rule["만점"] is None:            # 원문에 만점이 없는 대학
            continue
        check(f"만점 입력 {key[0]} {key[2][:20]}", calc(rule, top, tables)[0], rule["만점"])
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--student")
    ap.add_argument("--univ")
    ap.add_argument("--rows", action="store_true", help="환산식 표의 행 이름을 목록 파일에 적을 형식으로 보여 준다(--univ 필요)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.rows:
        if not a.univ:
            ap.error("--rows 에는 --univ 가 필요합니다")
        rows = [r for r in rows_all() if a.univ in r["대학명"]]
        for r in rows:
            link = {k: r[c] for k, c in LINK_KEYS.items() if k in ("전형·표제", "적용범위") or (k == "단계" and r[c])}
            if sum(x["대학명"] == r["대학명"] and all(x[LINK_KEYS[k]] == v for k, v in link.items()) for x in rows) > 1:
                link["PDF쪽"] = r["PDF쪽"]
            print(f"{r['대학명']} [{r['계산상태']}] {json.dumps(link, ensure_ascii=False)}" + (f"\n  비고: {r['비고']}" if r["비고"] else ""))
        print(f"{len(rows)}행" + ("" if rows else " — 아직 옮기지 않은 대학(식이 없다는 뜻이 아님)"))
        return 0
    if a.selftest:
        return selftest()
    if not a.student:
        ap.error("--student 또는 --selftest 가 필요합니다")
    st = json.loads(Path(a.student).read_text(encoding="utf-8"))
    if st.get("확인완료") is not True:
        print("학생 입력이 확인되지 않았습니다(\"확인완료\": true 아님). 확인표로 확인을 받은 뒤 계산합니다.")
        return 2
    kind = (st["수능"].get("성적구분") or "")
    print("기준: 2028학년도 전형시행계획(모집요강 확인 필요). 성적구분: " + (kind or "적혀 있지 않음") + ("" if kind.startswith("실채점") else " → 결과는 모두 참고"))
    for r in run(st, a.univ):
        head = f"[{r['대학명']}] {r['전형·표제(원문)']} | {r['적용범위(원문)']}" + (f" | {r['단계']}" if r["단계"] else "")
        if r["계산상태"] != "계산 가능":
            print(f"{head}\n  계산하지 않음 — {r['계산상태']}: {r['상태 사유']}")
        elif r["빠진입력"]:
            print(f"{head}\n  계산하지 않음 — 입력값 없음: {', '.join(r['빠진입력'])}")
        else:
            print(f"{head}\n  {r['값']} / 만점 {r['만점'] or '원문에 없음'}  ({r['과정']})")
            for label, v in r["따로"]:
                if label.startswith("다른 읽기"):
                    print(f"  {label}: {v}")
                    continue
                print(f"  따로: {label} {v if v is not None else '입력값 없음'} (합산하지 않음)")
        print(f"  근거: {r['근거자료']} " + ("(한글 파일이라 쪽 번호 없음, 위 표제로 찾음)" if ".hwp" in r["근거자료"] else f"인쇄 {r['인쇄쪽'] or '-'}쪽") + (f"\n  비고: {r['비고']}" if r["비고"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
