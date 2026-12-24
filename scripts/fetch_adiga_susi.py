"""대입정보포털 어디가(www.adiga.kr)의 대학별 '평가기준 및 입시결과 > Ⅱ. 학생부종합전형 / Ⅲ. 학생부교과전형 > 2026학년도 전형 결과' 표를 모아 CSV로 만든다.

  python3 scripts/fetch_adiga_susi.py --cache <임시폴더>           # 수집(이어받기 가능) 후 CSV 생성
  python3 scripts/fetch_adiga_susi.py --cache <임시폴더> --build   # 받은 것만으로 CSV 생성

대학 목록은 fetch_adiga.py 가 같은 폴더에 받아 둔 groups.html 을 쓴다(없으면 새로 받는다).
한 행 = 대학·전형·모집단위. 표의 12개 칸(구분, 모집단위, 모집인원 최초·이월·최종, 경쟁률, 충원인원,
학생부 환산점수 50%·70%, 학생부 환산등급 50%·70%, 학생부 총점)을 그대로 옮긴다.
화면은 js-format-data 칸(충원인원·점수·등급)의 0을 '-'로 보여 주므로 여기서도 빈칸으로 둔다(정시 결과와 같은 규칙).
값을 계산하거나 채우지 않는다. 어디가에는 논술·실기 전형의 결과 표가 없다.

결과: data/입결/어디가_2026학년도_수시결과.csv, data/입결/어디가_2026학년도_수시결과_검증.json
"""
import argparse
import csv
import json
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_adiga as base  # noqa: E402
from fetch_adiga_jeongsi import API, MARK, PAGE, Tables, shown  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "입결"
KINDS = {"20": "학생부종합", "30": "학생부교과"}
HEAD = ["구분", "모집단위", "모집인원_최초", "모집인원_이월", "모집인원_최종", "경쟁률", "충원인원",
        "학생부환산점수_50%", "학생부환산점수_70%", "학생부환산등급_50%", "학생부환산등급_70%", "학생부총점"]
# 표 머리행에 실제로 적힌 글자(순서대로). 대학마다 표가 같은 틀인지 이것으로 확인한다.
HEAD_TEXT = ["구분", "모집단위", "모집인원", "경쟁률", "충원인원", "학생부", "최초(A)", "이월(B)", "최종(A)+(B)", "환산점수", "환산등급", "총점(학생부)", "50%", "70%", "50%", "70%"]
COLS = ["대학명", "캠퍼스", "전형유형", "모집시기", "전형명", "모집단위"] + HEAD[2:] + ["미제출사유", "대학코드", "출처", "수집일"]


def fetch(code, kind, tries=14):
    for i in range(tries):
        r = subprocess.run(["curl", "-sS", "-m", "90", "-A", base.UA, "-e", PAGE, "-H", "X-Requested-With: XMLHttpRequest",
                            "--data", f"searchSyr=2027&unvCd={code}&tsrdCmphSlcnArtclUpCd={kind}&compUnvCd=", "-w", "\n%{http_code}", API], capture_output=True)
        text, _, status = r.stdout.decode("utf-8", "replace").rpartition("\n")
        if status == "200" and MARK in text:
            return text
        time.sleep(1.5 + i)
    raise RuntimeError(f"요청 실패: {code} {kind}")


def build(cache):
    groups = base.parse_groups((cache / "groups.html").read_text(encoding="utf-8"))
    out, issues, cells = [], [], 0
    empty = {k: [] for k in KINDS.values()}
    today = date.today().isoformat()
    for code, gname, _ in groups:
        m = re.match(r"(.*)\[(.*)\]$", gname)
        univ, campus = (m.group(1), m.group(2)) if m else (gname, "")
        for kind, kname in KINDS.items():
            f = cache / f"s{kind}_{code}.html"
            if not f.exists():
                issues.append(f"{gname} {kname}: 받지 못함")
                continue
            s = f.read_text(encoding="utf-8")
            p = Tables()
            p.feed(s)
            if len(p.items) != s.count("<table"):
                issues.append(f"{gname} {kname}: 표 개수 불일치")
            if not p.items:
                empty[kname].append(gname)
            for t in p.items:
                if [c["text"].replace(" ", "") for r in t["head"] for c in r] != HEAD_TEXT:
                    issues.append(f"{gname} {kname} {t['전형명']}: 표 머리행이 기준 틀과 다름")
                    continue
                if not t["전형명"]:
                    issues.append(f"{gname} {kname}: 전형명 없는 표")
                for r in t["rows"]:
                    cells += len(r)
                    if len(r) == 12 and all(c["colspan"] == 1 for c in r):
                        vals, why = [shown(c) for c in r], ""
                    elif len(r) == 8 and r[7]["colspan"] == 5:
                        vals, why = [shown(c) for c in r[:7]] + [""] * 5, re.sub(r"^미제출 사유\s*:\s*", "", r[7]["text"])
                    else:
                        issues.append(f"{gname} {kname} {t['전형명']}: 칸 수가 다른 행({len(r)}칸) {r[1]['text'] if len(r) > 1 else ''}")
                        continue
                    row = dict(zip(HEAD, vals))
                    row.update({"대학명": univ, "캠퍼스": campus, "전형유형": kname, "모집시기": row.pop("구분"), "전형명": t["전형명"], "미제출사유": why, "대학코드": code,
                                "출처": f"대입정보포털 어디가 대학정보 > 평가기준 및 입시결과 > {'Ⅱ' if kind == '20' else 'Ⅲ'}. {kname}전형 > 2026학년도 전형 결과", "수집일": today})
                    out.append(row)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "어디가_2026학년도_수시결과.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(out)
    has = lambda r: any(r[k] for k in HEAD[7:11])
    rep = {
        "자료": "대입정보포털 어디가 > 대학정보 > 평가기준 및 입시결과 > Ⅱ. 학생부종합전형 / Ⅲ. 학생부교과전형 > '2026학년도 전형 결과' (2027학년도 화면)",
        "주소": PAGE, "수집일": today, "대학(캠퍼스) 수": len(groups),
        "표가 없는 대학 수": {k: len(v) for k, v in empty.items()}, "표가 없는 대학": empty,
        "행 수": len(out), "전형유형별 행": dict(Counter(r["전형유형"] for r in out)), "읽은 칸 수": cells,
        "환산점수 또는 환산등급이 있는 행": sum(1 for r in out if has(r)),
        "환산등급이 있는 행": sum(1 for r in out if r["학생부환산등급_50%"] or r["학생부환산등급_70%"]),
        "미제출 사유가 적힌 행": sum(1 for r in out if r["미제출사유"]),
        "값도 사유도 없는 행": sum(1 for r in out if not has(r) and not r["미제출사유"]),
        "모집시기별 행": dict(Counter(r["모집시기"] for r in out)),
        "미제출 사유 상위": dict(Counter(r["미제출사유"] for r in out if r["미제출사유"]).most_common(8)),
        "문제 수": len(issues), "문제목록": issues[:300],
    }
    (OUT / "어디가_2026학년도_수시결과_검증.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in rep.items() if k not in ("문제목록", "표가 없는 대학")}, ensure_ascii=False, indent=1))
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
            for kind in KINDS:
                f = cache / f"s{kind}_{code}.html"
                if not (f.exists() and f.stat().st_size > 0):
                    f.write_text(fetch(code, kind), encoding="utf-8")
                    time.sleep(0.5)
            if i % 20 == 0:
                print(f"[{i}/{len(groups)}] {name}", flush=True)
    return build(cache)


if __name__ == "__main__":
    sys.exit(main())
