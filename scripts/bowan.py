"""학생부 보완 추천 — 목표 대학에 맞춰 '앞으로 학생부에 무엇을 더하면 좋은지'를 정리하는 칸의 재료와 점검.

추천 문장은 프로그램이 지어내지 않는다. 이 저장소를 연 Claude 세션이 아래 재료를 읽고 대화에서 쓴 뒤
students/<이름>_보완.json 에 저장하고, make_html.py --plan 으로 결과 화면의 '학생부 보완 추천' 칸에 싣는다.

추천 한 건의 형식(예시: examples/예시보완.json)
  {"구분": "확정" | "참고" | "일반 조언",
   "대상": "고려대학교 경영학과 · 학생부종합(학업우수전형)" 또는 "공통",
   "해야 할 일": "…을 해야 한다 / …을 권한다",
   "학생 현황": "학생부·성적에서 확인한 사실(없으면 생략)",
   "근거": "자료명과 쪽수",            ← 확정·참고는 반드시 적는다. 일반 조언은 적지 않는다(화면에 '출처 없음'으로 표시).
   "시기": "2학년 2학기 수강신청 전"}   ← 선택

구분
- 확정: 공식 자료(자료집 4-1~4-4, 대학 전형시행계획)에 적힌 요건을 학생 자료로 직접 따진 것.
- 참고: 대학·교육청 배포 자료(권장과목 자료집, 학생부전형 가이드북 등)에 근거한 것, 세특·창체·행특 글을 읽고 해석한 것, 전년도 입결에 기반한 것.
- 일반 조언: 근거 자료가 없는 일반적인 조언. 출처가 없음을 화면에 밝힌다.

사용법
  python3 scripts/bowan.py --student students/<이름>.json --list students/<이름>_목록.json   # 추천을 쓸 때 볼 재료
  python3 scripts/bowan.py --check students/<이름>_보완.json                                  # 형식 점검
"""
import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
KINDS = ("확정", "참고", "일반 조언")
GUIDE = "sources/참고자료_교하고_진로진학자료실/2026.01.12_2028 모집단위별 반영과목 및 대학별 권장과목 자료집.pdf"


def check_plan(plan):
    """보완 추천 파일의 형식 문제를 글로 돌려준다(없으면 빈 목록)."""
    bad = []
    for i, it in enumerate(plan.get("추천", []), 1):
        k = it.get("구분")
        if k not in KINDS:
            bad.append(f"{i}번: 구분이 {KINDS} 중 하나가 아님 → {k!r}")
        if not (it.get("해야 할 일") or "").strip():
            bad.append(f"{i}번: '해야 할 일'이 비어 있음")
        if not (it.get("대상") or "").strip():
            bad.append(f"{i}번: '대상'이 비어 있음(여러 대학에 해당하면 '공통')")
        if k in ("확정", "참고") and not (it.get("근거") or "").strip():
            bad.append(f"{i}번: {k}인데 근거(자료명·쪽수)가 없음")
        if k == "일반 조언" and (it.get("근거") or "").strip():
            bad.append(f"{i}번: 일반 조언에는 근거를 적지 않음(근거가 있으면 확정·참고로 적는다)")
    return bad


