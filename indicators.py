"""받아올 원자료 정의. 지표를 추가·삭제하려면 RAW 목록을 고치면 된다.

ECOS 코드는 ECOS API(StatisticTableList / StatisticItemList)로 2026-11~12 조회해 확인함.
"""
from datetime import date

# 통화량(M1·M2)을 뺀 나머지 지표는 이 날짜부터 받는다.
START = date(2020, 1, 1)
# 통화량은 받을 수 있는 전체 기간(2003.10~)을 받는다 (장기 평균 계산용).
FULL_START = date(1960, 1, 1)
# 환율·외환보유액 장기 차트는 이 날짜부터.
FX_LONG_START = date(1986, 1, 1)
# 주담대 금리·가산금리는 이 날짜부터 (ECOS 주담대 금리는 실제로 2001.09부터 있음).
MORTGAGE_START = date(2001, 1, 1)
# 경제성장률·기준금리·물가 장기 차트는 이 날짜부터.
GROWTH_START = date(2000, 1, 1)

# source: "ecos" | "fred" | "yahoo"
# freq: D(일) / M(월) / Q(분기)
# full: True면 전체 기간, start가 있으면 그 날짜부터, 둘 다 없으면 START부터
# factor: 단위 환산 배수


def ecos(stat, freq, item, **kw):
    return {"source": "ecos", "stat": stat, "freq": freq, "item": item, **kw}


def fred(series_id, freq, **kw):
    return {"source": "fred", "series_id": series_id, "freq": freq, **kw}


def yahoo(symbol, **kw):
    return {"source": "yahoo", "symbol": symbol, "freq": "M", **kw}


