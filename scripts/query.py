"""2028학년도 모집인원 DB 조회 도구.

대화형 상담에서 조건에 맞는 대학·전형·모집단위를 찾을 때 쓴다.
모든 값은 data/2028/모집인원.csv(주요사항 4-1 변환본)에서 그대로 읽으며, 추정값을 만들지 않는다.

예)
  python3 scripts/query.py --univ 서울대 --period 정시 --unit 경영
  python3 scripts/query.py --unit 컴퓨터 --region 서울 경기 --type 학생부위주(교과) --csv out.csv
  python3 scripts/query.py --univ 연세 --group          # 전형 단위로 묶어 보기
  python3 scripts/query.py --min --univ 고려대학교 --unit 경영   # 수능 최저학력기준(자료집 4-2)
  python3 scripts/query.py --suneung --univ 연세대학교 --period 정시   # 수능 반영방법(자료집 4-4)
  python3 scripts/query.py --result --univ 가천대학교 --unit 간호 --period 수시   # 전년도(2026학년도) 입시결과(어디가)

검색어는 부분 일치다. --univ 는 여러 개를 주면 하나라도 맞는 대학, --unit/--adm 은 모두 포함하는 행을 찾는다.
"""
import argparse
import csv
import sys
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "2028" / "모집인원.csv"
SOURCE = "대교협 「2028학년도 대학입학전형시행계획 주요사항(4-1)」, 자료 기준일 2026. 10. 20."
COLS = ["대학명", "지역", "캠퍼스", "모집시기", "정원구분", "전형유형", "전형명", "모집단위", "모집인원", "전형합계(원문)", "비고", "원문쪽", "PDF쪽"]


