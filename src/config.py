"""추적할 지수 변경 이벤트와 종목. 새 정기변경을 추적하려면 EVENT와 DELETED를 바꾼다."""
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

EVENT = {
    "name": "KOSPI200 2026년 12월 정기변경",
    "base": "20261104",       # 비교 기준 시작일 (발표 10거래일 전부터 수집)
    "announce": "20261118",   # 한국거래소 발표일 (이날부터 '발표 후 누적')
    "rebalance": "20261210",  # 패시브 리밸런싱일 (반영 전 마지막 거래일 종가)
    "effective": "20261211",  # 지수 반영일
    "until": "20261231",      # 이 날짜까지 매일 추적, 이후 자동 중지
}

# 편출 종목 (한국거래소 발표 기준). 이름은 KRX 종목명.
DELETED = ["지역난방공사", "OCI", "대한유화", "TKG휴켐스", "코스모화학", "아세아", "율촌화학",
           "SK아이이테크놀로지", "한화머시너리앤서비스홀딩스", "영풍", "한샘", "대상"]
FOCUS = "OCI"  # 페이지에서 따로 자세히 보여줄 종목

# KRX [12009] 투자자별 거래실적 상세 컬럼
#  TRDVAL1 금융투자, 2 보험, 3 투자신탁, 4 사모펀드, 5 은행, 6 기타금융, 7 연기금등,
#  8 기타법인, 9 개인, 10 외국인, 11 기타외국인(제외)
GROUPS = {
    "외국인": ["TRDVAL10"],
    "개인": ["TRDVAL9"],
    "기관계": ["TRDVAL1", "TRDVAL2", "TRDVAL3", "TRDVAL4", "TRDVAL5", "TRDVAL6", "TRDVAL7"],
    "금융투자": ["TRDVAL1"],
    "투신": ["TRDVAL3"],
    "연기금": ["TRDVAL7"],
    "사모": ["TRDVAL4"],
}

PAGE_URL = "https://oci-ir.github.io/kospi200-deletion/"
