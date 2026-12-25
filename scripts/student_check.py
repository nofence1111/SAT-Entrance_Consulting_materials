"""학생 입력 파일(students/*.json) 점검과 확인표 출력.

스캔한 성적표·학생부에서 읽은 값을 templates/student.example.json 형식으로 저장한 뒤 이 도구로 점검한다.
값의 범위와 빠진 항목을 검사하고, 사용자에게 되짚어 보여 줄 확인표(마크다운)를 출력한다.
'읽기상태' 항목에 적힌 칸(흐림·가림 등)은 확인표에 그대로 표시된다. 값을 고치거나 채우지 않는다.

사용법: python3 scripts/student_check.py students/이름.json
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


def main(path):
    with open(path, encoding="utf-8") as f:
        s = json.load(f)
    problems, missing = [], []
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
        print(f"| {a} | {' | '.join(cells)} | {note.get(a) or '선명'} |")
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
    for x in subj:
        if not 1 <= x["등급"] <= 5:
            problems.append(f"과목 {x.get('과목')} 등급 {x['등급']} 이(가) 범위(1~5) 밖")
    print(f"| 과목별 성적 | {len(subj)}과목 입력 | |")
    # 세특·창체·행특 글: 옮긴 건수와 읽지 못한 건수만 확인표에 보인다(글 전체는 bowan.py 재료에서 본다).
    for key, label in (("세특", "세부능력 및 특기사항"), ("창체", "창의적 체험활동"), ("행특", "행동특성 및 종합의견")):
        items = [x for x in hb.get(key) or [] if x.get("내용") is not None]
        unread = sum(1 for x in items if "[읽지 못함]" in x["내용"])
        print(f"| {label} 글 | {len(items)}건 입력" + (f" (읽지 못한 부분이 있는 글 {unread}건)" if unread else "") + f" | {note.get(key) or ''} |")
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
    flagged = [k for k, v in note.items() if v]
    if flagged:
        print("\n**읽기 상태가 불확실한 항목**: " + ", ".join(flagged) + " — 사용자 확인 전에는 판정에 쓰지 않는다.")
    print(f"\n확인 상태: {'사용자 확인 완료' if s.get('확인완료') else '사용자 확인 전 — 판정 금지'}")
    return 1 if problems else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
