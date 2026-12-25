"""상담 결과를 한 장의 HTML 화면으로 만든다. (입력 = 학생 성적, 결과 = 대학·전형 표)

두 가지로 쓴다.
  1) 조건으로 찾아 만들기 (query.py 와 같은 조건)
     python3 scripts/make_html.py --student students/홍길동.json --univ 서강대학교 --period 수시 --unit 경영
  2) 골라 둔 목록으로 만들기 (판정·메모 포함)
     python3 scripts/make_html.py --student students/홍길동.json --list students/홍길동_목록.json

목록 파일 형식:
  {"제목": "…", "항목": [{"대학명": "…", "캠퍼스": "본교", "모집시기": "수시", "정원구분": "정원내", "전형명": "…", "모집단위": "…",
                          "최저판정": "충족|미충족|확인 필요", "판정근거": "국2+수2+영2=6", "메모": "…",
                          "전년도입결": {"학과명": "2026학년도 이름", "전형명": "2026학년도 이름"},      ← 이름이 바뀐 경우에만(선택)
                          "환산식": {"전형·표제": "…", "적용범위": "…"}}]}      ← 정시만(선택). hwansan_calc.py --rows 의 이름 그대로. 단계별이면 목록으로 여러 개

모든 값은 data/2028 의 CSV(자료집 4-1·4-2·4-4 변환본)에서 그대로 가져온다. 추정값은 만들지 않는다.
'전년도 입결(참고)' 칸은 data/입결 의 어디가 2026학년도 결과에서 이름이 정확히 같은 행이 하나일 때만 붙인다.
'최저판정'은 상담 중 사람이(또는 대화에서) 세부내용 문장을 읽고 정한 값만 표시하며, 이 도구가 스스로 판정하지 않는다.
결과 파일 기본 위치: output/상담결과.html (output/ 과 students/ 는 저장소에 올라가지 않는다)
"""
import argparse
import csv
import html
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import query  # noqa: E402
import pyeonggyun
import bowan
import hwansan_calc
import naesin  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "2028"
MAX_ROWS = 400


def norm(s):
    return re.sub(r"[\s·･∙ㆍ.]", "", s)


def adm_key(s):
    """전형명 비교용: 자료집 사이에 괄호 표기만 다른 전형명(닫는 괄호 누락 등)이 있어 괄호는 빼고 견준다."""
    return norm(s).replace("(", "").replace(")", "")


def load_side(name):
    """수능최저·수능반영 표를 (대학,캠퍼스,시기,정원,전형명) 으로 묶는다."""
    idx = defaultdict(list)
    path = DATA / name
    if not path.exists():
        return idx
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            r["_units"] = norm(r["모집단위목록"])
            idx[(r["대학명"], r["캠퍼스"], r["모집시기"], r["정원구분"], adm_key(r["전형명"]))].append(r)
    return idx


def side_rows(idx, r):
    """이 모집단위가 들어 있는 행들. 모집단위 이름이 목록 안에서 구분자(: , /)로 둘러싸여 있어야 한다."""
    key = (r["대학명"], r["캠퍼스"], r["모집시기"], r["정원구분"], adm_key(r["전형명"]))
    pat = re.compile(r"(^|[:,/])" + re.escape(norm(r["모집단위"])) + r"($|[,/])")
    return [x for x in idx.get(key, []) if pat.search(x["_units"])]


def norm_r(s):
    """입결을 이을 때의 이름 비교: 공백·가운뎃점·붙임표(-) 차이만 무시한다."""
    return norm(s).replace("-", "")


def load_results():
    """전년도(2026학년도) 입결을 이름으로 묶는다."""
    cut, js = defaultdict(list), defaultdict(list)
    if query.RESULT_DB.exists():
        with open(query.RESULT_DB, encoding="utf-8-sig", newline="") as f:
            for x in csv.DictReader(f):
                cut[(x["대학명"], x["캠퍼스"], x["모집시기"], x["정원구분"], norm_r(x["전형명"]), norm_r(x["학과명"]))].append(x)
    if query.JS_DB.exists():
        with open(query.JS_DB, encoding="utf-8-sig", newline="") as f:
            for x in csv.DictReader(f):
                js[(x["대학명"], x["캠퍼스"], x["모집시기"], norm_r(x["전형명"]), norm_r(x["모집단위"]))].append(x)
    return cut, js


