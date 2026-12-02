"""KOSPI200 편출 종목 수급 추적.

  python src/track.py            # 기준일~오늘 데이터를 다시 받아 data/daily.csv, docs/ 갱신
  python src/track.py --date YYYYMMDD   # 그 날짜까지로 갱신 (재현용)

환경변수: KRX_ID, KRX_PW
"""
import argparse
import csv
import html
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import DELETED, EVENT, FOCUS, GROUPS, KST, PAGE_URL  # noqa: E402
from krx import KRX, _num  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DOCS = ROOT / "docs"
STOCKS_JSON = DATA / "stocks.json"
DAILY_CSV = DATA / "daily.csv"

FIELDS = (["date", "code", "name", "close", "chg_rt", "volume", "value"]
          + [f"amt_{g}" for g in GROUPS] + [f"qty_{g}" for g in GROUPS]
          + ["forn_qty", "forn_rt", "short_vol", "short_wt"])


def rows(body: dict) -> list:
    return next((v for v in body.values() if isinstance(v, list)), [])


def d8(s: str) -> str:
    return str(s).replace("/", "").replace("-", "")


# ---------------------------------------------------------------- 수집
def resolve(k: KRX) -> list[dict]:
    """종목명 → 코드/ISIN. 한 번 찾으면 data/stocks.json에 저장해 둔다."""
    cached = json.loads(STOCKS_JSON.read_text(encoding="utf-8")) if STOCKS_JSON.exists() else []
    if [s["name"] for s in cached] == DELETED:
        return cached
    fin = rows(k._post({"bld": "dbms/comm/finder/finder_stkisu", "mktsel": "ALL", "typeNo": "0", "searchText": ""}))
    by_name = {r["codeName"]: r for r in fin}
    out = []
    for n in DELETED:
        r = by_name.get(n)
        if not r:
            raise RuntimeError(f"KRX에서 종목을 찾지 못함: {n}")
        out.append({"name": n, "code": r["short_code"], "isin": r["full_code"]})
    STOCKS_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def fetch_stock(k: KRX, s: dict, start: str, end: str) -> dict[str, dict]:
    isin = s["isin"]
    out: dict[str, dict] = {}

    def row(d):
        return out.setdefault(d, {"date": d, "code": s["code"], "name": s["name"]})

    for r in rows(k._post({"bld": "dbms/MDC/STAT/standard/MDCSTAT01701", "isuCd": isin, "strtDd": start,
                           "endDd": end, "adjStkPrc_check": "", "adjStkPrc": "1", "share": "1", "money": "1"})):
        sign = -1 if str(r.get("FLUC_TP_CD")) in ("2", "5") else 1
        x = row(d8(r["TRD_DD"]))
        x.update(close=_num(r.get("TDD_CLSPRC")), chg_rt=sign * abs(_num(r.get("FLUC_RT"))),
                 volume=_num(r.get("ACC_TRDVOL")), value=round(_num(r.get("ACC_TRDVAL")) / 1e8, 2))
    for key, val in (("qty", "1"), ("amt", "2")):
        for r in rows(k._post({"bld": "dbms/MDC/STAT/standard/MDCSTAT02303", "isuCd": isin, "strtDd": start,
                               "endDd": end, "inqTpCd": "2", "trdVolVal": val, "askBid": "3", "detailView": "1"})):
            d = d8(r["TRD_DD"])
            if d not in out:
                continue
            for g, cols in GROUPS.items():
                v = sum(_num(r.get(c)) for c in cols)
                out[d][f"{key}_{g}"] = round(v / 1e8, 2) if key == "amt" else v
    for r in rows(k._post({"bld": "dbms/MDC/STAT/standard/MDCSTAT03702", "searchType": "2", "mktId": "ALL",
                           "trdDd": end, "isuCd": isin, "strtDd": start, "endDd": end, "share": "1"})):
        d = d8(r["TRD_DD"])
        if d in out:
            out[d].update(forn_qty=_num(r.get("FORN_HD_QTY")), forn_rt=_num(r.get("FORN_SHR_RT")))
    for r in rows(k._post({"bld": "dbms/MDC/STAT/srt/MDCSTAT30102", "isuCd": isin, "strtDd": start, "endDd": end})):
        d = d8(r["TRD_DD"])
        if d in out:
            out[d].update(short_vol=_num(r.get("CVSRTSELL_TRDVOL")), short_wt=_num(r.get("TRDVOL_WT")))
    return out


def has_flow(r: dict) -> bool:
    return any(r.get(f"qty_{g}") for g in ("외국인", "개인", "기관계"))