def load():
    with open(DB, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def search(rows, univ=(), unit=(), adm=(), period=(), type_=(), region=(), quota="정원내", include_zero=False):
    out = []
    # 정식 대학명을 그대로 주면 그 대학만 찾는다('서울대학교'가 '남서울대학교'에 걸리지 않게).
    names = {r["대학명"] for r in rows}
    exact = {t for t in univ if t in names}
    for r in rows:
        if quota and quota != "전체" and r["정원구분"] != quota:
            continue
        if univ and not any((r["대학명"] == t) if t in exact else (t in r["대학명"]) for t in univ):
            continue
        if unit and not all(t in r["모집단위"] for t in unit):
            continue
        if adm and not all(t in r["전형명"] for t in adm):
            continue
        # '정시'는 정시(가)·(나)·(다) 모두, '정시(가)'는 가군만
        if period and not any(r["모집시기"] == p or r["모집시기"].startswith(p + "(") for p in period):
            continue
        if type_ and r["전형유형"] not in type_:
            continue
        if region and r["지역"] not in region:
            continue
        if not include_zero and r["모집인원"] == "0" and r["전형합계(원문)"] == "0":
            continue
        out.append(r)
    return out


def count_text(r):
    if r["모집인원"] == "0" and r["전형합계(원문)"] != "0":
        return f"전형 총 {r['전형합계(원문)']}명 내"
    return r["모집인원"]


def group(rows):
    g = OrderedDict()
    for r in rows:
        k = (r["대학명"], r["캠퍼스"], r["모집시기"], r["정원구분"], r["전형유형"], r["전형명"])
        e = g.setdefault(k, {"n": 0, "sum": 0, "total": r["전형합계(원문)"], "page": r["원문쪽"]})
        e["n"] += 1
        e["sum"] += int(r["모집인원"])
    return g


MIN_DB = ROOT / "data" / "2028" / "수능최저.csv"
MIN_SOURCE = "대교협 「2028학년도 대학입학전형시행계획 주요사항(4-2)」 최저학력기준 표, 자료 기준일 2026. 10. 20."


def show_minimum(a):
    with open(MIN_DB, encoding="utf-8-sig", newline="") as f:
        rows = [dict(r, 모집단위=r["모집단위목록"]) for r in csv.DictReader(f)]
    rows = search(rows, a.univ, a.unit, a.adm, a.period, a.type_, a.region, a.quota, True)
    print(f"출처: {MIN_SOURCE}")
    print(f"결과 {len(rows):,}행 · 대학 {len({r['대학명'] for r in rows})}곳")
    print("※ 이 표에 행이 없는 전형은 자료집 4-2의 최저학력기준 표에 기재되지 않은 전형이다. '기준 없음'으로 단정하지 말고 모집요강으로 확인한다.\n")
    if a.csv:
        with open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=[k for k in rows[0] if k != "모집단위"] if rows else ["대학명"], extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        print(f"CSV 저장: {a.csv}\n")
    show = rows if a.limit == 0 else rows[: a.limit]
    cut = lambda t, n: t if len(t) <= n else t[:n] + "…"
    print(md_table(["대학", "시기", "전형명", "모집단위", "인원", "반영 영역 수", "최저학력기준 세부내용", "비고", "쪽"],
                   [[r["대학명"] + ("" if r["캠퍼스"] == "본교" else f"({r['캠퍼스']})"), r["모집시기"],
                     r["전형명"] + ("" if r["정원구분"] == "정원내" else " (정원외)"), cut(r["모집단위목록"], 70 if a.limit else 10000),
                     r["모집인원"], r["반영영역수"], r["세부내용"] or "(원문 빈칸)", r["비고"], r["원문쪽"]] for r in show]))
    if len(rows) > len(show):
        print(f"\n… {len(rows) - len(show):,}행 더 있음 (--limit 0 또는 --csv)")
    return 0


RATIO_DB = ROOT / "data" / "2028" / "전형요소.csv"
RATIO_SOURCE = "대교협 「2028학년도 대학입학전형시행계획 주요사항(4-2)」 전형별 전형요소 반영비율, 자료 기준일 2026. 10. 20."
ELEMS = ["학생부", "수능", "면접", "논술", "1단계성적", "실기", "서류", "기타"]


def ratio_text(r):
    """한 행(한 단계)의 전형요소 비율을 '서류 100' 같은 글로."""
    return " + ".join(f"{e} {r['비율_' + e]}" for e in ELEMS if r["비율_" + e])


def show_ratio(a):
    with open(RATIO_DB, encoding="utf-8-sig", newline="") as f:
        rows = [dict(r, 모집단위=r["모집단위목록"], **{"전형합계(원문)": ""}) for r in csv.DictReader(f)]
    rows = search(rows, a.univ, a.unit, a.adm, a.period, a.type_, a.region, a.quota, True)
    print(f"출처: {RATIO_SOURCE}")
    print(f"결과 {len(rows):,}행 · 대학 {len({r['대학명'] for r in rows})}곳")
    print("※ 단계별 전형은 1단계 행과 2단계 행이 따로 있다. 1단계의 선발비율(%)은 모집인원 대비 1단계 선발 배수(300 = 3배수)다. '서류'는 학교생활기록부, 실기·실적 증명서 등, '기타'는 체력검정, 인적성검사 등(원문 일러두기).")
    print("※ 같은 전형 안에서도 모집단위에 따라 전형요소와 비율이 다를 수 있다. 전형요소별 세부 반영방법은 모집요강을 확인한다.\n")
    if a.csv:
        with open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=[k for k in rows[0] if k not in ("모집단위", "전형합계(원문)")] if rows else ["대학명"], extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        print(f"CSV 저장: {a.csv}\n")
    show = rows if a.limit == 0 else rows[: a.limit]
    cut = lambda t, n: t if len(t) <= n else t[:n] + "…"
    print(md_table(["대학", "시기", "전형명", "모집단위", "인원", "선발방법", "선발비율(%)", "전형요소 반영비율(%)", "비고", "쪽"],
                   [[r["대학명"] + ("" if r["캠퍼스"] == "본교" else f"({r['캠퍼스']})"), r["모집시기"],
                     r["전형명"] + ("" if r["정원구분"] == "정원내" else " (정원외)"), cut(r["모집단위목록"], 70 if a.limit else 10000),
                     r["모집인원"], r["선발방법"], r["선발비율"], ratio_text(r), r["비고"], r["원문쪽"]] for r in show]))
    if len(rows) > len(show):
        print(f"\n… {len(rows) - len(show):,}행 더 있음 (--limit 0 또는 --csv)")
    return 0


HB_DB = ROOT / "data" / "2028" / "학생부반영.csv"
HB_SOURCE = "대교협 「2028학년도 대학입학전형시행계획 주요사항(4-3)」 학생부 반영방법, 자료 기준일 2026. 10. 20."


def show_hakbu(a):
    csv.field_size_limit(10 ** 8)
    with open(HB_DB, encoding="utf-8-sig", newline="") as f:
        rows = [dict(r, 모집단위=r["모집단위목록"], 정원구분=r["정원구분(4-1 기준)"], **{"전형합계(원문)": ""}) for r in csv.DictReader(f)]
    rows = search(rows, a.univ, a.unit, a.adm, a.period, a.type_, a.region, a.quota, True)
    print(f"출처: {HB_SOURCE}")
    print(f"결과 {len(rows):,}행 · 대학 {len({r['대학명'] for r in rows})}곳")
    print("※ 학생부교과를 전형요소로 반영하는 전형만 실려 있다(원문 일러두기). 같은 전형 안에서도 모집단위에 따라 반영교과·반영방법이 다를 수 있다.")
    print("※ 원문 표에는 정원구분 열이 없어 4-1에서 찾아 붙였다. 띄어쓰기는 원문과 다를 수 있다. 이 글만으로 대학별 환산점수를 계산하지 않는다. 세부 과목은 모집요강을 확인한다.\n")
    if a.csv:
        with open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=[k for k in rows[0] if k not in ("모집단위", "정원구분", "전형합계(원문)")] if rows else ["대학명"], extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        print(f"CSV 저장: {a.csv}\n")
    show = rows if a.limit == 0 else rows[: a.limit]
    cut = lambda t, n: t if len(t) <= n else t[:n] + "…"
    for r in show:
        print(f"### {r['대학명']}{'' if r['캠퍼스'] == '본교' else '(' + r['캠퍼스'] + ')'} · {r['모집시기']} · {r['전형명']}{'' if r['정원구분'] != '정원외' else ' (정원외)'} · {r['모집인원']}명 · 인쇄 {r['원문쪽']}쪽")
        print(f"- 모집단위: {cut(r['모집단위목록'], 200 if a.limit else 100000)}")
        print(f"- 점수산출 활용지표: {r['활용지표']}")
        print(f"- 반영교과 상세 및 반영방법: {r['상세및반영방법']}")
        print(f"- 반영과목: {r['반영과목'] if a.full else cut(r['반영과목'], 160) + ('' if len(r['반영과목']) <= 160 else ' (전체는 --full)')}")
        if r["비고"]:
            print(f"- 비고: {r['비고']}")
        print()
    if len(rows) > len(show):
        print(f"… {len(rows) - len(show):,}행 더 있음 (--limit 0 또는 --csv)")
    return 0


SN_DB = ROOT / "data" / "2028" / "수능반영.csv"
SN_SOURCE = "대교협 「2028학년도 대학입학전형시행계획 주요사항(4-4)」 대학수학능력시험 반영방법, 자료 기준일 2026. 10. 20."


def show_suneung(a):
    with open(SN_DB, encoding="utf-8-sig", newline="") as f:
        rows = [dict(r, 모집단위=r["모집단위목록"], 모집인원="", **{"전형합계(원문)": ""}) for r in csv.DictReader(f)]
    rows = search(rows, a.univ, a.unit, a.adm, a.period, a.type_, a.region, a.quota, True)
    print(f"출처: {SN_SOURCE}")
    print(f"결과 {len(rows):,}행 · 대학 {len({r['대학명'] for r in rows})}곳")
    print("※ 비율의 괄호는 '선택 반영', 괄호 없음은 '필수 반영'(원문 일러두기). 비율만으로 환산점수를 계산할 수 없다: 대학별 환산식·영어 등급 점수는 세부내용과 모집요강을 확인한다.\n")
    if a.csv:
        with open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
            keep = [k for k in rows[0] if k not in ("모집단위", "모집인원", "전형합계(원문)")] if rows else ["대학명"]
            w = csv.DictWriter(f, fieldnames=keep, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        print(f"CSV 저장: {a.csv}\n")
    show = rows if a.limit == 0 else rows[: a.limit]
    cut = lambda t, n: t if len(t) <= n else t[:n] + "…"
    print(md_table(["대학", "시기", "전형명", "모집단위", "4-1 인원 합", "활용지표", "국어", "수학", "영어", "탐구", "제2외/한문", "한국사", "영역 수", "탐구 과목", "세부내용", "비고", "쪽"],
                   [[r["대학명"] + ("" if r["캠퍼스"] == "본교" else f"({r['캠퍼스']})"), r["모집시기"],
                     r["전형명"] + ("" if r["정원구분"] == "정원내" else " (정원외)"), cut(r["모집단위목록"], 70 if a.limit else 10000),
                     r["4-1 모집인원 합"], r["활용지표"], r["국어_비율"], r["수학_비율"], r["영어_비율"], r["탐구_비율"],
                     r["제2외국어한문_비율"], r["한국사_비율"], r["반영영역수"], r["탐구_과목"], r["세부내용"], r["비고"], r["원문쪽"]] for r in show]))
    if len(rows) > len(show):
        print(f"\n… {len(rows) - len(show):,}행 더 있음 (--limit 0 또는 --csv)")
    return 0


RESULT_DB = ROOT / "data" / "입결" / "어디가_2026학년도_입시결과.csv"
JS_DB = ROOT / "data" / "입결" / "어디가_2026학년도_정시결과.csv"
SS_DB = ROOT / "data" / "입결" / "어디가_2026학년도_수시결과.csv"


def show_result(a):
    """전년도 입시결과(어디가). 2028학년도와 체제가 다른 2026학년도 결과이므로 언제나 '참고'다."""
    print("출처: 대입정보포털 어디가(www.adiga.kr) — 2027학년도 화면의 '전년도 입시결과' = 2026학년도 입시 결과")
    print("※ [참고] 2026학년도는 내신 9등급제·선택형 수능 체제다. 2028학년도(내신 5등급제·통합형 수능)와 척도가 달라 그대로 비교할 수 없다.")
    print("※ 학과·전형 이름은 2026~2027학년도 기준이라 2028학년도 모집단위·전형명과 다를 수 있다. 빈칸·'-'는 어디가에 값이 없는 것이다.")
    cut = lambda rows: rows if a.limit == 0 else rows[: a.limit]

    def more(rows, show):
        if len(rows) > len(show):
            print(f"\n… {len(rows) - len(show):,}행 더 있음 (--limit 0 또는 --csv)")

    if RESULT_DB.exists():
        with open(RESULT_DB, encoding="utf-8-sig", newline="") as f:
            rows = [dict(r, 모집단위=r["학과명"] + " " + r["학과(표시명)"], 모집인원="1", **{"전형합계(원문)": ""}) for r in csv.DictReader(f)]
        rows = search(rows, a.univ, a.unit, a.adm, a.period, a.type_, a.region, a.quota, True)
        print(f"\n[1] 전형정보 화면 — 경쟁률·등급 컷 (수시 중심) · {len(rows):,}행")
        print("   컷은 화면에 표시된 '등급' 값과 기준(50%·70%)이다. 산출 방식(반영 교과·학년 등)은 대학마다 다르다.\n")
        show = cut(rows)
        print(md_table(["대학", "학과", "시기", "전형유형", "전형명", "경쟁률", "모집인원(어디가)", "컷1", "컷2", "비고"],
                       [[r["대학명"] + ("" if r["캠퍼스"] == "본교" else f"({r['캠퍼스']})"), r["학과명"], r["모집시기"], r["전형유형"],
                         r["전형명"] + ("" if r["정원구분"] == "정원내" else " (정원외)"), r["경쟁률"], r["모집인원(어디가 표시)"],
                         (r["컷1_기준"] + " " + r["컷1_등급"]).strip() or "-", (r["컷2_기준"] + " " + r["컷2_등급"]).strip() or "-", r["비고"]] for r in show]))
        more(rows, show)
    else:
        print("\n[1] 전형정보 화면(경쟁률·등급 컷) 자료는 아직 없다.")
    if SS_DB.exists() and not (a.period and not any(p.startswith("수시") for p in a.period)) and not a.region:
        with open(SS_DB, encoding="utf-8-sig", newline="") as f:
            rows = [dict(r, 정원구분="", 지역="", 모집인원="1", **{"전형합계(원문)": ""}) for r in csv.DictReader(f)]
        rows = [r for r in search(rows, a.univ, a.unit, a.adm, a.period, (), (), "전체", True)
                if not a.type_ or any(r["전형유형"] in t.replace(" ", "") for t in a.type_)]
        print(f"\n[3] 학생부종합·학생부교과 전형 결과 — 학생부 환산점수·환산등급 (수시) · {len(rows):,}행")
        print("   대학이 어디가에 제출한 표다. 환산등급·환산점수는 대학별 반영 교과·환산식으로 낸 값이라 대학끼리, 또 학생부 단순 평균등급과 그대로 비교할 수 없다(9등급제 기준).\n")
        show = cut(rows)
        print(md_table(["대학", "모집단위", "유형", "전형명", "모집(최종)", "경쟁률", "충원", "환산등급 50%", "환산등급 70%", "환산점수 50%", "환산점수 70%", "총점", "미제출 사유"],
                       [[r["대학명"] + ("" if r["캠퍼스"] == "본교" else f"({r['캠퍼스']})"), r["모집단위"], r["전형유형"], r["전형명"], r["모집인원_최종"], r["경쟁률"], r["충원인원"],
                         r["학생부환산등급_50%"], r["학생부환산등급_70%"], r["학생부환산점수_50%"], r["학생부환산점수_70%"], r["학생부총점"], r["미제출사유"]] for r in show]))
        more(rows, show)
    if JS_DB.exists() and not (a.period and all(p == "수시" for p in a.period)) and not (a.type_ and "수능위주" not in a.type_) and not a.region:
        with open(JS_DB, encoding="utf-8-sig", newline="") as f:
            rows = [dict(r, 정원구분="", 전형유형="수능위주", 지역="", 모집인원="1", **{"전형합계(원문)": ""}) for r in csv.DictReader(f)]
        rows = search(rows, a.univ, a.unit, a.adm, a.period, (), (), "전체", True)
        print(f"\n[2] 수능위주전형 전형 결과 — 환산점수·백분위 (정시) · {len(rows):,}행")
        print("   대학이 어디가에 제출한 표다. 환산점수는 대학별 만점·환산식이 달라 대학끼리 비교할 수 없다. 백분위·등급 칸은 표의 '백분위 50%'·'백분위 70%' 아래 값을 그대로 옮긴 것이며, 산출 기준(최종등록자 여부 등)은 대학 발표 자료를 확인한다.\n")
        show = cut(rows)
        print(md_table(["대학", "모집단위", "시기", "전형명", "모집(최종)", "경쟁률", "충원", "환산 50%", "환산 70%", "평균백분위 50%", "평균백분위 70%", "영어등급 50%", "영어등급 70%", "미제출 사유"],
                       [[r["대학명"] + ("" if r["캠퍼스"] == "본교" else f"({r['캠퍼스']})"), r["모집단위"], r["모집시기"], r["전형명"], r["모집인원_최종"], r["경쟁률"],
                         r["충원인원"], r["환산점수_50%"], r["환산점수_70%"], r["백분위50%_평균백분위"], r["백분위70%_평균백분위"],
                         r["백분위50%_영어등급"], r["백분위70%_영어등급"], r["미제출사유"]] for r in show]))
        more(rows, show)
        if a.csv:
            with open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
                keep = [k for k in rows[0] if k not in ("정원구분", "전형유형", "지역", "모집인원", "전형합계(원문)")] if rows else ["대학명"]
                w = csv.DictWriter(f, fieldnames=keep, extrasaction="ignore")
                w.writeheader()
                w.writerows(rows)
            print(f"\n정시 결과 CSV 저장: {a.csv}")
    return 0


def md_table(head, lines):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join(["---"] * len(head)) + "|"]
    out += ["| " + " | ".join(str(c).replace("|", "/") for c in l) + " |" for l in lines]
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--univ", nargs="*", default=[], help="대학명(부분 일치, 하나라도)")
    p.add_argument("--unit", nargs="*", default=[], help="모집단위(부분 일치, 모두)")
    p.add_argument("--adm", nargs="*", default=[], help="전형명(부분 일치, 모두)")
    p.add_argument("--period", nargs="*", default=[], help="수시 | 정시 | 정시(가) | 정시(나) | 정시(다) | 전형기간자율")
    p.add_argument("--type", dest="type_", nargs="*", default=[], help="학생부위주(교과) | 학생부위주(종합) | 논술위주 | 수능위주 | 실기/실적위주 | 기타")
    p.add_argument("--region", nargs="*", default=[], help="지역(서울, 경기 …)")
    p.add_argument("--quota", default="정원내", choices=["정원내", "정원외", "전체"])
    p.add_argument("--include-zero", action="store_true", help="모집인원 0명(수시 미충원 이월 등)도 포함")
    p.add_argument("--group", action="store_true", help="전형 단위로 묶어 출력")
    p.add_argument("--suneung", action="store_true", help="모집인원 대신 수능 반영방법(자료집 4-4: 활용지표·영역별 비율)을 조회")
    p.add_argument("--hakbu", action="store_true", help="모집인원 대신 학생부 반영방법(자료집 4-3)을 조회")
    p.add_argument("--full", action="store_true", help="--hakbu에서 반영과목 목록을 줄이지 않고 모두 출력")
    p.add_argument("--ratio", action="store_true", help="모집인원 대신 전형요소 반영비율·선발 단계(자료집 4-2)를 조회")
    p.add_argument("--min", dest="minimum", action="store_true", help="모집인원 대신 수능 최저학력기준(자료집 4-2)을 조회")
    p.add_argument("--result", action="store_true", help="모집인원 대신 전년도(2026학년도) 입시결과(어디가)를 조회 — 참고용")
    p.add_argument("--limit", type=int, default=60, help="화면 출력 행 수(기본 60, 0=전부)")
    p.add_argument("--csv", help="결과 전체를 CSV로 저장할 경로")
    a = p.parse_args(argv)

    if a.ratio:
        return show_ratio(a)
    if a.hakbu:
        return show_hakbu(a)
    if a.minimum:
        return show_minimum(a)
    if a.suneung:
        return show_suneung(a)
    if a.result:
        return show_result(a)
    rows = search(load(), a.univ, a.unit, a.adm, a.period, a.type_, a.region, a.quota, a.include_zero)
    total = sum(int(r["모집인원"]) for r in rows)
    print(f"출처: {SOURCE}")
    print(f"결과 {len(rows):,}건 · 모집단위별 모집인원 합 {total:,}명 · 대학 {len({r['대학명'] for r in rows})}곳\n")

    if a.csv:
        with open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLS)
            w.writeheader()
            w.writerows(rows)
        print(f"CSV 저장: {a.csv}\n")

    if a.group:
        g = group(rows)
        items = list(g.items())
        show = items if a.limit == 0 else items[: a.limit]
        print(md_table(["대학", "캠퍼스", "시기", "정원", "전형유형", "전형명", "해당 모집단위 수", "해당 인원 합", "전형 전체(원문)", "쪽"],
                       [[k[0], k[1], k[2], k[3], k[4], k[5], e["n"], e["sum"], e["total"], e["page"]] for k, e in show]))
        if len(items) > len(show):
            print(f"\n… 전형 {len(items) - len(show):,}개 더 있음 (--limit 0 또는 --csv)")
    else:
        show = rows if a.limit == 0 else rows[: a.limit]
        print(md_table(["대학", "지역", "시기", "전형유형", "전형명", "모집단위", "인원", "쪽"],
                       [[r["대학명"] + ("" if r["캠퍼스"] == "본교" else f"({r['캠퍼스']})"), r["지역"], r["모집시기"], r["전형유형"],
                         r["전형명"] + ("" if r["정원구분"] == "정원내" else " (정원외)"), r["모집단위"], count_text(r), r["원문쪽"]] for r in show]))
        if len(rows) > len(show):
            print(f"\n… {len(rows) - len(show):,}건 더 있음 (--limit 0 또는 --csv)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
