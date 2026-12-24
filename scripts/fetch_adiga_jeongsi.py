"""대입정보포털 어디가(www.adiga.kr)의 대학별 '평가기준 및 입시결과 > Ⅳ. 수능위주전형 > 2026학년도 전형 결과' 표를 모아 CSV로 만든다.

  python3 scripts/fetch_adiga_jeongsi.py --cache <임시폴더>           # 수집(이어받기 가능) 후 CSV 생성
  python3 scripts/fetch_adiga_jeongsi.py --cache <임시폴더> --build   # 받은 것만으로 CSV 생성

대학 목록은 fetch_adiga.py 가 같은 폴더에 받아 둔 groups.html 을 쓴다(없으면 새로 받는다).
한 행 = 대학·전형·모집단위. 표의 31개 칸(모집인원 최초·이월·최종, 경쟁률, 충원인원, 환산점수 50%·70%,
백분위 50%·70% 각 11칸)을 그대로 옮긴다. 화면은 점수 칸의 0(또는 0.0)을 '미입력'으로 보아 '-'로 보여 주므로
여기서도 빈칸으로 둔다(화면의 표시 규칙 fnApplyDataFormatting 과 같음). 값을 계산하거나 채우지 않는다.

결과: data/입결/어디가_2026학년도_정시결과.csv, data/입결/어디가_2026학년도_정시결과_검증.json
"""
import argparse
import csv
import html
import json
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_adiga as base  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "입결"
PAGE = base.HOST + "/ucp/uvt/uni/univDetailSelection.do?menuId=PCUVTINF2000"
API = base.HOST + "/uct/acd/ade/criteriaAndResultItemNewAjax.do"
MARK = '<ul class="popupCmpList">'

BLOCK = ["국어", "수학", "탐구1_사탐", "탐구1_과탐", "탐구1_직탐", "탐구2_사탐", "탐구2_과탐", "탐구2_직탐", "평균백분위", "한국사등급", "영어등급"]
HEAD = (["구분", "모집단위", "모집인원_최초", "모집인원_이월", "모집인원_최종", "경쟁률", "충원인원", "환산점수_50%", "환산점수_70%"]
        + ["백분위50%_" + b for b in BLOCK] + ["백분위70%_" + b for b in BLOCK])
# 표 머리행에 실제로 적힌 글자(순서대로). 대학마다 표가 같은 틀인지 이것으로 확인한다.
HEAD_TEXT = ["구분", "모집단위", "모집인원", "경쟁률", "충원인원", "환산점수", "백분위 50%", "백분위 70%", "최초 (A)", "이월 (B)", "최종(A)+(B)", "50%", "70%"] \
    + ["국어", "수학", "탐구1", "탐구2", "평균백분위", "한국사(등급)", "영어등급"] * 2 + ["사탐", "과탐", "직탐"] * 4


def fetch(code, tries=14):
    for i in range(tries):
        r = subprocess.run(["curl", "-sS", "-m", "90", "-A", base.UA, "-e", PAGE, "-H", "X-Requested-With: XMLHttpRequest",
                            "--data", f"searchSyr=2027&unvCd={code}&tsrdCmphSlcnArtclUpCd=40&compUnvCd=", "-w", "\n%{http_code}", API], capture_output=True)
        text, _, status = r.stdout.decode("utf-8", "replace").rpartition("\n")
        if status == "200" and MARK in text:
            return text
        time.sleep(1.5 + i)
    raise RuntimeError(f"요청 실패: {code}")


