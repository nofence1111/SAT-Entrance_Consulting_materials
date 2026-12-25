"""대학별 권장과목 조회와 학생 이수 과목 대조 (참고).

자료: data/2028/권장과목.csv — 「2028 모집단위별 반영과목 및 대학별 권장과목 자료집」 PART 02를 옮긴 표.
이 자료집은 '필수 이수 기준'이 아니라 참고 자료이고, 대학 발표에 따라 바뀔 수 있다(자료집 머리말·4쪽). 언제나 '참고'로 전한다.

대조는 **과목 이름이 같은지만** 본다.
- 원문 글을 쉼표·'/'·'또는'·줄바꿈(⏎ 표시) 등에서 끊어 항목으로 나누고, 항목 이름이 학생부의 이수 과목 이름과 같으면 '이수', 교과 이름과 같으면 '교과 이름',
  그 밖은 '이수 기록에서 같은 이름을 찾지 못함'으로 둔다(표기가 다르면 못 찾는다. 로마 숫자 Ⅰ·Ⅱ와 1·2, 띄어쓰기 차이만 같게 본다).
- "○과목 이상", "중 택1", "또는" 같은 조건은 풀이하지 않는다. 원문 글을 함께 보여 주니 사람이 읽고 판단한다.
- 학생부에 아직 없는 학기의 과목은 당연히 '찾지 못함'으로 나온다. 미이수가 불이익이라는 뜻이 아니다.

사용법
  python3 scripts/gwonjang.py --univ 고려대학교 --unit 경영                       # 권장과목 원문 행
  python3 scripts/gwonjang.py --univ 경희대학교 --unit 화학공학 --student students/<이름>.json   # 이수 과목 대조까지
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT_COLS = (("핵심과목", "핵심과목(원문)"), ("권장과목", "권장과목(원문)"), ("핵심·권장 구분 없는 글", "핵심·권장 구분 없는 글(원문)"))


def load():
    with open(ROOT / "data/2028/권장과목.csv", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def load_kinds():
    with open(ROOT / "data/2028/권장과목_대학구분.csv", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def squash(s):
    return re.sub(r"\s", "", s or "")


def norm(s):
    """이름 비교용: 띄어쓰기·가운뎃점을 없애고 로마 숫자를 아라비아 숫자로 바꾼다."""
    s = squash(s).replace("·", "").replace("ㆍ", "")
    for a, b in (("Ⅲ", "3"), ("Ⅱ", "2"), ("Ⅰ", "1"), ("III", "3"), ("II", "2"), ("I", "1")):
        s = s.replace(a, b)
    return s


def lookup(rows, univ, unit=None):
    """대학(데이터 대학명 또는 원문 약칭)과 모집단위 글자로 행을 찾는다. 모집단위는 모집단위1·2 어느 칸에든 들어 있으면 된다."""
    u = squash(univ)
    hit = [r for r in rows if u in (squash(r["대학명"]), squash(r["대학명(원문)"])) or squash(r["대학명"]).startswith(u)]
    if unit:
        k = squash(unit)
        hit = [r for r in hit if k in squash(r["모집단위1(원문)"]) or k in squash(r["모집단위2(원문)"])]
    return hit


def status(rows, kinds, univ):
    """표에 행이 없는 대학을 자료집 4쪽 목록에서 찾아 그 사실을 글로 돌려준다."""
    u = squash(univ)
    if lookup(rows, univ):
        return None
    k = [x for x in kinds if squash(x["대학명(원문)"]).split("(")[0] == u]
    if k:
        return "자료집 4쪽 목록: " + ", ".join(sorted({x["구분(원문 목록 제목)"] for x in k})) + " — 대학별 권장과목 표에 행이 없음. 모집요강 확인 필요"
    return "자료집의 대학 목록(PDF 4쪽)과 대학별 권장과목 표에 없는 대학. 모집요강 확인 필요"


def tokens(text):
    """원문 글을 항목으로 나눈다. 괄호 안의 쉼표에서는 끊지 않는다."""
    out, buf, depth = [], "", 0
    for ch in re.sub(r"\s(또는|혹은|및)\s", ",", " " + text + " "):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        if ch == "⏎":          # 원문의 줄바꿈은 괄호 안이어도 항목을 끊는다
            depth = 0
        if depth == 0 and ch in ",/⏎":
            out.append(buf)
            buf = ""
        else:
            buf += ch
    out.append(buf)
    res = []
    for t in out:
        t = re.sub(r"^\s*[-▶*※·]\s*", "", t.strip())
        t = re.sub(r"^[^:：]{1,12}[:：]\s*", "", t)          # '일반 선택:' 같은 머리말
        if re.fullmatch(r"\((.+)\)", t):
            t = t[1:-1].strip()
        if t and t != "-":
            res.append(t)
    return res


def compare(row, student):
    """한 행의 원문 글 항목을 학생 이수 과목 이름과 견준다. 이름이 같은지만 본다."""
    subj = (student.get("학생부") or {}).get("과목별") or []
    taken = {}
    for x in subj:
        if x.get("과목"):
            taken.setdefault(norm(x["과목"]), []).append(x)
    groups = {}
    for x in subj:
        if x.get("교과"):
            groups.setdefault(norm(x["교과"]), []).append(x)
    out = []
    for label, col in TEXT_COLS:
        if not row[col]:
            continue
        items = []
        for t in tokens(row[col]):
            n = norm(t)
            if n in taken:
                x = taken[n][0]
                items.append((t, "이수", f"{x.get('학년')}학년 {x.get('학기')}학기"))
            elif n in groups:
                items.append((t, "교과 이름", f"학생부에 이 교과 과목 {len(groups[n])}개"))
            elif re.search(r"이수|권장|과목|고려하여", t):      # 과목 이름이 아니라 안내 문장의 토막
                items.append((t, "문장", ""))
            else:
                items.append((t, "찾지 못함", ""))
        out.append((label, row[col], items))
    return out


def show_row(r):
    place = r["모집단위1(원문)"] + (" > " + r["모집단위2(원문)"] if r["모집단위2(원문)"] else "")
    campus = f"({r['캠퍼스 표기(원문)']})" if r["캠퍼스 표기(원문)"] else ""
    lines = [f"### {r['대학명']}{campus} · {place} — 자료집 인쇄 {r['인쇄쪽']}쪽(PDF {r['PDF쪽']}쪽)"]
    for label, col in TEXT_COLS:
        if r[col]:
            lines.append(f"- {label}: {r[col]}")
    parts = r["비고(원문)"].split(" ‖ ")
    if any(x and x != "-" for x in parts):
        lines.append(f"- 비고: {r['비고(원문)']}" if len(parts) == 1 else
                     f"- 비고(원문에서 비고 칸만 {len(parts)}줄로 나뉨, ‖ 로 구분. 어느 줄이 어느 학과 것인지는 원문 쪽에서 확인): {r['비고(원문)']}")
    if r["합쳐진 칸"]:
        lines.append(f"- 원문에서 여러 행에 걸쳐 합쳐진 칸: {r['합쳐진 칸']}")
    if r["쪽 넘김 확인"]:
        lines.append(f"- ※ {r['쪽 넘김 확인']}")
    return lines


def show_compare(r, student):
    lines = []
    for label, _, items in compare(r, student):
        done = [f"{t}({w})" for t, k, w in items if k == "이수"]
        grp = [f"{t}({w})" for t, k, w in items if k == "교과 이름"]
        miss = [t for t, k, _ in items if k == "찾지 못함"]
        lines.append(f"- [{label}] 이수 기록에 같은 이름이 있음: {', '.join(done) or '없음'}")
        if grp:
            lines.append(f"- [{label}] 교과 이름으로 적힌 항목: {', '.join(grp)}")
        lines.append(f"- [{label}] 이수 기록에서 같은 이름을 찾지 못함: {', '.join(miss) or '없음'}")
        if any(k == "문장" for _, k, _ in items):
            lines.append(f"- [{label}] 과목 이름이 아닌 안내 문장이 들어 있어 그 부분은 대조하지 않음 — 위 원문 글을 읽고 따질 것")
    return lines


HEAD = ("※ 글 안의 ⏎ 는 원문 칸 안에서 줄이 바뀐 자리, ‖ 는 나뉜 비고 칸의 경계를 나타내는 표시다(원문 글자가 아님).\n"
        "출처: 「2028 모집단위별 반영과목 및 대학별 권장과목 자료집」 PART 02 (2025. 9. 30. 발표 자료 기준) — 참고\n"
        "※ '필수 이수 기준'이 아닌 참고 자료이며 대학 발표에 따라 바뀔 수 있다(자료집 머리말·4쪽). 모집요강 확인 필요.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--univ", required=True)
    ap.add_argument("--unit")
    ap.add_argument("--student")
    a = ap.parse_args()
    rows = load()
    print(HEAD)
    st = status(rows, load_kinds(), a.univ)
    if st:
        print(st)
        return 0
    hit = lookup(rows, a.univ, a.unit)
    if not hit:
        units = sorted({r["모집단위1(원문)"] + (" > " + r["모집단위2(원문)"] if r["모집단위2(원문)"] else "") for r in lookup(rows, a.univ)})
        print(f"'{a.unit}'이(가) 들어간 모집단위 행이 없다. 이름이 다르게 실렸을 수 있으니 아래에서 고른다(없으면 '자료집에 없음, 모집요강 확인 필요').")
        for u in units:
            print("  -", u)
        return 0
    student = json.loads(Path(a.student).read_text(encoding="utf-8")) if a.student else None
    print(f"결과 {len(hit)}행\n")
    if student:
        print("※ 대조는 과목 이름이 같은지만 본다. '○과목 이상'·'또는' 같은 조건은 풀이하지 않았으니 원문 글로 판단한다.\n")
    for r in hit:
        print("\n".join(show_row(r)))
        if student:
            print("\n".join(show_compare(r, student)))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