# ---------------------------------------------------------------- 요약
def weekdays_between(a: str, b: str) -> int:
    """a 다음날부터 b까지의 평일 수 (공휴일은 무시)."""
    da, db = datetime.strptime(a, "%Y%m%d"), datetime.strptime(b, "%Y%m%d")
    n, d = 0, da
    while d < db:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n


def summarize(stocks: list[dict], data: dict[str, dict[str, dict]]) -> dict:
    dates = sorted({d for s in stocks for d, r in data[s["code"]].items() if has_flow(r)})
    D = max(d for d in dates if all(has_flow(data[s["code"]].get(d, {})) for s in stocks))
    post = [d for d in dates if EVENT["announce"] <= d <= D]
    pre = [d for d in dates if d < EVENT["announce"]]
    per = []
    for s in stocks:
        rs = data[s["code"]]
        t = rs[D]
        cum = {g: round(sum(rs.get(d, {}).get(f"amt_{g}", 0) or 0 for d in post), 1) for g in GROUPS}
        h0 = rs.get(pre[-1], {}) if pre else {}
        hl = next((rs[d] for d in sorted(rs, reverse=True) if d <= D and rs[d].get("forn_qty")), {})
        per.append({
            "name": s["name"], "code": s["code"], "close": t.get("close"), "chg_rt": t.get("chg_rt"),
            "today": {g: t.get(f"amt_{g}", 0) for g in GROUPS},
            "today_qty": {g: t.get(f"qty_{g}", 0) for g in GROUPS},
            "cum": cum,
            "hold0": h0.get("forn_qty"), "rt0": h0.get("forn_rt"),
            "hold": hl.get("forn_qty"), "rt": hl.get("forn_rt"),
            "short_wt": t.get("short_wt"), "value": t.get("value"),
        })
    tot_f = round(sum(p["today"]["외국인"] for p in per), 1)
    n_sell = sum(1 for p in per if p["today"]["외국인"] < 0)
    dom = round(sum(p["today"]["금융투자"] + p["today"]["투신"] for p in per), 1)
    cum_f = round(sum(p["cum"]["외국인"] for p in per), 1)
    left = weekdays_between(D, EVENT["rebalance"]) if D < EVENT["rebalance"] else 0
    if D < EVENT["rebalance"]:
        when = f"리밸런싱({md(EVENT['rebalance'])} 종가)까지 {left}거래일"
    elif D == EVENT["rebalance"]:
        when = "오늘 리밸런싱일(종가)"
    else:
        when = f"편출 반영({md(EVENT['effective'])}) 후"
    focus = next(p for p in per if p["name"] == FOCUS)
    text = (f"[KOSPI200 편출 {len(per)}종목 · {md(D)}]\n"
            f"외국인 {fmt(tot_f)}억 ({n_sell}종목 순매도)\n"
            f"금투+투신 {fmt(dom)}억 · 발표후 외국인 누적 {fmt(cum_f)}억\n"
            f"{FOCUS} 외국인 {fmt(focus['today']['외국인'])}억 (누적 {fmt(focus['cum']['외국인'])}억)\n"
            f"{when}")
    return {"date": D, "dates": dates, "post": post, "per": per, "tot_foreign": tot_f, "n_sell": n_sell,
            "domestic": dom, "cum_foreign": cum_f, "when": when, "kakao_text": text, "url": PAGE_URL}


def md(d: str) -> str:
    return f"{int(d[4:6])}/{int(d[6:])}"


def fmt(v, digits=1) -> str:
    if v is None:
        return "–"
    s = f"{v:+,.{digits}f}"
    return s.replace("-", "−")


# ---------------------------------------------------------------- 페이지
def cell(v, scale=None, digits=1):
    if v is None:
        return "<td class='n'>–</td>"
    cls = "neg" if v < 0 else ("pos" if v > 0 else "")
    style = ""
    if scale:
        a = min(1.0, abs(v) / scale) * 0.55 + (0.06 if v else 0)
        rgb = "224,104,43" if v < 0 else "47,109,181"
        style = f" style='background:rgba({rgb},{a:.2f})'"
    return f"<td class='n {cls}'{style}>{fmt(v, digits)}</td>"