RAW = {
    # ── 한국 주요 지표
    "kr_base_rate": ecos("722Y001", "D", "0101000", name="한국은행 기준금리", unit="%"),
    "kr_usdkrw": ecos("731Y001", "D", "0000001", name="원/달러 환율", unit="원"),
    "kr_ktb10": ecos("817Y002", "D", "010210000", name="국고채 10년", unit="%"),
    # 부동산 멀티차트 '장기채금리': 국고채 10년 월평균 (2000.10~)
    "kr_ktb10_m": ecos("721Y001", "M", "5050000", full=True, name="국고채 10년 (월평균)", unit="%"),
    "kr_fx_reserves": ecos("732Y001", "M", "99", name="외환보유액", unit="억달러",
                           factor=1 / 100_000),  # 천달러 → 억달러

    "kr_mortgage": ecos("121Y006", "M", "BECBLA0302", start=MORTGAGE_START,
                        name="주택담보대출 금리(신규)", unit="%"),
    # 고정형 주담대 금리(예금은행 신규취급액, 2013.01~): 은행채 5년과 주담대 차트
    "kr_mortgage_fixed": ecos("121Y006", "M", "BECBLA030201", start=date(2013, 1, 1),
                              name="주담대 금리(고정형, 신규)", unit="%"),
    # 전세자금대출 금리(예금은행 신규취급액, 2015.01~): 부동산 탭 전월세전환율 차트
    "kr_jeonse_loan": ecos("121Y006", "M", "BECBLA03041", start=date(2015, 1, 1),
                           name="전세자금대출 금리(신규)", unit="%"),
    # 가산금리·성장률 차트용 기준금리(일별, 2000~). 화면의 기준금리 카드·차트는 위 kr_base_rate(2020~)를 쓴다.
    "kr_base_rate_long": ecos("722Y001", "D", "0101000", start=GROWTH_START,
                              name="한국은행 기준금리", unit="%"),

    # ── 경제성장률·물가 (2000~): 실질 GDP 성장률(원계열, 전년동기비, 분기), 소비자물가지수(전년동월비 계산용으로 1999부터)
    "kr_gdp_yoy": ecos("200Y102", "Q", "10211", start=GROWTH_START, name="실질 GDP 성장률(전년동기비)", unit="%"),
    "kr_cpi": ecos("901Y009", "M", "0", start=date(1999, 1, 1), name="소비자물가지수", unit="지수"),
    # ── 내수경기: GDP 지출항목별 실질 증가율 (원계열, 전년동기비, 분기, 2000~). 같은 표(200Y102)에 '내수(재고제외)'도 그대로 있음
    "kr_dd_consume": ecos("200Y102", "Q", "10222", start=GROWTH_START, name="민간소비 증가율(전년동기비)", unit="%"),
    "kr_dd_construct": ecos("200Y102", "Q", "10224", start=GROWTH_START, name="건설투자 증가율(전년동기비)", unit="%"),
    "kr_dd_equip": ecos("200Y102", "Q", "10223", start=GROWTH_START, name="설비투자 증가율(전년동기비)", unit="%"),
    "kr_dd_domestic": ecos("200Y102", "Q", "10227", start=GROWTH_START, name="내수(재고제외) 증가율(전년동기비)", unit="%"),

    # ── 통화량 (평잔, 단위 십억원, 2003.10~)
    # 2026.1 개편: 신 M2는 수익증권 제외. 구 M2(수익증권 포함)는 같은 표의 [참고] 항목으로 병행 공표.
    # M1은 개편 대상이 아니라 하나뿐.
    "m1_nsa": ecos("161Y002", "M", "BBLA00", full=True, name="M1 원계열", unit="십억원"),
    "m1_sa": ecos("161Y001", "M", "BBLS00", full=True, name="M1 계절조정", unit="십억원"),
    "m2_nsa_new": ecos("161Y006", "M", "BBHA00", full=True, name="신 M2 원계열", unit="십억원"),
    "m2_sa_new": ecos("161Y005", "M", "BBHS00", full=True, name="신 M2 계절조정", unit="십억원"),
    "m2_nsa_old": ecos("161Y006", "M", "BBHA16", full=True, name="구 M2 원계열", unit="십억원"),
    "m2_sa_old": ecos("161Y005", "M", "BBHS11", full=True, name="구 M2 계절조정", unit="십억원"),
    # 과거 통계(구지표, ~2004.09, 평잔 원계열). 장기 M1/M2 비율의 1986.01~2004.09 구간에 사용.
    # 과거 M1은 현재 M1과 정의가 달라(약 15% 큼) 2004.10에 수준이 끊긴다 (보정하지 않음).
    "m1_nsa_hist": ecos("101Y019", "M", "BBLA00", full=True, name="M1 원계열(과거 통계)", unit="십억원"),
    "m2_nsa_hist": ecos("101Y004", "M", "BBHA00", full=True, name="M2 원계열(과거 통계)", unit="십억원"),

    # ── 환율·외환보유액 장기 (월별). 위 kr_usdkrw/kr_fx_reserves(2020~)는 카드용.
    # 환율: 원/달러 종가(15:30)의 월말 값 (종가 통계는 1990.03부터)
    "kr_usdkrw_m_long": ecos("731Y006", "M", "0000003/0000200", start=FX_LONG_START,
                             name="원/달러 환율(종가, 월말)", unit="원"),
    # 외환보유액 중 '외환'(유가증권·예치금) 항목만. 금·SDR·IMF포지션 제외 (합계는 위 kr_fx_reserves)
    "kr_fx_reserves_long": ecos("732Y001", "M", "04", start=FX_LONG_START, name="외환보유액 중 외환",
                                unit="억달러", factor=1 / 100_000),

    # ── 집값: KB 주택매매가격지수 서울 아파트 (1986.01~, 2026.01=100)
    "kr_house_seoul_apt": ecos("901Y062", "M", "P63ACA", full=True, name="KB 서울 아파트 매매가격지수",
                               unit="지수"),

    # ── 미국
    # 미국 기준금리 = 연방기금금리 목표범위(일별). FEDFUNDS(월평균 실효금리)는 다음 달 초에야 나와서 대신 사용.
    "us_fed_upper": fred("DFEDTARU", "D", name="미국 기준금리(상단)", unit="%"),
    "us_fed_lower": fred("DFEDTARL", "D", name="미국 기준금리(하단)", unit="%"),
    "us_ust10": fred("DGS10", "D", name="미국채 10년", unit="%"),
    # 성장률·금리·물가 장기 차트용 미국 기준금리: 2008.12.15까지는 단일 목표치(DFEDTAR), 그 뒤는 목표범위 상단
    "us_fed_target_old": fred("DFEDTAR", "D", start=GROWTH_START, name="미국 기준금리(2008년까지 목표치)", unit="%"),
    "us_fed_upper_long": fred("DFEDTARU", "D", start=date(2008, 12, 1), name="미국 기준금리(상단, 2008.12~)", unit="%"),
    # ── 미국 통화량 (FRED, 십억 달러, 1959~). 한국과 같은 기준: YoY는 원계열(NS), MoM은 계절조정(SL)
    "us_m1_nsa": fred("M1NS", "M", full=True, name="미국 M1 원계열", unit="십억달러"),
    "us_m1_sa": fred("M1SL", "M", full=True, name="미국 M1 계절조정", unit="십억달러"),
    "us_m2_nsa": fred("M2NS", "M", full=True, name="미국 M2 원계열", unit="십억달러"),
    "us_m2_sa": fred("M2SL", "M", full=True, name="미국 M2 계절조정", unit="십억달러"),
    # ── 미국 물가 (FRED, 지수). YoY는 계절조정계열로 계산 (사용자가 참고하는 사이트와 같은 기준)
    "us_cpi_sa": fred("CPIAUCSL", "M", full=True, name="미국 CPI 계절조정", unit="지수"),
    "us_core_cpi_sa": fred("CPILFESL", "M", full=True, name="미국 근원CPI 계절조정", unit="지수"),
    # PCE 물가지수 (미국 경제분석국, 계절조정만 있음)
    "us_pce": fred("PCEPI", "M", full=True, name="미국 PCE 물가지수", unit="지수"),
    "us_core_pce": fred("PCEPILFE", "M", full=True, name="미국 근원PCE 물가지수", unit="지수"),
    # ── 미국 고용 (FRED, 계절조정): 실업률(월, 1948~), 신규 실업수당청구(주간, 토요일로 끝나는 주, 1967~)
    "us_unrate": fred("UNRATE", "M", full=True, name="미국 실업률", unit="%"),
    "us_icsa": fred("ICSA", "W", full=True, name="미국 신규 실업수당청구", unit="건"),
    # ── 국제유가 (야후 파이낸스, 최근월 선물 일별 종가의 월평균, 달러/배럴). WTI 2000.08~, 브렌트 2007.07~
    "oil_wti": yahoo("CL=F", start=date(2000, 1, 1), name="WTI", unit="달러"),
    "oil_brent": yahoo("BZ=F", start=date(2000, 1, 1), name="브렌트유", unit="달러"),
    # ── 금속·미국 경기선행지수·실질금리 (사용자 참고 사진과 같은 자료, 2026-12-22 확인)
    #   구리: IMF 월평균(런던 시세, 달러/톤), 선행지수: OECD CLI(진폭조정), 실질금리: 미국 물가연동국채(TIPS) 10년 월평균
    "gold": yahoo("GC=F", start=date(2000, 1, 1), name="금", unit="달러"),
    "silver": yahoo("SI=F", start=date(2000, 1, 1), name="은", unit="달러"),
    "copper": fred("PCOPPUSDM", "M", full=True, name="구리", unit="달러"),
    "us_cli": fred("USALOLITOAASTSAM", "M", full=True, name="미국 경기선행지수(OECD)", unit=""),
    "us_real10": fred("FII10", "M", full=True, name="미국 실질금리(TIPS 10년)", unit="%"),
}

