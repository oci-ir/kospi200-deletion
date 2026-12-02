# 이 폴더의 역할

KOSPI200 정기변경 **편출 종목 수급 추적만** 하는 프로젝트다. 다른 작업(OCI 일일 수급 리포트, DART 공시 알림 등)은
`../Auto_거래량`(저장소 oci-ir/oci-ir.github.io)에서 하므로 여기서 건드리지 않는다.

- GitHub 저장소: oci-ir/kospi200-deletion (공개, Pages: https://oci-ir.github.io/kospi200-deletion/)
- 수집·페이지: `src/track.py`, 설정: `src/config.py` (이벤트 날짜, 편출 종목명, 집중 종목)
- KRX 계정은 저장소 시크릿(KRX_ID, KRX_PW)에만 있다. 화면·로그·커밋에 계정 정보를 남기지 않는다.
- 카톡 발송은 이 저장소에 없다. oci-ir.github.io 저장소의 `deletion-notify.yml`이 `docs/summary.json`의
  `kakao_text`를 그대로 보낸다. 요약 문구를 바꾸려면 이 폴더의 `summarize()`를 고친다.
- 사용자는 화면 기준 단계별 안내를 선호하고, 나머지는 직접 처리해 주길 원한다.
