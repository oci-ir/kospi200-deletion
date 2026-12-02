"""KRX 정보데이터시스템(data.krx.co.kr) 조회 — 로그인 세션 필요.

- [12009] 투자자별 거래실적(개별종목) 일별추이 상세: dbms/MDC/STAT/standard/MDCSTAT02303
- [12003] 개별종목 시세 추이: dbms/MDC/STAT/standard/MDCSTAT01701
"""
import time

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
LOGIN_JSP = "https://data.krx.co.kr/contents/MDC/COMS/client/view/login.jsp?site=mdc"
LOGIN_URL = "https://data.krx.co.kr/contents/MDC/COMS/client/MDCCOMS001D1.cmd"
DATA_URL = "https://data.krx.co.kr/comm/bldAttendant/getJsonData.cmd"


def _num(v) -> float:
    s = str(v or "").replace(",", "").strip()
    try:
        return float(s) if s not in ("", "-") else 0.0
    except ValueError:
        return 0.0


try:  # 회사망 SSL 검사 대응 (로컬 PC에서만 의미 있음, 없으면 무시)
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass


class KRX:
    def __init__(self, login_id: str, login_pw: str):
        self.id, self.pw = login_id, login_pw
        self.s = None

    def login(self):
        s = requests.Session()
        s.headers.update({"User-Agent": UA,
                          "Referer": "https://data.krx.co.kr/contents/MDC/MDI/mdiLoader/index.cmd"})
        s.get(LOGIN_JSP, timeout=20)
        body = s.post(LOGIN_URL, data={"mbrId": self.id, "pw": self.pw, "skipDup": "Y"},
                      headers={"Referer": LOGIN_JSP, "X-Requested-With": "XMLHttpRequest"},
                      timeout=20).json()
        if body.get("_error_code") != "CD001":
            raise RuntimeError(f"KRX 로그인 실패: {body.get('_error_code')} {body.get('_error_message')}")
        self.s = s

    def _post(self, data: dict) -> dict:
        if self.s is None:
            self.login()
        data = {"locale": "ko_KR", **data}
        for attempt in range(3):
            r = self.s.post(DATA_URL, data=data, timeout=30)
            if r.status_code == 200 and r.text.strip().startswith("{"):
                return r.json()
            if "LOGOUT" in r.text:  # 세션 만료 → 재로그인
                self.login()
            time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"KRX 조회 실패 {data.get('bld')}: HTTP {r.status_code} {r.text[:200]}")

    def investor(self, isin: str, start: str, end: str, value: bool) -> list[dict]:
        """value=False: 순매수 거래량(주), True: 순매수 거래대금(원)."""
        return self._post({
            "bld": "dbms/MDC/STAT/standard/MDCSTAT02303",
            "isuCd": isin, "strtDd": start, "endDd": end,
            "inqTpCd": "2", "trdVolVal": "2" if value else "1",
            "askBid": "3", "detailView": "1",
        }).get("output", [])

    def price(self, isin: str, start: str, end: str) -> list[dict]:
        return self._post({
            "bld": "dbms/MDC/STAT/standard/MDCSTAT01701",
            "isuCd": isin, "strtDd": start, "endDd": end,
            "adjStkPrc_check": "", "adjStkPrc": "1", "share": "1", "money": "1",
        }).get("output", [])

    def daily(self, isin: str, start: str, end: str) -> dict[str, dict]:
        """{YYYYMMDD: {close, chg, chg_rate, volume, qty:{TRDVALn:..}, amt:{TRDVALn:..}}}"""
        out: dict[str, dict] = {}
        for row in self.price(isin, start, end):
            d = row["TRD_DD"].replace("/", "")
            sign = -1 if str(row.get("FLUC_TP_CD")) in ("2", "5") else 1  # 2·5 = 하락
            out[d] = {"close": _num(row.get("TDD_CLSPRC")),
                      "chg": sign * abs(_num(row.get("CMPPREVDD_PRC"))),
                      "chg_rate": sign * abs(_num(row.get("FLUC_RT"))),
                      "volume": _num(row.get("REGULSS_TRDVOL") or row.get("ACC_TRDVOL")),  # 정규장 거래량
                      "qty": {}, "amt": {}}
        for key, value in (("qty", False), ("amt", True)):
            for row in self.investor(isin, start, end, value):
                d = row["TRD_DD"].replace("/", "")
                if d in out:
                    out[d][key] = {k: _num(v) for k, v in row.items() if k.startswith("TRDVAL")}
        return out