def result_cell(r, results, link=None):
    """전년도 입결 칸.

    기본: 대학·캠퍼스·시기·전형명·모집단위 이름이 2028학년도와 모두 같은 행이 하나일 때만 값을 보여 준다.
    link(목록 파일의 "전년도입결": {"학과명": …, "전형명": …}): 이름이 바뀐 경우 상담에서 정한 2026학년도 이름으로 잇고, 그 이름을 화면에 밝힌다.
    없거나 여럿이면 값을 고르지 않는다.
    """
    cut, js = results[:2]
    me = results[2] if len(results) > 2 else None      # 학생 평균백분위(확인 완료·백분위 입력이 모두 있을 때만)
    link = link or {}
    unit, adm = link.get("학과명") or r["모집단위"], link.get("전형명") or r["전형명"]
    key = (r["대학명"], link.get("캠퍼스") or r["캠퍼스"], r["모집시기"], norm_r(adm), norm_r(unit))
    a = cut.get(key[:3] + (r["정원구분"],) + key[3:], [])
    j = js.get(key, []) if r["모집시기"].startswith("정시") else []
    named = f'<div class="muted">2026 이름(상담에서 연결): {e(unit)} · {e(adm)}</div>' if link else ""
    if len(a) > 1 or len(j) > 1:
        return f'<span class="muted">같은 이름의 행이 {max(len(a), len(j))}개 — 대화에서 확인</span>' + named
    parts = []
    if j:
        x = j[0]
        if x["환산점수_50%"] or x["환산점수_70%"]:
            parts.append(f'환산점수 50% <b>{e(x["환산점수_50%"] or "–")}</b> · 70% <b>{e(x["환산점수_70%"] or "–")}</b>')
        if x["백분위50%_평균백분위"] or x["백분위70%_평균백분위"]:
            parts.append(f'평균백분위 50% <b>{e(x["백분위50%_평균백분위"] or "–")}</b> · 70% <b>{e(x["백분위70%_평균백분위"] or "–")}</b>')
            if me is not None:
                cmp_ = pyeonggyun.compare(me, x)
                diffs = [f'{c}보다 <b>{e(pyeonggyun.sign(d))}</b>' for c, _, d, _ in cmp_ if d is not None]
                skip = sorted({sh for _, _, d, sh in cmp_ if d is None})
                if diffs:
                    parts.append(f'학생 평균백분위 {e(pyeonggyun.one(me))} → ' + " · ".join(diffs) + ' <span class="muted">(학생 값 − 2026 값)</span>')
                if skip:
                    parts.append(f'<span class="muted">학생 값과의 차이 계산 안 함 — {e("; ".join(skip))}</span>')
        if x["미제출사유"]:
            parts.append(f'미제출 사유: {e(x["미제출사유"])}')
        if x["경쟁률"]:
            parts.append(f'경쟁률 {e(x["경쟁률"])} <span class="muted">(전형 결과 표)</span>')
        if not parts:
            parts.append('<span class="muted">값 없음</span>')
    elif a:
        x = a[0]
        if x["컷1_등급"] or x["컷2_등급"]:
            parts.append(" · ".join(f'{e(x[b + "_기준"])} <b>{e(x[b + "_등급"])}</b>' for b in ("컷1", "컷2") if x[b + "_등급"]) + ' <span class="muted">등급(9등급제)</span>')
        else:
            parts.append('<span class="muted">등급 컷 없음</span>')
        if x["경쟁률"]:
            parts.append(f'경쟁률 {e(x["경쟁률"])} <span class="muted">(전형정보 화면)</span>')
        if x["비고"]:
            parts.append(f'<span class="muted">[{e(x["비고"])}]</span>')
    else:
        return '<span class="muted">이름이 같은 행 없음</span>' + named
    return tag("ref", "참고 2026") + "<br>" + "<br>".join(parts) + named


class Hwansan:
    """'환산점수' 칸. 식과 계산은 hwansan_calc.py 의 것을 그대로 쓴다.

    환산식 표의 적용범위는 '인문계열', '공과대학'처럼 묶음 이름이라 모집단위를 자동으로 잇지 않는다.
    목록 파일의 "환산식"으로 원문을 확인해 이은 행만 계산하고, 이은 적용범위를 화면에 밝힌다.
    """

    def __init__(self, student):
        self.rows, self.tables = hwansan_calc.rows_all(), hwansan_calc.load("수능환산표_시범.csv")
        self.su = (student or {}).get("수능") if (student or {}).get("확인완료") is True else None
        self.real = ((self.su or {}).get("성적구분") or "").startswith("실채점")

    def links(self, univ, link):
        return [hwansan_calc.find_link(self.rows, univ, x) for x in ([link] if isinstance(link, dict) else link or [])]

    def one(self, r):
        x = hwansan_calc.row_result(r, self.su or {}, self.tables) if self.su or r["계산상태"] != "계산 가능" else {**r, "값": None}
        src = f'{x["근거자료"]} ' + ("(한글 파일, 쪽 번호 없음)" if ".hwp" in x["근거자료"] else f'인쇄 {x["인쇄쪽"] or "–"}쪽')
        step = f'<b>{e(x["단계"])}</b> ' if x["단계"] else ""
        out, how = "", ""
        if x["계산상태"] != "계산 가능":
            out = f'{step}{tag("none", "계산하지 않음")}<div>{e(x["계산상태"])}: {e(x["상태 사유"])}</div>'
        elif not self.su:
            out = f'{step}<span class="muted">학생 성적 확인 전 — 계산하지 않음</span>'
        elif x["빠진입력"]:
            out = f'{step}<span class="muted">계산하지 않음 — 입력값 없음: {e(", ".join(x["빠진입력"]))}</span>'
        else:
            why = ([] if self.real else ["실채점 아님"]) + (["풀이 포함"] if x["상태 사유"] else [])
            kind = ("ref", "참고 — " + "·".join(why)) if why else ("ok", "시행계획 기준")
            out = f'{step}{tag(*kind)}<div class="score1"><b>{e(x["값"])}</b> / {e(x["만점"] if x["만점"] is not None else "만점은 원문에 없음")}</div>'
            for label, v in x["따로"]:
                other = label.startswith("다른 읽기")
                out += f'<div class="muted">{"" if other else "따로: "}{e(label)} <b>{e("입력값 없음" if v is None else v)}</b>{"" if other else " (합산하지 않음)"}</div>'
            how = f'<div>계산: {e(x["과정"])}</div>' + (f'<div>풀이: {e(x["상태 사유"])}</div>' if x["상태 사유"] else "")
        scope = x["적용범위(원문)"]
        long = len(scope) > 45            # 긴 묶음 이름은 앞부분만 보이고 전체는 펼친 칸에 싣는다
        out += f'<div class="muted">적용범위: {e(scope[:45] + "… (전체는 아래)" if long else scope)}</div>'
        how += f'<div>적용범위(전체): {e(scope)}</div>' if long else ""
        return out + f'<details class="must"><summary>유의 사항·근거 (꼭 확인)</summary>{how}' + (f'<div>비고: {e(x["비고"])}</div>' if x["비고"] else "") + f'<div>근거: {e(src)}, {e(x["전형·표제(원문)"])}</div></details>'

    def cell(self, r, link, ratio_rows):
        if not r["모집시기"].startswith("정시"):
            return '<span class="muted">–</span>'
        if link:
            return "<hr>".join(self.one(x) for x in self.links(r["대학명"], link))
        if ratio_rows and not any(x["비율_수능"] for x in ratio_rows):
            return '<span class="muted">전형요소 표에 수능 없음</span>'
        mine = [x for x in self.rows if x["대학명"] == r["대학명"]]
        if not mine:
            return tag("none", "아직 옮기지 않음") + ' <span class="muted">모집요강 확인</span>'
        if all(x["계산상태"] != "계산 가능" for x in mine):
            why = "".join(f'<div>{e(x["적용범위(원문)"])} — {e(x["계산상태"])}: {e(x["상태 사유"])}</div>' for x in mine)
            return tag("none", "계산하지 않음") + f'<div>{e(" / ".join(dict.fromkeys(x["계산상태"] for x in mine)))}</div><details class="must"><summary>사유 보기</summary>{why}</details>'
        return '<span class="muted">미연결 — 대화에서 이 전형·모집단위의 식을 확인한 뒤 계산</span>'