def side(name):
    with open(ROOT / "data/2028" / name, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def material(student, spec):
    import naesin
    hb = student.get("학생부", {}) or {}
    print(f"# 학생부 보완 추천 재료 — {(student.get('학생') or {}).get('표시이름') or '(이름 없음)'}")
    if student.get("확인완료") is not True:
        print("※ 학생 입력이 확인 전이다. 확인을 받은 뒤 추천을 쓴다.")
    subj = hb.get("과목별") or []
    print("\n## 이수 과목(학생부에서 읽은 것)")
    for x in subj:
        print(f"- {x.get('학년')}학년 {x.get('학기')}학기 {x.get('교과')} {x.get('과목')} · 등급 {x.get('등급') if x.get('등급') is not None else '–'} · 성취도 {x.get('성취도') or '–'}")
    if any(x.get("등급") is not None for x in subj):
        print("\n" + naesin.markdown(naesin.analyze(student)))
    for key, label in (("세특", "세부능력 및 특기사항"), ("창체", "창의적 체험활동"), ("행특", "행동특성 및 종합의견")):
        items = hb.get(key) or []
        print(f"\n## {label} — {len(items)}건")
        for x in items:
            head = " ".join(str(x[k]) + ("학년" if k == "학년" else "학기" if k == "학기" else "") for k in ("학년", "학기", "과목", "영역") if x.get(k) is not None)
            print(f"- [{head}] {x.get('내용') or '(읽지 못함)'}")
    mins, ratios, hakbu = side("수능최저.csv"), side("전형요소.csv"), side("학생부반영.csv")
    import gwonjang
    grows, gkinds = gwonjang.load(), gwonjang.load_kinds()
    print("\n## 목표 대학·전형별 공식 자료")
    for it in spec["항목"]:
        u, adm, unit, per = it["대학명"], it["전형명"], it["모집단위"], it["모집시기"]
        print(f"\n### {u} · {per} · {adm} · {unit}")
        same = lambda r: r["대학명"] == u and r["모집시기"] == per and r["전형명"].replace(" ", "") == adm.replace(" ", "")
        hit = lambda r, col: unit.replace(" ", "") in r[col].replace(" ", "")
        for r in ratios:
            if same(r) and hit(r, "모집단위목록"):
                parts = " + ".join(f"{k[3:]} {r[k]}" for k in r if k.startswith("비율_") and r[k])
                print(f"- 전형요소(4-2 인쇄 {r['원문쪽']}쪽): {r['선발방법']}" + (f"(선발비율 {r['선발비율']}%)" if r["선발비율"] else "") + f" {parts}" + (f" [비고: {r['비고']}]" if r.get("비고") else ""))
        m = [r for r in mins if same(r) and hit(r, "모집단위목록")]
        for r in m:
            print(f"- 수능 최저학력기준(4-2 인쇄 {r['원문쪽']}쪽): {r['세부내용']}" + (f" [비고: {r['비고']}]" if r.get("비고") else ""))
        if not m:
            print("- 수능 최저학력기준: 자료집 표에 행 없음(없다고 단정하지 않음, 모집요강 확인)")
        for r in hakbu:
            if same(r) and hit(r, "모집단위목록"):
                print(f"- 학생부 반영(4-3 인쇄 {r['원문쪽']}쪽): {r['상세및반영방법'][:400]}")
        st = gwonjang.status(grows, gkinds, u)
        ghit = gwonjang.lookup(grows, u, unit) if not st else []
        print("- 권장과목(자료집 PART 02, 참고 — 필수 이수 기준 아님):")
        if st:
            print(f"  {st}")
        elif not ghit:
            print(f"  '{unit}'이(가) 들어간 모집단위 행이 없음. 이름이 다르게 실렸을 수 있으니 `gwonjang.py --univ {u}`로 모집단위 목록을 확인한다(없으면 '자료집에 없음, 모집요강 확인 필요').")
        for r in ghit:
            for ln in gwonjang.show_row(r) + gwonjang.show_compare(r, student):
                print("  " + ln)
        print("- 조회: query.py --min / --ratio / --hakbu 로 같은 행을 다시 확인한다. 모집단위가 묶음 이름(계열·대학)으로 실린 전형은 위에서 빠질 수 있다.")
    print(f"\n## 더 읽을 자료(직접 열어 쪽수와 함께 인용)\n- 권장과목: 위 표는 {GUIDE} 의 PART 02를 옮긴 것(data/2028/권장과목.csv). 추천에 쓰기 전에 적힌 쪽을 열어 확인한다. 이수 대조는 과목 이름이 같은지만 본 것이고 '○과목 이상'·'또는' 조건은 풀이하지 않았다\n"
          "- 대학별 학생부전형 가이드북·전형시행계획: sources/ 아래 해당 대학 파일\n- 서류·면접의 세부 평가 내용은 자료집 표에 없다. 가이드북에서 확인한 것만 '참고'로 쓰고, 확인하지 못하면 '모집요강 확인 필요'로 둔다.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--student")
    ap.add_argument("--list", dest="list_")
    ap.add_argument("--check")
    a = ap.parse_args()
    if a.check:
        bad = check_plan(json.loads(Path(a.check).read_text(encoding="utf-8")))
        print("\n".join(bad) if bad else "형식 문제 없음")
        return 1 if bad else 0
    if not (a.student and a.list_):
        ap.error("--student 와 --list, 또는 --check 가 필요합니다")
    material(json.loads(Path(a.student).read_text(encoding="utf-8")), json.loads(Path(a.list_).read_text(encoding="utf-8")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