class Tables(HTMLParser):
    """h5(전형명)와 그 뒤 표의 칸을 순서대로 모은다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items, self.buf, self.mode, self.cell = [], None, None, None
        self.title, self.row, self.section = "", None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "h5":
            self.mode, self.buf = "h5", []
        elif tag == "table":
            self.items.append({"전형명": self.title, "head": [], "rows": []})
        elif tag in ("thead", "tbody"):
            self.section = tag
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.mode, self.buf = "cell", []
            self.cell = {"colspan": int(a.get("colspan", 1)), "fmt": "js-format-data" in (a.get("class") or "")}

    def handle_data(self, data):
        if self.buf is not None:
            self.buf.append(data)

    def handle_endtag(self, tag):
        if tag == "h5" and self.mode == "h5":
            self.title = re.sub(r"\s+", " ", "".join(self.buf)).strip()
            self.mode, self.buf = None, None
        elif tag in ("td", "th") and self.mode == "cell":
            self.cell["text"] = re.sub(r"\s+", " ", "".join(self.buf)).strip()
            self.row.append(self.cell)
            self.mode, self.buf = None, None
        elif tag == "tr" and self.row is not None and self.items:
            self.items[-1]["head" if self.section == "thead" else "rows"].append(self.row)
            self.row = None


def shown(c):
    """화면 표시 규칙: 점수 칸의 0은 미입력(빈칸), N.0은 N."""
    t = c["text"]
    if t in ("", "-"):
        return ""
    if c["fmt"]:
        try:
            n = float(t)
        except ValueError:
            return t
        if n == 0:
            return ""
        if "." in t and n == int(n):
            return str(int(n))
    return t


COLS = ["대학명", "캠퍼스", "모집시기", "전형명", "모집단위"] + HEAD[2:] + ["미제출사유", "대학코드", "출처", "수집일"]


def build(cache):
    groups = base.parse_groups((cache / "groups.html").read_text(encoding="utf-8"))
    out, issues, empty, cells = [], [], [], 0
    today = date.today().isoformat()
    for code, gname, _ in groups:
        f = cache / f"j_{code}.html"
        if not f.exists():
            issues.append(f"{gname}: 받지 못함")
            continue
        s = f.read_text(encoding="utf-8")
        p = Tables()
        p.feed(s)
        if len(p.items) != s.count("<table"):
            issues.append(f"{gname}: 표 개수 불일치")
        if not p.items:
            empty.append(gname)
        m = re.match(r"(.*)\[(.*)\]$", gname)
        univ, campus = (m.group(1), m.group(2)) if m else (gname, "")
        for t in p.items:
            if [c["text"].replace(" ", "") for r in t["head"] for c in r] != [x.replace(" ", "") for x in HEAD_TEXT]:
                issues.append(f"{gname} {t['전형명']}: 표 머리행이 기준 틀과 다름")
                continue
            if not t["전형명"]:
                issues.append(f"{gname}: 전형명 없는 표")
            for r in t["rows"]:
                cells += len(r)
                if len(r) == 31 and all(c["colspan"] == 1 for c in r):
                    vals, why = [shown(c) for c in r], ""
                elif len(r) == 10 and r[9]["colspan"] == 22:
                    vals, why = [shown(c) for c in r[:9]] + [""] * 22, re.sub(r"^미제출 사유\s*:\s*", "", r[9]["text"])
                else:
                    issues.append(f"{gname} {t['전형명']}: 칸 수가 다른 행({len(r)}칸) {r[1]['text'] if len(r) > 1 else ''}")
                    continue
                row = dict(zip(HEAD, vals))
                row.update({"대학명": univ, "캠퍼스": campus, "모집시기": row.pop("구분"), "전형명": t["전형명"], "미제출사유": why,
                            "대학코드": code, "출처": "대입정보포털 어디가 대학정보 > 평가기준 및 입시결과 > Ⅳ. 수능위주전형 > 2026학년도 전형 결과", "수집일": today})
                out.append(row)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "어디가_2026학년도_정시결과.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(out)
    has = lambda r: bool(r["환산점수_70%"] or r["백분위70%_평균백분위"] or r["환산점수_50%"] or r["백분위50%_평균백분위"])
    rep = {
        "자료": "대입정보포털 어디가 > 대학정보 > 평가기준 및 입시결과 > Ⅳ. 수능위주전형 > '2026학년도 전형 결과' (2027학년도 화면)",
        "주소": PAGE, "수집일": today,
        "대학(캠퍼스) 수": len(groups), "표가 있는 대학": len(groups) - len(empty) - sum(1 for i in issues if i.endswith("받지 못함")),
        "표가 없는 대학": empty, "행 수": len(out), "읽은 칸 수": cells,
        "환산점수 또는 평균백분위가 있는 행": sum(1 for r in out if has(r)),
        "미제출 사유가 적힌 행": sum(1 for r in out if r["미제출사유"]),
        "값도 사유도 없는 행": sum(1 for r in out if not has(r) and not r["미제출사유"]),
        "모집시기별 행": dict(Counter(r["모집시기"] for r in out)),
        "미제출 사유 상위": dict(Counter(r["미제출사유"] for r in out if r["미제출사유"]).most_common(8)),
        "문제 수": len(issues), "문제목록": issues[:300],
    }
    (OUT / "어디가_2026학년도_정시결과_검증.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in rep.items() if k != "문제목록"}, ensure_ascii=False, indent=1))
    for i in issues[:15]:
        print("  !", i)
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cache", required=True)
    p.add_argument("--build", action="store_true")
    a = p.parse_args()
    cache = Path(a.cache)
    cache.mkdir(parents=True, exist_ok=True)
    if not a.build:
        g = base.cached(cache, "groups.html", "/ucp/prc/uni/admssUnivGroupAjax.do", "pagination.currentPage=1&unvCd=&comScsbjtCd=", 'id="groupResult"')
        groups = base.parse_groups(g)
        for i, (code, name, _) in enumerate(groups, 1):
            f = cache / f"j_{code}.html"
            if not (f.exists() and f.stat().st_size > 0):
                f.write_text(fetch(code), encoding="utf-8")
                time.sleep(0.5)
            if i % 20 == 0:
                print(f"[{i}/{len(groups)}] {name}", flush=True)
    return build(cache)


if __name__ == "__main__":
    sys.exit(main())