def scope_warning(r, x):
    """이은 식의 적용범위 글에 모집단위 이름이 그대로 없거나 '제외' 글과 함께 있으면, 사람이 다시 보도록 알리는 글."""
    unit, scope = norm(re.sub(r"\(.*", "", r["모집단위"])), norm(x["적용범위(원문)"])
    if any(unit in g and "제외" in g for g in re.findall(r"\(([^()]*)\)", scope)):
        return "적용범위의 '제외' 글 안에 이 모집단위 이름이 있음 — 잘못 이은 것일 수 있음"
    return "" if unit in scope else "적용범위에 모집단위 이름이 그대로 적혀 있지 않음 — 원문에서 계열·대학 소속을 확인했는지 볼 것"


def e(s):
    return html.escape(str(s if s is not None else ""))


GCLS = {"수시": "g0", "정시(가)": "g1", "정시(나)": "g2", "정시(다)": "g3"}      # 군별 색


def tag(kind, text):
    return f'<span class="tag {kind}">{e(text)}</span>'


def plan_block(plan):
    """'학생부 보완 추천' 칸. 추천은 대상(대학·전형)별로 묶고, 구분(확정·참고·일반 조언)을 꼬리표로 붙인다."""
    groups = {}
    for it in plan.get("추천", []):
        groups.setdefault(it["대상"], []).append(it)
    cls = {"확정": "ok", "참고": "ref", "일반 조언": "adv"}
    out = ""
    for target, items in groups.items():
        out += f'<div class="plan"><h3>{e(target)}</h3><ul>'
        for it in sorted(items, key=lambda x: bowan.KINDS.index(x["구분"])):
            out += f'<li>{tag(cls[it["구분"]], it["구분"])} <b>{e(it["해야 할 일"])}</b>'
            if it.get("시기"):
                out += f' <span class="when">{e(it["시기"])}</span>'
            if it.get("학생 현황"):
                out += f'<div class="now">학생 현황: {e(it["학생 현황"])}</div>'
            out += f'<div class="src">근거: {e(it["근거"])}</div>' if it.get("근거") else '<div class="src">출처 없음 — 일반적인 조언</div>'
            out += "</li>"
        out += "</ul></div>"
    if plan.get("읽은 학생부 범위"):
        out += f'<p class="fine">읽은 학생부 범위: {e(plan["읽은 학생부 범위"])}</p>'
    return out


