"""학생 입력 파일(students/*.json) 점검과 확인표 출력.

스캔한 성적표·학생부에서 읽은 값을 templates/student.example.json 형식으로 저장한 뒤 이 도구로 점검한다.
값의 범위와 빠진 항목을 검사하고, 사용자에게 되짚어 보여 줄 확인표(마크다운)를 출력한다.
'읽기상태' 항목에 적힌 칸(흐림·가림 등)은 확인표에 그대로 표시된다. 값을 고치거나 채우지 않는다.

과목별 성적은 한 줄씩 모두 보여 준다. 원점수가 있는데 등급이 없는 과목은 '등급이 없는 과목'으로 따로 알린다(체육·예술처럼 원점수도 등급도 없는 과목은 제외).

사용법: python3 scripts/student_check.py students/이름.json          # 확인표
       python3 scripts/student_check.py students/이름.json --text   # 옮긴 세특·창체·행특 글 전체까지
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import naesin  # noqa: E402

SCORED = ["국어", "수학", "통합사회", "통합과학"]          # 표준점수·백분위·등급
GRADE_ONLY = ["영어", "한국사", "제2외국어/한문"]           # 등급만 (2028학년도 수능 기본계획)
RANGE = {"표준점수": (0, 200), "백분위": (0, 100), "등급": (1, 9)}


def check_value(name, key, v, problems):
    if v is None:
        return "미입력"
    lo, hi = RANGE[key]
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
        problems.append(f"{name} {key} 값 {v!r} 이(가) 범위({lo}~{hi}) 밖")
        return f"{v} ⚠"
    return str(v)


def subject_name(x):
    return f"{x.get('학년')}-{x.get('학기')} {x.get('과목')}"


def subject_rows(subjects, note, problems, missing, nograde):
    """옮긴 과목을 한 줄씩 보여 준다. 숫자를 스캔과 나란히 놓고 볼 수 있게 하려는 표다."""
    print("\n**옮긴 과목별 성적** (스캔과 한 줄씩 견주어 주세요)\n")
    print("| 학년-학기 | 교과 | 과목 | 학점(단위수) | 원점수/과목평균 | 성취도(수강자수) | 등급 | 읽기 상태 |\n|---|---|---|---|---|---|---|---|")

    def v(k):
        return "–" if x.get(k) is None else x[k]

    for x in subjects:
        name = subject_name(x)
        n = note.get(name) or note.get(x.get("과목")) or ""
        if x.get("등급") is None and (x.get("원점수") is not None or n):
            nograde.append(name)
            n = n or "원점수는 있는데 등급이 없음 — 확인 필요"
        if x.get("단위수") is None:
            missing.append(f"{name} 단위수")
        for k, lo, hi in (("등급", 1, 5), ("원점수", 0, 100), ("과목평균", 0, 100)):
            g = x.get(k)
            if g is not None and (not isinstance(g, (int, float)) or isinstance(g, bool) or not lo <= g <= hi):
                problems.append(f"과목 {name} {k} {g!r} 이(가) 범위({lo}~{hi}) 밖")
        print(f"| {x.get('학년')}-{x.get('학기')} | {v('교과')} | {v('과목')} | {v('단위수')} | {v('원점수')}/{v('과목평균')} | {v('성취도')}({v('수강자수')}) | {v('등급')} | {n or '선명'} |")
    names = [subject_name(x) for x in subjects]
    for d in sorted({n for n in names if names.count(n) > 1}):
        problems.append(f"과목 {d} 이(가) 두 번 이상 적혀 있음")


def main(path, text=False):
    with open(path, encoding="utf-8") as f:
        s = json.load(f)
    problems, missing, nograde = [], [], []
    su = s.get("수능", {})
    note = s.get("읽기상태", {}) or {}
    print(f"### 확인표 — {s.get('학생', {}).get('표시이름') or '(이름 없음)'}")
    kind = su.get("성적구분") or ""
    print(f"시험: {su.get('시험') or '미입력'} · 성적구분: {kind or '미입력'}")
    if not kind.startswith("실채점"):
        print("※ 성적표(실채점)로 확인되지 않은 성적이다. 가채점·미확인 성적으로 낸 결과는 모두 '참고'로만 쓴다.")
    print()
    print("| 영역 | 표준점수 | 백분위 | 등급 | 읽기 상태 |\n|---|---|---|---|---|")
    for a in SCORED + GRADE_ONLY:
        d = su.get(a) or {}
        cells = []
        for key in ("표준점수", "백분위", "등급"):
            if a in GRADE_ONLY and key != "등급":
                cells.append("–")
                continue
            c = check_value(a, key, d.get(key), problems)
            if c == "미입력" and a != "제2외국어/한문":
                missing.append(f"{a} {key}")
            cells.append(c)
        label = f"{a}({d['과목']})" if a == "제2외국어/한문" and d.get("과목") else a
        print(f"| {label} | {' | '.join(cells)} | {note.get(a) or '선명'} |")
    hb = s.get("학생부", {}) or {}
    print("\n| 학생부 교과(5등급제) | 값 | 읽기 상태 |\n|---|---|---|")
    for key in ("전교과_평균등급", "국영수사과_평균등급"):
        v = hb.get(key)
        if v is None:
            missing.append(key)
        elif not isinstance(v, (int, float)) or not 1 <= v <= 5:
            problems.append(f"{key} 값 {v!r} 이(가) 범위(1~5) 밖")
        print(f"| {key} | {'미입력' if v is None else v} | {note.get(key) or '선명'} |")
    print(f"| 평균 계산방법 | {hb.get('계산방법') or '미입력'} | |")
    subj = [x for x in hb.get("과목별") or [] if x.get("등급") is not None]
    every = [x for x in hb.get("과목별") or [] if any(x.get(k) is not None for k in ("등급", "원점수", "성취도"))]
    print(f"| 과목별 성적 | {len(every)}과목 입력(등급 있는 과목 {len(subj)}) | 아래 표 |")
    # 세특·창체·행특 글: 옮긴 건수와 읽지 못한 건수를 보인다. 읽지 못한 부분이 있는 글과 --text 를 붙였을 때의 모든 글은 아래에 그대로 보인다.
    for key, label in (("세특", "세부능력 및 특기사항"), ("창체", "창의적 체험활동"), ("행특", "행동특성 및 종합의견")):
        items = [x for x in hb.get(key) or [] if x.get("내용") is not None]
        unread = sum(1 for x in items if "[읽지 못함]" in x["내용"])
        print(f"| {label} 글 | {len(items)}건 입력" + (f" (읽지 못한 부분이 있는 글 {unread}건)" if unread else "") + f" | {note.get(key) or ''} |")
    if every:
        subject_rows(every, note, problems, missing, nograde)
    shown = [(key, x) for key in ("세특", "창체", "행특") for x in hb.get(key) or [] if x.get("내용") and (text or "[읽지 못함]" in x["내용"])]
    if shown:
        print("\n**옮긴 글**" + ("" if text else " (읽지 못한 부분이 있는 것만, 전체는 --text)"))
        for key, x in shown:
            head = " ".join(str(t) for t in (f"{x.get('학년')}학년", f"{x['학기']}학기" if x.get("학기") else "", x.get("과목") or x.get("영역") or "") if t)
            print(f"- {key} · {head}: {x['내용']}")
    if subj:
        an = naesin.analyze(s)
        print("\n" + naesin.markdown(an))
        # 적어 둔 평균등급이 과목별 성적에서 계산한 값과 같은지 대조한다.
        for key, name in (("전교과_평균등급", "전 교과"), ("국영수사과_평균등급", "국·영·수·사·과")):
            v, calc = hb.get(key), an["조합별"][name][0]
            if isinstance(v, (int, float)) and calc is not None and abs(float(calc) - v) > 0.005:
                problems.append(f"{key} 입력값 {v} ≠ 과목별 성적에서 계산한 값 {calc} (계산방법이 다르면 '계산방법'에 적는다)")
    if problems:
        print("\n**값 오류(확인 필요)**")
        for p in problems:
            print(f"- {p}")
    if missing:
        print("\n**빠진 항목**: " + ", ".join(missing))
    if nograde:
        print("\n**등급이 없는 과목(확인 필요)**: " + ", ".join(nograde) + " — 사회·과학 융합선택처럼 원래 석차등급을 적지 않는 과목인지, 옮길 때 빠진 것인지 확인한다. 평균등급에는 들어가지 않았다.")
    flagged = [k for k, v in note.items() if v and not k.startswith("_")]
    if flagged:
        print("\n**읽기 상태가 불확실한 항목** — 사용자 확인 전에는 판정에 쓰지 않는다.")
        for k in flagged:
            print(f"- {k}: {note[k]}")
    print(f"\n확인 상태: {'사용자 확인 완료' if s.get('확인완료') else '사용자 확인 전 — 판정 금지'}")
    return 1 if problems else 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--text"]
    if len(args) != 1:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(args[0], "--text" in sys.argv))
