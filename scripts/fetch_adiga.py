"""대입정보포털 어디가(www.adiga.kr) '전형정보' 화면의 전년도 입시결과를 모아 CSV로 만든다.

  python3 scripts/fetch_adiga.py --cache <임시폴더>            # 수집(이어받기 가능) 후 CSV 생성
  python3 scripts/fetch_adiga.py --cache <임시폴더> --build    # 받은 것만으로 CSV 생성

화면: 대학·학과·전형 > 전형정보 (menuId=PCPRCINF2000), 2027학년도 선택.
이 화면의 '전년도 입시결과'는 2026학년도 입시 결과다(화면의 searchSyr=2027, cnrtYear=2026).
한 행 = 대학·학과·전형. 화면에 보이는 값(경쟁률, 모집인원, 50%·70% 등급)과 행에 딸린 원자료를 그대로 옮긴다.
화면에 없는 값은 만들지 않는다.

결과: data/입결/어디가_2026학년도_입시결과.csv, data/입결/어디가_2026학년도_검증.json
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
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "입결"
HOST = "https://www.adiga.kr"
VIEW = HOST + "/ucp/prc/uni/admssUnivView.do?menuId=PCPRCINF2000"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
BASE = ("searchSyr=2027&searchUnvCodeAllYn=&user=&cnrtYear=2026&slcnGroupCd=&rcmtMmntCd=&ruCd=&ruSn=&lclsfAftCd=&slcnTypeCd=&slcnCd="
        "&searchAdmissionFavorite=N&unvSeCd=10&menuId=PCPRCINF2000&srchCndGroupSn=&sortNm=&sortOrder=true&searchTitle=&maxPrtlBbsSeDtlCd=2027"
        "&admssLink=option1&searchKorean=&searchMath=&searchScience=&inputLeft=1&inputRight=90&leftLevelText=1&rightLevelText=9&searchPryrEtenRsltGrdCn=")


def post(path, data, marker, tries=14):
    """요청을 보내고 본문을 돌려준다. 이 사이트는 가끔 404를 주므로 기대한 표식(marker)이 있을 때까지 다시 시도한다."""
    for i in range(tries):
        r = subprocess.run(["curl", "-sS", "-m", "60", "-A", UA, "-e", VIEW, "-H", "X-Requested-With: XMLHttpRequest",
                            "--data", BASE + "&" + data, "-w", "\n%{http_code}", HOST + path], capture_output=True)
        body = r.stdout.decode("utf-8", "replace")
        text, _, code = body.rpartition("\n")
        if code == "200" and marker in text:
            return text
        time.sleep(1.5 + i)
    raise RuntimeError(f"요청 실패: {path} {data}")


def cached(cache, name, path, data, marker):
    f = cache / name
    if f.exists() and f.stat().st_size > 0:
        return f.read_text(encoding="utf-8")
    text = post(path, data, marker)
    f.write_text(text, encoding="utf-8")
    time.sleep(0.25)
    return text


def txt(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def parse_groups(s):
    """대학(캠퍼스) 목록: [(코드, 이름, 전형 건수)]"""
    out = []
    for code, lab in re.findall(r'name="searchUnvCode" id="UNI_(\d+)"[^>]*>\s*<label[^>]*>(.*?)</label>', s, flags=re.S):
        m = re.match(r"(.*?)\s*<strong>([\d,]+)건</strong>", lab.strip(), flags=re.S)
        out.append((code, txt(m.group(1)), int(m.group(2).replace(",", ""))))
    return out


def parse_list(s):
    """학과 목록 한 쪽: 전형 건수, 마지막 쪽 번호, [(학과코드, 대학표시명, 학과표시명, 지역)]"""
    total = int(re.search(r'id="totalAdmssCnt"\s*value="([\d,]+)"', s).group(1).replace(",", ""))
    pages = [int(x) for x in re.findall(r"fnSearch\((\d+)\)", s)]
    rows = []
    for blk in re.split(r'<div class="norList vw">', s)[1:]:
        code = re.search(r'comScsbjtCd="(\d+)"', blk).group(1)
        univ = txt(re.search(r'<li class="col01.*?</li>', blk, flags=re.S).group(0))
        dept = txt(re.search(r'<li class="col02.*?</li>', blk, flags=re.S).group(0))
        area = txt(re.search(r'<li class="col03.*?</li>', blk, flags=re.S).group(0))
        rows.append((code, univ, dept, area))
    return total, max(pages) if pages else 1, rows


def parse_detail(s):
    """학과 한 곳의 전형 행들."""
    rows = []
    for blk in re.split(r'<div class="fldInner"', s)[1:]:
        m = re.search(r"fnCompareChoose\(this, (\{.*?\})\);\"", blk, flags=re.S)
        o = json.loads(html.unescape(m.group(1))) if m else {}

        def col(c):
            mm = re.search(r'<li class="%s[ "].*?</li>' % c, blk, flags=re.S)
            return txt(mm.group(0)) if mm else ""
        rows.append({"표시_전형": col("fldCol01"), "표시_시기경쟁률": col("fldCol02"), "표시_모집인원": col("fldCol03"),
                     "표시_컷1": col("fldCol04_1"), "표시_컷2": col("fldCol05_1"), "raw": o})
    return rows


def collect(cache, workers):
    cache.mkdir(parents=True, exist_ok=True)
    groups = parse_groups(cached(cache, "groups.html", "/ucp/prc/uni/admssUnivGroupAjax.do", "pagination.currentPage=1&unvCd=&comScsbjtCd=", 'id="groupResult"'))
    print(f"대학(캠퍼스) {len(groups)}곳, 전형 {sum(g[2] for g in groups):,}건", flush=True)

    def one_univ(g):
        code = g[0]
        depts, page, last = [], 1, 1
        while page <= last:
            s = cached(cache, f"l_{code}_{page}.html", "/ucp/prc/uni/admssUnivAjax.do",
                       f"pagination.currentPage={page}&unvCd=&comScsbjtCd=&searchUnvCode={code}", 'id="tbResult"')
            _, lp, rows = parse_list(s)
            last = max(last, lp)
            depts += rows
            page += 1
        for d in dict.fromkeys(x[0] for x in depts):
            d = (d,)
            cached(cache, f"d_{code}_{d[0]}.html", "/ucp/prc/uni/admssUnivDetailLstAjax.do",
                   f"pagination.currentPage=1&unvCd={code}&comScsbjtCd={d[0]}&searchUnvCode={code}", 'id="tbResultSlcn"')
        return g[1], len(depts)

    done = 0
    with ThreadPoolExecutor(workers) as ex:
        for name, n in ex.map(one_univ, groups):
            done += 1
            print(f"[{done}/{len(groups)}] {name} 학과 {n}", flush=True)


COLS = ["대학명", "캠퍼스", "지역", "학과(표시명)", "학과명", "모집시기", "전형유형", "전형명", "전형분류", "정원구분",
        "경쟁률", "모집인원(어디가 표시)", "컷1_기준", "컷1_등급", "컷2_기준", "컷2_등급", "원자료_기준표기", "비고",
        "대학코드", "학과코드", "모집단위코드", "출처", "수집일"]


def build(cache):
    groups = parse_groups((cache / "groups.html").read_text(encoding="utf-8"))
    out, issues, per_univ = [], [], {}
    today = date.today().isoformat()
    for code, gname, gcnt in groups:
        depts, page, last, total = [], 1, 1, None
        while page <= last:
            f = cache / f"l_{code}_{page}.html"
            if not f.exists():
                issues.append(f"{gname}: 목록 {page}쪽 없음")
                break
            total, lp, rows = parse_list(f.read_text(encoding="utf-8"))
            last = max(last, lp)
            depts += rows
            page += 1
        # 주간·야간처럼 학과코드를 함께 쓰는 학과는 목록에 두 번 나오지만 상세는 한 번에 온다. 표시명을 묶어 한 번만 읽는다.
        names = {}
        for dcode, uname, dname, area in depts:
            names.setdefault(dcode, [uname, [], area])[1].append(dname)
        n = 0
        for dcode, (uname, dnames, area) in names.items():
            dname = " / ".join(dict.fromkeys(dnames))
            f = cache / f"d_{code}_{dcode}.html"
            if not f.exists():
                issues.append(f"{gname} {dname}: 상세 없음")
                continue
            for r in parse_detail(f.read_text(encoding="utf-8")):
                o = r["raw"]
                n += 1
                m = re.match(r"(.*)\[(.*)\]$", uname)
                univ, campus = (m.group(1), m.group(2)) if m else (uname, "")
                c1, c2 = r["표시_컷1"].split(), r["표시_컷2"].split()
                note = []
                # 화면에 보이는 값과 행에 딸린 원자료가 같은지 대조한다.
                shown = (r["표시_시기경쟁률"].split() + ["", ""])[:2]
                if o:
                    if shown != [o.get("rcmtMmntNm") or "", str(o.get("cmpetRt") or "")]:
                        issues.append(f"{gname} {dname} {r['표시_전형']}: 시기·경쟁률 표시≠원자료 {shown}")
                    if r["표시_모집인원"] != str(o.get("totalMtcltnFixnCnt") or ""):
                        issues.append(f"{gname} {dname} {r['표시_전형']}: 모집인원 표시≠원자료")
                    for lab, cut, key in (("컷1", c1, "tsrdMednGrd"), ("컷2", c2, "tsrdGrdRt")):
                        v = str(o.get(key) or "")
                        if len(cut) == 2 and cut[1] != v:
                            issues.append(f"{gname} {dname} {r['표시_전형']}: {lab} 표시≠원자료")
                    if (o.get("unvNm") or "") != univ or (o.get("stdClsfComCdNm") or "") != campus:
                        issues.append(f"{gname} {dname}: 대학·캠퍼스 표시≠원자료")
                else:
                    issues.append(f"{gname} {dname} {r['표시_전형']}: 원자료 없음")
                try:
                    if len(c1) == 2 and len(c2) == 2 and float(c2[1]) < float(c1[1]):
                        note.append("컷2 등급이 컷1보다 좋게 표시됨(원자료 그대로)")
                except ValueError:
                    pass
                out.append({
                    "대학명": univ, "캠퍼스": campus, "지역": area, "학과(표시명)": dname, "학과명": o.get("cmmnSubjctNm") or "",
                    "모집시기": shown[0], "전형유형": o.get("slctyCdNm") or "", "전형명": o.get("slcnTypeCn") or "",
                    "전형분류": o.get("topApplyfullNm") or "", "정원구분": {"1": "정원내", "2": "정원외"}.get(str(o.get("fixnIaoSeCd")), str(o.get("fixnIaoSeCd") or "")),
                    "경쟁률": shown[1], "모집인원(어디가 표시)": r["표시_모집인원"],
                    "컷1_기준": c1[0] if len(c1) == 2 else "", "컷1_등급": c1[1] if len(c1) == 2 else "",
                    "컷2_기준": c2[0] if len(c2) == 2 else "", "컷2_등급": c2[1] if len(c2) == 2 else "",
                    "원자료_기준표기": o.get("dtptAvgRtCdNm") or "",
                    "비고": "; ".join(note), "대학코드": code, "학과코드": dcode, "모집단위코드": o.get("ruCd") or "",
                    "출처": "대입정보포털 어디가 전형정보(2027학년도 화면의 전년도 입시결과)", "수집일": today})
        per_univ[gname] = (gcnt, total, n)
        if not (gcnt == total == n):
            issues.append(f"{gname}: 전형 건수 불일치 — 대학목록 {gcnt}, 학과목록 {total}, 받은 행 {n}")
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "어디가_2026학년도_입시결과.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(out)
    rep = {
        "자료": "대입정보포털 어디가 > 대학·학과·전형 > 전형정보 (2027학년도 선택 화면의 '전년도 입시결과' = 2026학년도 입시 결과)",
        "주소": VIEW, "수집일": today,
        "대학(캠퍼스) 수": len(groups), "행 수": len(out),
        "대학목록에 표시된 전형 건수 합": sum(g[2] for g in groups),
        "대학별 건수(대학목록=학과목록=받은 행) 일치": sum(1 for a, b, c in per_univ.values() if a == b == c),
        "컷이 있는 행": sum(1 for r in out if r["컷1_등급"] or r["컷2_등급"]),
        "모집시기별 행": dict(Counter(r["모집시기"] for r in out)),
        "컷1 기준 표기": dict(Counter(r["컷1_기준"] for r in out)), "컷2 기준 표기": dict(Counter(r["컷2_기준"] for r in out)),
        "정원구분": dict(Counter(r["정원구분"] for r in out)),
        "컷2가 컷1보다 좋게 표시된 행": sum(1 for r in out if r["비고"]),
        "문제 수": len(issues), "문제목록": issues[:300],
    }
    (OUT / "어디가_2026학년도_검증.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in rep.items() if k != "문제목록"}, ensure_ascii=False, indent=1))
    for i in issues[:15]:
        print("  !", i)
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cache", required=True, help="받은 화면 조각을 둘 폴더(저장소 밖)")
    p.add_argument("--build", action="store_true", help="새로 받지 않고 CSV만 만든다")
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    cache = Path(a.cache)
    if not a.build:
        collect(cache, a.workers)
    return build(cache)


if __name__ == "__main__":
    sys.exit(main())