def student_block(s):
    if not s:
        return '<p class="muted">학생 자료가 연결되지 않았습니다. 성적표·학생부를 첨부하면 이 칸에 표시됩니다.</p>'
    su, hb = s.get("수능", {}), s.get("학생부", {}) or {}
    note = {k: v for k, v in (s.get("읽기상태") or {}).items() if v and not k.startswith("_")}

    def v(area, key):
        x = (su.get(area) or {}).get(key)
        return "–" if x is None else e(x)

    areas = ["국어", "수학", "영어", "한국사", "통합사회", "통합과학", "제2외국어/한문"]
    grade_only = {"영어", "한국사", "제2외국어/한문"}
    head = "".join(f"<th>{e(a)}</th>" for a in areas)
    rows = ""
    for key in ("표준점수", "백분위", "등급"):
        rows += f"<tr><th>{key}</th>" + "".join(
            "<td class='na'>–</td>" if (a in grade_only and key != "등급") else f"<td>{v(a, key)}</td>" for a in areas) + "</tr>"
    name = (s.get("학생") or {}).get("표시이름") or "(이름 없음)"
    ok = s.get("확인완료")
    kind = su.get("성적구분") or ""
    out = f'<div class="who"><b>{e(name)}</b> · {e(su.get("시험") or "시험 미입력")} · '
    out += (tag("t", "실채점(성적표)") if kind.startswith("실채점") else tag("warn", (kind or "성적구분 미입력") + " — 결과는 참고용")) + " "
    out += (tag("ok", "확인 완료") if ok else tag("warn", "확인 전 — 판정에 쓰지 않음")) + "</div>"
    out += f'<table class="score"><thead><tr><th></th>{head}</tr></thead><tbody>{rows}</tbody></table>'
    g1, g2 = hb.get("전교과_평균등급"), hb.get("국영수사과_평균등급")
    out += f'<p class="line">학생부 교과(5등급제): 전 교과 평균 <b>{e(g1) if g1 is not None else "–"}</b> · 국·영·수·사·과 평균 <b>{e(g2) if g2 is not None else "–"}</b>'
    if hb.get("계산방법"):
        out += f' <span class="muted">({e(hb["계산방법"])})</span>'
    out += "</p>"
    an = naesin.analyze(s)
    if an["과목수"]:
        cells = [(k, v) for k, v in an["조합별"].items()] + [(k, v) for k, v in an["교과군별"].items() if v[1]] + list(an["학기별"].items())
        out += ('<table class="score naesin"><thead><tr><th>교과 분석</th>' + "".join(f"<th>{e(k)}</th>" for k, _ in cells) + "</tr></thead><tbody>"
                "<tr><th>평균등급</th>" + "".join(f"<td>{e(v[0])}</td>" for _, v in cells) + "</tr>"
                "<tr><th>과목 수</th>" + "".join(f"<td>{v[1]}</td>" for _, v in cells) + "</tr></tbody></table>"
                f'<p class="muted">교과 분석: {e(an["계산방법"])} · 반영 {an["과목수"]}과목' + (f' · 제외 {an["제외"]}과목' if an["제외"] else "") +
                " · 대학별 반영 교과·학년 비율·환산점수가 아니므로 대학별 학생부 반영방법은 따로 확인</p>")
    if note:
        out += '<p class="line">' + tag("warn", "읽기 불확실") + " " + " · ".join(f"{e(k)}: {e(t)}" for k, t in note.items()) + "</p>"
    return out


def build_rows(rows, picks, mins, sns, results, ratios, hs):
    out, last = [], None
    label = {"수시": "수시모집 (최대 6회 지원)", "정시(가)": "정시 가군 (1회)", "정시(나)": "정시 나군 (1회)", "정시(다)": "정시 다군 (1회)"}
    for i, r in enumerate(rows):
        p = picks[i] if picks else {}
        if r["모집시기"] != last:  # 모집시기(군)별로 묶어 비교하기 쉽게 한다
            last = r["모집시기"]
            n = sum(1 for x in rows if x["모집시기"] == last)
            out.append(f'<tr class="grp {GCLS.get(last, '')}"><td colspan="11">{e(label.get(last, last))} · {n}건</td></tr>')
        m, s = side_rows(mins, r), side_rows(sns, r)
        rt = side_rows(ratios, r)
        if rt:
            steps = list(dict.fromkeys((x["선발방법"] if x["선발방법"] == "일괄합산" else f'{x["선발방법"]}({x["선발비율"]}%)') + " " + query.ratio_text(x) for x in rt))
            rtxt = '<div class="ratio">' + "<br>".join(e(t) for t in steps) + "</div>"
            rsrc = ", ".join(dict.fromkeys(f"4-2 {x['원문쪽']}쪽" for x in rt))
        else:
            rtxt, rsrc = '<div class="ratio muted">전형요소: 자료집 표에 없음</div>', ""
        cnt = query.count_text(r) + ("" if "전형 총" in query.count_text(r) else "명")
        # 수능최저
        if m:
            mtxt = "<br>".join(e(x["세부내용"] or "(원문 빈칸)") + (f' <span class="muted">[{e(x["비고"])}]</span>' if x["비고"] else "") for x in m)
            msrc = ", ".join(dict.fromkeys(f"4-2 {x['원문쪽']}쪽" for x in m))
        else:
            mtxt = tag("none", "자료집 표에 없음") + ' <span class="muted">모집요강 확인</span>'
            msrc = ""
        judge = p.get("최저판정")
        jtxt = ""
        if judge:
            kind = {"충족": "ok", "미충족": "bad"}.get(judge, "warn")
            jtxt = tag(kind, ("확정 " if kind != "warn" else "") + judge) + (f'<div class="muted">{e(p.get("판정근거", ""))}</div>' if p.get("판정근거") else "")
        elif m:
            jtxt = '<span class="muted">미판정</span>'
        # 수능 반영(정시)
        if s:
            parts = []
            for x in s:
                ratio = " · ".join(f"{lab} {x[col]}" for lab, col in (("국", "국어_비율"), ("수", "수학_비율"), ("영", "영어_비율"), ("탐", "탐구_비율"),
                                                                    ("제2외", "제2외국어한문_비율"), ("한", "한국사_비율")) if x[col])
                parts.append(f'<b>{e(x["활용지표"])}</b> · {e(ratio)}' + (f'<details><summary>세부내용</summary>{e(x["세부내용"])}</details>' if x["세부내용"] else ""))
            stxt = "<br>".join(parts)
            ssrc = ", ".join(dict.fromkeys(f"4-4 {x['원문쪽']}쪽" for x in s))
        else:
            stxt, ssrc = ('<span class="muted">–</span>' if not r["모집시기"].startswith("정시") else tag("none", "자료집 표에 없음")), ""
        src = ", ".join(dict.fromkeys(x for part in (f"4-1 {r['원문쪽']}쪽", rsrc, msrc, ssrc) if part for x in part.split(", ")))
        uni = e(r["대학명"]) + ("" if r["캠퍼스"] == "본교" else f' <span class="muted">{e(r["캠퍼스"])}</span>')
        adm = e(r["전형명"]) + ("" if r["정원구분"] == "정원내" else ' <span class="muted">(정원외)</span>')
        memo = f'<div class="memo">{e(p["메모"])}</div>' if p.get("메모") else ""
        out.append(f'<tr><td><b>{uni}</b><div class="muted">{e(r["지역"])}</div></td><td>{e(r["모집단위"])}{memo}</td>'
                   f'<td><span class="tag t {GCLS.get(r["모집시기"], '')}">{e(r["모집시기"])}</span></td><td>{adm}<div class="muted">{e(r["전형유형"])}</div>{rtxt}</td>'
                   f'<td class="num">{e(cnt)}</td><td>{mtxt}</td><td>{jtxt}</td><td>{stxt}</td><td class="res hs">{hs.cell(r, p.get("환산식"), rt)}</td><td class="res">{result_cell(r, results, p.get("전년도입결"))}</td><td class="src">{e(src)}</td></tr>')
    return "\n".join(out)