# ── 미분양주택 (국토교통부 집계, ECOS 901Y074, 월별, 2007.01~, 단위: 호)
#   KB 부동산 탭의 지역 키에 맞춘다. 광주·전남은 2026.6까지, 이후는 '전남광주'(통합) 하나로 나온다.
UNSOLD_START = date(2007, 1, 1)
UNSOLD_REGIONS = {
    "I410A": "전국", "I410R": "수도권", "I410B": "서울특별시", "I410C": "부산광역시", "I410D": "대구광역시",
    "I410E": "인천광역시", "I410F": "광주광역시", "I410G": "대전광역시", "I410H": "울산광역시", "I410L": "세종특별자치시",
    "I410I": "경기도", "I410J": "강원특별자치도", "I410K": "충청북도", "I410S": "충청남도", "I410M": "전북특별자치도",
    "I410N": "전라남도", "I410O": "경상북도", "I410P": "경상남도", "I410Q": "제주특별자치도",
    "I410T": "전남광주",  # 2026.07~ (광주+전남). 광주광역시 뒤에 이어 붙인다
}
for _code in UNSOLD_REGIONS:
    RAW[f"unsold_{_code}"] = ecos("901Y074", "M", _code, start=UNSOLD_START,
                                  name=f"미분양({UNSOLD_REGIONS[_code]})", unit="호")

# ── 대출행태서베이 (국내은행, 분기). 신용위험은 가계가 일반/주택 구분 없이 '가계' 하나.
SURVEY_GROUPS = {
    "total": ("종합", "AA", "BB", "CC"),
    "large": ("대기업", "AA01", "BB01", "CC01"),
    "sme": ("중소기업", "AA02", "BB02", "CC02"),
    "hh_housing": ("가계주택", "AA04", "BB03", "CC04"),
    "hh_general": ("가계일반", "AA03", "BB03", "CC03"),
}
for _g, (_label, _att, _risk, _dem) in SURVEY_GROUPS.items():
    RAW[f"svy_attitude_{_g}"] = ecos("514Y001", "Q", _att, name=f"대출태도({_label})", unit="지수")
    RAW[f"svy_risk_{_g}"] = ecos("514Y002", "Q", _risk, name=f"신용위험({_label})", unit="지수")
    RAW[f"svy_demand_{_g}"] = ecos("514Y003", "Q", _dem, name=f"대출수요({_label})", unit="지수")