def build_page(S: dict, data: dict[str, dict[str, dict]], stocks: list[dict]):
    e = html.escape
    per = S["per"]
    D = S["date"]
    now = datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    b = []
    b.append(f"<h1>{e(EVENT['name'])} · 편출 종목 수급</h1>")
    b.append(f"<p class='sub'>{md(D)} 장 마감 기준 · {e(S['when'])} · 발표 {md(EVENT['announce'])}, "
             f"반영 {md(EVENT['effective'])} · 업데이트 {now}</p>")
    b.append("<div class='cards'>"
             f"<div class='card'><p class='k'>편출 {len(per)}종목 외국인</p><p class='v {'neg' if S['tot_foreign'] < 0 else 'pos'}'>{fmt(S['tot_foreign'])}억</p><p class='s'>{S['n_sell']}종목 순매도</p></div>"
             f"<div class='card'><p class='k'>금투+투신 (국내 패시브 창구)</p><p class='v {'neg' if S['domestic'] < 0 else 'pos'}'>{fmt(S['domestic'])}억</p><p class='s'>12/10 종가에 커질 차례</p></div>"
             f"<div class='card'><p class='k'>발표 후 외국인 누적</p><p class='v {'neg' if S['cum_foreign'] < 0 else 'pos'}'>{fmt(S['cum_foreign'])}억</p><p class='s'>{md(EVENT['announce'])}~{md(D)}</p></div>"
             "</div>")

    # 오늘
    b.append(f"<h2>{md(D)} 투자자별 순매수 (억 원)</h2><div class='scroll'><table><tr><th>종목</th><th>등락</th>"
             "<th>외국인</th><th>기관계</th><th>금투+투신</th><th>연기금</th><th>개인</th><th>공매도 비중</th><th>거래대금</th></tr>")
    sc = max(1.0, max(abs(p["today"]["외국인"]) for p in per))
    for p in sorted(per, key=lambda p: p["today"]["외국인"]):
        t = p["today"]
        b.append(f"<tr class='{'focus' if p['name'] == FOCUS else ''}'><td>{e(p['name'])}</td>{cell(p['chg_rt'], digits=2).replace('</td>', '%</td>')}"
                 f"{cell(t['외국인'], sc)}{cell(t['기관계'])}{cell(round(t['금융투자'] + t['투신'], 2))}{cell(t['연기금'])}{cell(t['개인'])}"
                 f"<td class='n'>{p['short_wt'] or 0:.1f}%</td><td class='n'>{p['value'] or 0:,.0f}억</td></tr>")
    b.append("</table></div>")

    # 발표 후 누적
    b.append(f"<h2>발표 후 누적 ({md(EVENT['announce'])}~{md(D)}, 억 원)</h2><div class='scroll'><table><tr><th>종목</th>"
             "<th>외국인</th><th>기관계</th><th>금투+투신</th><th>연기금</th><th>개인</th><th>외국인 지분율</th><th>외국인 보유 변화</th></tr>")
    sc = max(1.0, max(abs(p["cum"]["외국인"]) for p in per))
    for p in sorted(per, key=lambda p: p["cum"]["외국인"]):
        c = p["cum"]
        dh = (p["hold"] - p["hold0"]) if p["hold"] is not None and p["hold0"] is not None else None
        rt = f"{p['rt0']:.2f}% → {p['rt']:.2f}%" if p["rt0"] is not None and p["rt"] is not None else "–"
        b.append(f"<tr class='{'focus' if p['name'] == FOCUS else ''}'><td>{e(p['name'])}</td>{cell(c['외국인'], sc)}{cell(c['기관계'])}"
                 f"{cell(round(c['금융투자'] + c['투신'], 1))}{cell(c['연기금'])}{cell(c['개인'])}<td class='n'>{rt}</td>"
                 f"{cell(dh, digits=0).replace('</td>', '주</td>') if dh is not None else '<td>–</td>'}</tr>")
    b.append("</table></div><p class='note'>외국인 보유량은 결제 기준으로 1~2거래일 늦게 반영되는 것으로 보입니다.</p>")

    # 히트맵
    days = S["post"]
    b.append("<h2>일별 외국인 순매수 (억 원)</h2><div class='scroll'><table class='heat'><tr><th>종목</th>"
             + "".join(f"<th>{md(d)}</th>" for d in days) + "</tr>")
    sc = max(1.0, max(abs(data[s['code']].get(d, {}).get("amt_외국인", 0) or 0) for s in stocks for d in days))
    for s in stocks:
        rs = data[s["code"]]
        b.append(f"<tr class='{'focus' if s['name'] == FOCUS else ''}'><td>{e(s['name'])}</td>"
                 + "".join(cell(rs.get(d, {}).get("amt_외국인"), sc) for d in days) + "</tr>")
    b.append("</table></div>")

    # 집중 종목
    fs = next(s for s in stocks if s["name"] == FOCUS)
    rs = data[fs["code"]]
    b.append(f"<h2>{e(FOCUS)} 일별 상세 (수량: 주)</h2><div class='scroll'><table><tr><th>일자</th><th>종가</th><th>등락</th>"
             "<th>거래량</th><th>외국인</th><th>개인</th><th>기관계</th><th>금융투자</th><th>투신</th><th>연기금</th>"
             "<th>외국인 보유</th><th>공매도</th></tr>")
    for d in sorted((d for d in rs if has_flow(rs[d]) and d <= D), reverse=True):
        r = rs[d]
        mark = " class='mark'" if d == EVENT["announce"] else ""
        b.append(f"<tr{mark}><td>{md(d)}</td><td class='n'>{r.get('close', 0):,.0f}</td>{cell(r.get('chg_rt'), digits=2)}"
                 f"<td class='n'>{r.get('volume', 0):,.0f}</td>"
                 + "".join(cell(r.get(f"qty_{g}"), digits=0) for g in ("외국인", "개인", "기관계", "금융투자", "투신", "연기금"))
                 + f"<td class='n'>{r.get('forn_qty') or 0:,.0f}</td><td class='n'>{r.get('short_vol') or 0:,.0f}</td></tr>")
    b.append("</table></div>")
    b.append(f"<p class='note'>자료: KRX 정보데이터시스템(투자자별 거래실적, 외국인보유량, 공매도 거래). "
             f"외국인 = 외국인(기타외국인 제외). 금투+투신은 국내 ETF·인덱스펀드 매매가 주로 잡히는 창구라 국내 패시브 참고치로 봅니다. "
             f"{md(EVENT['announce'])} 줄은 발표일.</p>")

    css = """
:root{--ink:#14213D;--bg:#F6F5F1;--card:#fff;--body:#4A5568;--muted:#6B7480;--neg:#B4501C;--pos:#2F6DB5;--line:#E2E0DA}
@media (prefers-color-scheme:dark){:root{--ink:#EDEDED;--bg:#141414;--card:#1F1F1F;--body:#BDBDBD;--muted:#9A9A9A;--neg:#F08A4B;--pos:#7FB2F0;--line:#2E2E2E}}
body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,"Apple SD Gothic Neo","Malgun Gothic",sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 14px 48px}
h1{font-size:22px;margin:0 0 6px}h2{font-size:17px;margin:28px 0 10px}
.sub,.note{color:var(--muted);font-size:13px;line-height:1.6}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin-top:16px}
.card{background:var(--card);border-radius:12px;padding:14px 16px}
.card p{margin:0}.card .k{font-size:13px;color:var(--muted)}.card .v{font-size:26px;font-weight:700;margin:4px 0}.card .s{font-size:12px;color:var(--muted)}
.scroll{overflow-x:auto;background:var(--card);border-radius:12px}
table{border-collapse:collapse;font-size:13px;white-space:nowrap;width:100%}
th,td{padding:7px 9px;border-bottom:1px solid var(--line);text-align:left}
th{color:var(--muted);font-weight:600;position:sticky;top:0;background:var(--card)}
td:first-child,th:first-child{position:sticky;left:0;background:var(--card)}
.n{text-align:right;font-variant-numeric:tabular-nums}
.neg{color:var(--neg)}.pos{color:var(--pos)}
.heat td.n{color:var(--ink)}
tr.focus td{font-weight:700}tr.mark td{border-top:2px solid var(--neg)}
"""
    page = ("<!doctype html><html lang='ko'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex'>"
            f"<title>KOSPI200 편출 종목 수급</title><style>{css}</style></head><body><main>"
            + "".join(b) + "</main></body></html>")
    DOCS.mkdir(exist_ok=True)
    (DOCS / "index.html").write_text(page, encoding="utf-8")
    summ = {k: S[k] for k in ("date", "tot_foreign", "n_sell", "domestic", "cum_foreign", "when", "kakao_text", "url")}
    (DOCS / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- 실행
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="")
    args = ap.parse_args()
    now = datetime.now(KST)
    end = args.date or now.strftime("%Y%m%d")
    if not args.date and end > EVENT["until"]:
        print(f"추적 기간({EVENT['until']}) 종료 → 건너뜀")
        return
    if not args.date and now.weekday() >= 5:
        print("주말이라 건너뜀")
        return

    k = KRX(os.environ["KRX_ID"], os.environ["KRX_PW"])
    stocks = resolve(k)
    data = {s["code"]: fetch_stock(k, s, EVENT["base"], end) for s in stocks}

    DATA.mkdir(exist_ok=True)
    with DAILY_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for s in stocks:
            for d in sorted(data[s["code"]]):
                if has_flow(data[s["code"]][d]):
                    w.writerow(data[s["code"]][d])

    S = summarize(stocks, data)
    build_page(S, data, stocks)
    print(S["kakao_text"])


if __name__ == "__main__":
    main()