CSS = """
:root{--ink:#17202e;--sub:#66758a;--faint:#98a3b3;--line:#e6eaf0;--bg:#f3f5f8;--card:#fff;--brand:#2b5ce6;--brandbg:#eaf0ff;
--ok:#087a5b;--okbg:#e2f6ee;--ref:#b45f06;--refbg:#fff2dc;--none:#5d6b7e;--nonebg:#eef1f5;--bad:#c92a2a;--badbg:#ffecec;
--g0:#6c4de0;--g0bg:#f1edff;--g1:#2b5ce6;--g1bg:#eaf0ff;--g2:#0b8f7a;--g2bg:#e3f6f2;--g3:#d97a06;--g3bg:#fff3e0}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 "Pretendard Variable",Pretendard,-apple-system,"Apple SD Gothic Neo","Noto Sans KR","Malgun Gothic",sans-serif;letter-spacing:-.01em;font-feature-settings:"tnum";-webkit-font-smoothing:antialiased}
.wrap{max-width:1520px;margin:0 auto;padding:28px 24px 48px}
h1{font-size:26px;line-height:1.3;font-weight:800;letter-spacing:-.03em;margin:0 0 6px}
.sub{color:var(--sub);font-size:13px;margin-bottom:22px}
section{background:var(--card);border-radius:20px;padding:22px 24px;margin-bottom:16px;box-shadow:0 1px 2px rgba(23,32,46,.04),0 8px 24px -12px rgba(23,32,46,.10)}
h2{font-size:17px;font-weight:700;letter-spacing:-.02em;margin:0 0 14px;display:flex;align-items:center;gap:10px}
h2 .n{display:inline-flex;width:26px;height:26px;border-radius:9px;background:var(--brand);color:#fff;font-size:13px;font-weight:700;align-items:center;justify-content:center}
.who{margin-bottom:12px;font-size:15px}.who b{font-size:17px}.line{margin:10px 0 0}.muted{color:var(--sub);font-size:12px}
table{border-collapse:separate;border-spacing:0;width:100%}
table.score{max-width:780px;border:1px solid var(--line);border-radius:14px;overflow:hidden}
table.score.naesin{max-width:none;margin-top:12px;font-size:13px}
table.score th,table.score td{border-bottom:1px solid var(--line);border-right:1px solid var(--line);padding:8px 10px;text-align:center}
table.score tr>*:last-child{border-right:0}table.score tr:last-child>*{border-bottom:0}
table.score th{background:#f7f9fc;font-weight:600;font-size:12.5px;color:var(--sub)}table.score td{font-weight:600}td.na{color:var(--faint);font-weight:400}
.tablewrap{overflow-x:auto;border:1px solid var(--line);border-radius:16px}
table.list{min-width:1500px}td.hs{min-width:210px;max-width:300px}td.hs hr{border:0;border-top:1px dashed var(--line);margin:8px 0}.score1{font-size:13px;margin:3px 0}.score1 b{font-size:17px;letter-spacing:-.02em}td.res{font-size:12.5px;min-width:170px}.ratio{margin-top:5px;font-size:12.5px;min-width:150px}
table.list th{position:sticky;top:0;z-index:1;background:#f7f9fc;border-bottom:1px solid var(--line);padding:11px 12px;text-align:left;font-size:12.5px;font-weight:600;color:var(--sub);white-space:nowrap}
table.list td{border-bottom:1px solid #eff2f6;padding:12px;vertical-align:top}table.list td:first-child{white-space:nowrap}
table.list td:nth-child(2){min-width:170px}table.list td.src{white-space:normal;min-width:120px}
table.list td:first-child b{font-size:14.5px;letter-spacing:-.02em}
table.list tbody tr:not(.grp):hover td{background:#fafbfe}table.list tbody tr:last-child td{border-bottom:0}
tr.grp td{background:var(--gbg,#f1f4f9);color:var(--g,#3b4554);font-weight:700;font-size:13px;padding:9px 12px;box-shadow:inset 4px 0 0 var(--g,#3b4554)}
.g0{--g:var(--g0);--gbg:var(--g0bg)}.g1{--g:var(--g1);--gbg:var(--g1bg)}.g2{--g:var(--g2);--gbg:var(--g2bg)}.g3{--g:var(--g3);--gbg:var(--g3bg)}
td.num{text-align:right;white-space:nowrap;font-weight:700;font-size:15px}td.src{font-size:12px;color:var(--sub);white-space:nowrap}
.tag{display:inline-block;border-radius:999px;padding:2px 10px;font-size:12px;font-weight:700;white-space:nowrap}
.tag.ok{background:var(--okbg);color:var(--ok)}.tag.ref{background:var(--refbg);color:var(--ref)}.tag.none{background:var(--nonebg);color:var(--none)}
.tag.adv{background:#eceef2;color:#4a5261}
.plan{border:1px solid var(--line,#e3e6ec);border-radius:14px;padding:14px 18px;margin:12px 0}.plan h3{margin:0 0 8px;font-size:16px}
.plan ul{list-style:none;margin:0;padding:0}.plan li{padding:10px 0;border-top:1px solid var(--line,#e3e6ec);line-height:1.55}.plan li:first-child{border-top:0}
.plan .when{font-size:12px;color:#4a5261;border:1px solid #cfd4dc;border-radius:999px;padding:1px 8px;white-space:nowrap}
.plan .now,.plan .src{font-size:13px;color:#5b6472;margin-top:3px}
.tag.bad,.tag.warn{background:var(--badbg);color:var(--bad)}.tag.t{background:var(--gbg,#eef1f5);color:var(--g,#3b4554)}
.bar{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:14px}
.bar input{flex:1;min-width:220px;max-width:440px;border:1px solid transparent;background:var(--bg);border-radius:12px;padding:10px 14px;font:inherit}
.bar input:focus{outline:0;border-color:var(--brand);background:#fff;box-shadow:0 0 0 4px var(--brandbg)}
.bar button{border:0;background:var(--brand);color:#fff;font-weight:700;border-radius:12px;padding:10px 16px;font:inherit;font-weight:700;cursor:pointer}
.bar button:hover{filter:brightness(.94)}.bar button:focus-visible{outline:3px solid var(--brandbg);outline-offset:2px}
.warnbox{background:var(--badbg);color:var(--bad);border-radius:12px;padding:10px 14px;margin-bottom:12px;font-weight:700}
.legend{display:flex;gap:10px 20px;flex-wrap:wrap;font-size:13px;color:var(--sub);margin-bottom:6px}.legend span{display:inline-flex;gap:8px;align-items:center}
.memo{margin-top:6px;font-size:12.5px;color:var(--ref);background:var(--refbg);border-radius:8px;padding:4px 8px;display:inline-block}
details{font-size:12.5px;color:var(--sub)}summary{cursor:pointer}
.fine{font-size:12.5px;color:var(--sub);line-height:1.8;margin-bottom:0}
@media(max-width:720px){.wrap{padding:18px 12px 32px}h1{font-size:21px}section{padding:16px 14px;border-radius:16px}}
@media print{body{background:#fff;font-size:10.5pt}.bar,.noprint{display:none}.wrap{padding:0}section{box-shadow:none;border-radius:0;padding:0;break-inside:auto}.tablewrap{border:0;overflow:visible}table.list{min-width:0}table.list th{position:static}tr{break-inside:avoid}*{-webkit-print-color-adjust:exact;print-color-adjust:exact}@page{size:A4 landscape;margin:12mm}}
"""

JS = """
var q=document.getElementById('q'),rows=[].slice.call(document.querySelectorAll('#list tbody tr:not(.grp)')),c=document.getElementById('cnt');
function f(){var t=q.value.trim().split(/\\s+/).filter(Boolean),n=0;rows.forEach(function(r){var s=r.textContent,ok=t.every(function(x){return s.indexOf(x)>=0});r.style.display=ok?'':'none';if(ok)n++});c.textContent=n}
q.addEventListener('input',f);
var od=[];window.addEventListener('beforeprint',function(){od=[].slice.call(document.querySelectorAll('details:not([open])'));od.forEach(function(d){d.open=true})});
window.addEventListener('afterprint',function(){od.forEach(function(d){d.open=false})});
"""


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--student", help="학생 입력 파일(students/*.json)")
    p.add_argument("--list", dest="list_", help="골라 둔 목록 파일(JSON)")
    p.add_argument("--plan", help="학생부 보완 추천 파일(JSON). 형식은 scripts/bowan.py, 예시는 examples/예시보완.json")
    p.add_argument("--title", default="")
    p.add_argument("--out", default=str(ROOT / "output" / "상담결과.html"))
    for name in ("univ", "unit", "adm", "period", "region"):
        p.add_argument("--" + name, nargs="*", default=[])
    p.add_argument("--type", dest="type_", nargs="*", default=[])
    p.add_argument("--quota", default="정원내", choices=["정원내", "정원외", "전체"])
    a = p.parse_args(argv)

    student = json.load(open(a.student, encoding="utf-8")) if a.student else None
    plan = json.load(open(a.plan, encoding="utf-8")) if a.plan else None
    if plan:
        bad = bowan.check_plan(plan)
        if bad:
            print("학생부 보완 추천 파일에 문제가 있어 중단합니다:\n  - " + "\n  - ".join(bad))
            return 1
    db = query.load()
    picks, title, missing = None, a.title, []
    if a.list_:
        spec = json.load(open(a.list_, encoding="utf-8"))
        title = title or spec.get("제목", "")
        index = {(r["대학명"], r["캠퍼스"], r["모집시기"], r["정원구분"], norm(r["전형명"]), norm(r["모집단위"])): r for r in db}
        rows, picks = [], []
        for it in spec["항목"]:
            r = index.get((it["대학명"], it.get("캠퍼스", "본교"), it["모집시기"], it.get("정원구분", "정원내"), norm(it["전형명"]), norm(it["모집단위"])))
            if r is None:
                missing.append(it)
            else:
                rows.append(r)
                picks.append(it)
    else:
        rows = query.search(db, a.univ, a.unit, a.adm, a.period, a.type_, a.region, a.quota, False)
    if missing:
        print("모집인원 자료(4-1)에서 찾지 못한 항목이 있어 중단합니다. 대학명·전형명·모집단위 표기를 query.py 결과와 똑같이 적어야 합니다:")
        for it in missing:
            print("  -", json.dumps(it, ensure_ascii=False))
        return 1
    # 모집시기(수시 → 가 → 나 → 다) 순으로 묶는다. 같은 시기 안에서는 받은 순서를 지킨다.
    order = {"수시": 0, "정시(가)": 1, "정시(나)": 2, "정시(다)": 3}
    idx = sorted(range(len(rows)), key=lambda i: (order.get(rows[i]["모집시기"], 9), i))
    rows = [rows[i] for i in idx]
    if picks:
        picks = [picks[i] for i in idx]
    total = len(rows)
    cut = total > MAX_ROWS
    rows = rows[:MAX_ROWS]
    if picks:
        picks = picks[:MAX_ROWS]

    warn = ""
    if a.list_:
        c = Counter(r["모집시기"] for r in rows)
        msgs = []
        if c["수시"] > 6:
            msgs.append(f"수시 {c['수시']}건 — 수시모집 지원은 최대 6회입니다.")
        msgs += [f"{g} {c[g]}건 — 정시모집은 군별 1회만 지원할 수 있습니다." for g in ("정시(가)", "정시(나)", "정시(다)") if c[g] > 1]
        summary = f"수시 {c['수시']}/6 · 가군 {c['정시(가)']}/1 · 나군 {c['정시(나)']}/1 · 다군 {c['정시(다)']}/1"
        warn = f'<p class="line">{e(summary)}</p>' + "".join(f'<div class="warnbox">{e(m)}</div>' for m in msgs)

    hs, bad_links = Hwansan(student), []
    for r, p_ in zip(rows, picks or []):
        if not p_.get("환산식"):
            continue
        if not r["모집시기"].startswith("정시"):
            bad_links.append(f"{r['대학명']} {r['모집단위']}: 수시 항목에는 \"환산식\"을 적지 않음")
            continue
        try:
            for x in hs.links(r["대학명"], p_["환산식"]):
                w = scope_warning(r, x)
                if w:
                    print(f"확인 [{r['대학명']} {r['전형명']} {r['모집단위']}] {w}\n     적용범위: {x['적용범위(원문)']}")
        except ValueError as err:
            bad_links.append(str(err))
    if bad_links:
        print("환산식 연결에 문제가 있어 중단합니다:\n  - " + "\n  - ".join(bad_links))
        return 1

    me = None
    if student and student.get("확인완료") is True:
        me = pyeonggyun.student_avg(student.get("수능", {}))[0]
    plan_html = plan_legend = plan_fine = ""
    if plan:
        plan_html = f'<section><h2><span class="n">3</span>학생부 보완 추천 — 목표 대학에 맞춰 앞으로 할 일</h2>{plan_block(plan)}</section>\n'
        plan_legend = f"<span>{tag('adv', '일반 조언')} 근거 자료가 없는 일반적인 조언</span>"
        plan_fine = ("· 학생부 보완 추천의 '확정'은 공식 자료의 요건을 학생 자료로 직접 따진 것, '참고'는 대학·교육청 배포 자료나 학생부 글(세특·창체·행특)을 읽고 해석한 것, "
                     "'일반 조언'은 근거 자료가 없는 조언입니다. 권장과목은 필수 이수 기준이 아니며, 추천을 따른다고 합격이 보장되지 않습니다. 과목 개설·수강 가능 여부는 학교에 확인해야 합니다.<br>\n")
    body = build_rows(rows, picks, load_side("수능최저.csv"), load_side("수능반영.csv"), load_results() + (me,), load_side("전형요소.csv"), hs)
    today = date.today()
    doc = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>2028 대입 상담 결과</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<style>{CSS}</style></head><body><div class="wrap">
<h1>2028학년도 대입 상담 결과{(' — ' + e(title)) if title else ''}</h1>
<div class="sub">작성일 {today.year}. {today.month}. {today.day}. · 자료: 대교협 「2028학년도 대학입학전형시행계획 주요사항」 4-1·4-2·4-4 (자료 기준일 2026. 10. 20.), 환산점수는 대학별 전형시행계획</div>
<section><h2><span class="n">1</span>입력 — 학생 성적</h2>{student_block(student)}</section>
<section><h2><span class="n">2</span>결과 — 대학·전형</h2>
{warn}
<div class="bar"><input id="q" type="search" placeholder="표 안에서 찾기 (예: 경영 서울)" aria-label="표 안에서 찾기">
<span class="muted"><b id="cnt">{len(rows)}</b>건 표시{f' (전체 {total:,}건 중 앞 {MAX_ROWS}건 — 조건을 좁히세요)' if cut else ''}</span>
<button type="button" onclick="window.print()">인쇄 / PDF 저장</button></div>
<div class="tablewrap"><table class="list" id="list"><thead><tr><th>대학</th><th>모집단위</th><th>시기</th><th>전형 · 전형요소(%)</th><th>모집인원</th><th>수능 최저학력기준</th><th>최저 충족</th><th>정시 수능 반영</th><th>환산점수(수능)</th><th>전년도 입결(참고)</th><th>근거(인쇄 쪽)</th></tr></thead>
<tbody>
{body}
</tbody></table></div></section>
{plan_html}<section><h2><span class="n">{4 if plan else 3}</span>표시 기준과 유의 사항</h2>
<div class="legend"><span>{tag('ok', '확정')} 공식 자료의 값으로 계산·확인</span><span>{tag('ref', '참고')} 전년도 입결 등에 기반한 추정</span><span>{tag('none', '자료집 표에 없음')} 추정하지 않음 — 모집요강 확인</span>{plan_legend}</div>
<p class="fine">· 모집인원·수능 최저학력기준·수능 반영방법은 자료집 원문에서 옮긴 값입니다. 세부내용의 띄어쓰기는 원문과 다를 수 있습니다.<br>
· 전형요소(%)는 자료집 4-2의 값입니다. '1단계(300%)'는 모집인원의 3배수를 1단계에서 선발한다는 뜻이고, '서류'는 학교생활기록부·실기/실적 증명서 등, '기타'는 체력검정·인적성검사 등입니다(원문 일러두기).<br>
· 정시 수능 반영의 괄호 비율은 '선택 반영', 괄호 없는 비율은 '필수 반영'입니다(원문 일러두기). 이 화면은 합격 가능성을 계산하지 않습니다.<br>
· 환산점수(수능)는 대학별 2028학년도 전형시행계획의 식으로 계산한 값이며 모집요강이 나오면 다시 확인해야 합니다. '시행계획 기준'은 원문 식을 그대로 쓴 것, '참고 — 풀이 포함'은 원문에 직접 적히지 않은 부분을 풀이한 것입니다(풀이 내용은 '유의 사항·근거'에 있음). 수능 부분의 점수일 뿐이며 실기·면접·학생부 점수, 학교폭력 조치사항 감점, 직업탐구는 넣지 않았습니다. '따로'로 적은 한국사 점수는 합산하지 않은 값입니다. 대학마다 만점이 달라 대학끼리 비교할 수 없고, 2026학년도 환산점수 입결과도 견줄 수 없습니다. '계산하지 않음'과 '아직 옮기지 않음'은 식이 없다는 뜻이 아닙니다.<br>
· '자료집 표에 없음'은 최저학력기준이 없다는 뜻이 아닙니다. 해당 대학 모집요강으로 확인해야 합니다.<br>
· 전년도 입결(참고)은 대입정보포털 어디가(www.adiga.kr)에 실린 2026학년도 입시 결과입니다. 2026학년도는 내신 9등급제·선택형 수능이어서 2028학년도(내신 5등급제·통합형 수능) 성적과 그대로 비교할 수 없습니다.<br>
· 학생 평균백분위는 (국어 + 수학 + (통합사회 + 통합과학) ÷ 2) ÷ 3 이며, 학생 입력이 확인 완료일 때만 2026학년도 평균백분위와의 차이(학생 값 − 2026 값)를 보여 줍니다. 어디가 평균백분위가 국어·수학·탐구 평균과 같은 행에서만 차이를 냅니다. 차이는 합격 가능성을 뜻하지 않습니다.<br>
· 입결은 대학·캠퍼스·모집시기·전형명·모집단위 이름이 2028학년도와 모두 같은 행만 붙였습니다. 이름이 바뀐 곳은 상담에서 정한 2026학년도 이름으로 잇고 그 이름을 칸에 적었습니다. 이름이 같아도 선발 방법·모집인원이 달라졌을 수 있고, '이름이 같은 행 없음'은 입결이 없다는 뜻이 아닙니다. 입결의 환산점수도 대학마다 만점·환산식이 달라 대학끼리 비교할 수 없습니다.<br>
{plan_fine}· 지원 횟수: 수시 최대 6회, 정시 군별 1회(2028학년도 대학입학전형기본사항). 산업대학·전문대학·특별법에 의해 설치된 대학 등은 적용이 다릅니다.<br>
· 대학의 학과 개편·정원 조정 등으로 내용이 바뀔 수 있으므로 원서접수 전 반드시 해당 대학의 모집요강을 확인해야 합니다.</p></section>
</div><script>{JS}</script></body></html>"""
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding="utf-8")
    print(f"HTML 저장: {out}  ({len(rows)}행{', 일부만 표시' if cut else ''})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
