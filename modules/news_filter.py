# modules/news_filter.py

import re
from difflib import SequenceMatcher

from modules.news_config import (
    RE_ESTATE_STRONG,
    RE_ESTATE_WEAK,
    RE_ESTATE_CONTEXT,
    RE_EXCLUDE,
    RE_MARKET_REQUIRED,
    STOPWORDS,
    LOC_ENTITIES,
    ORG_ENTITIES,
    TOPIC_TERMS,
)


# ══════════════════════════════════════════════════════════════════════════════
# 비부동산 제거
# ══════════════════════════════════════════════════════════════════════════════

def is_estate_related(title: str) -> bool:
    """
    부동산 기사 여부 판단.

    1. 기존 RE_EXCLUDE 적용
    2. 사건·범죄 기사 차단
    3. 금융·산업 기사 차단
    4. 스포츠 기사 차단
    5. 가전·제품 기사 차단
    6. 최종적으로 부동산 핵심어가 있어야 통과
    """

    if not title:
        return False

    t = normalize(title)

    # "전세계/전 세계"는 부동산 "전세"와 무관하므로 먼저 제거해서 오인식 방지
    t = t.replace('전세계', '').replace('전 세계', '').replace('전세기', '').replace('전세버스', '').replace('전세 버스', '').replace('전세선', '').replace('전세열차', '')

    # ---------------------------------------------------------
    # 1. 기존 비부동산 제외어
    # ---------------------------------------------------------

    if RE_EXCLUDE.search(t):
        return False

    # ---------------------------------------------------------
    # 2. 사건·범죄성 기사 차단
    # ---------------------------------------------------------

    if re.search(
        r"살인|살해|흉기|인신매매|폭행|강도|절도|시신|변사|"
        r"체포|구속|검거|입건|범행|범죄",
        t,
    ):
        return False

    # ---------------------------------------------------------
    # 3. 금융·산업 기사 오인 방지
    # ---------------------------------------------------------

    financial_industry = re.search(
        r"SK하이닉스|삼성전자|반도체|배터리|전기차|"
        r"코스피|코스닥|주가|주식|증시|상장|IPO|"
        r"기업대출|기업금융|회사채|자사주|중고차|"
        r"KDB생명|롯데손보|보험|M&A|인수합병|"
        r"자본확충|자본조달",
        t,
    )

    housing_context = re.search(
        r"아파트|주택|부동산|전세|월세|임대|분양|"
        r"청약|재건축|재개발|정비사업|집값|매매|"
        r"실거래|분양가|입주|미분양|주거|토지|"
        r"오피스텔|빌라|공동주택",
        t,
    )

    if financial_industry and not housing_context:
        return False

    # ---------------------------------------------------------
    # 4. 정치·정쟁성 기사 차단
    # ---------------------------------------------------------

    # '시장'은 시장(市長)과 시장(市場)이 같은 글자다. 시장(市場) 쓰임을 먼저 지운 뒤 검사한다.  # cleanup4
    t_pol = re.sub(
        r"(?:주택|아파트|부동산|매매|분양|전세|월세|주거|청약|재건축|재개발|임대|오피스텔|토지|"
        r"건설|금융|채권|증권|주식|거래|매물|집값|전월세|갭투자)\s*시장|"
        r"시장\s*(?:상황|전망|동향|가격|침체|안정|과열|분위기|금리|예상|전반|흐름|위축|회복|"
        r"반등|둔화|영향|충격|불안|혼조|수요|공급|참여자)",
        "",
        t,
    )

    if re.search(
        r"국민의힘|민주당|국힘|여당|야당|정당|정치권|"
        r"국회의원|대통령|총리|장관|시장|시의회|도의회|"
        r"정쟁|비판|공세|무능|논란|사과|선거|투표",
        t_pol,
    ):
        # 실제 주택정책·공급정책 자체를 설명하는 경우만 허용
        if not re.search(
            r"주택공급|공급대책|부동산정책|주택정책|"
            r"부동산규제|대출규제|청약제도|정비사업정책|"
            r"세제지원|세제개편|종부세|취득세|양도세|재산세|보유세|"
            r"임대세제|주택세제|부동산세제",
            t,
    ):
            return False

    # ---------------------------------------------------------
    # 5. 학교·교육 기사 차단
    # ---------------------------------------------------------

    if re.search(
        r"초등학교|중학교|고등학교|학교|교사|교원|"
        r"교육청|교육부|학생|학부모|수업|개교|"
        r"교육과정",
        t,
    ):
        # 주택 공급이나 부동산 시장과 직접 연결된 경우만 허용
        if not re.search(
            r"아파트|주택|분양|청약|재건축|재개발|"
            r"정비사업|주택공급|입주|부동산",
            t,
        ):
            return False

    # ---------------------------------------------------------
    # 6. 스포츠 기사 오인 방지
    # ---------------------------------------------------------

    if re.search(
        r"손흥민|축구|야구|농구|배구|"
        r"선수|구단|이적|득점|"
        r"토트넘|프리미어리그|K리그|월드컵",
        t,
    ):
        return False
    # '경기'(경기도·부동산 경기)와 '골'(골목)은 부동산 문맥이 없을 때만 스포츠로 본다
    if re.search(r"경기|골", t) and not housing_context:
        return False

    # ---------------------------------------------------------
    # 7. 가전·제품·기술 기사 오인 방지
    # ---------------------------------------------------------

    consumer_tech = re.search(
        r"에어컨|실외기|냉방|난방|가전|"
        r"신제품|신기술|제품 출시|제품 공개",
        t,
    )

    if consumer_tech and not housing_context:
        return False

    # ---------------------------------------------------------
    # 8. 최종 부동산 핵심어 확인
    #    강한 키워드 → 바로 통과
    #    약한 키워드만 있으면 → 시장 문맥 단어가 함께 있어야 통과
    # ---------------------------------------------------------

    # 재정비촉진구역·토지 보상·도시개발·복합도시 등도 부동산 기사로 본다  # busanfix
    if re.search(r"촉진\d*구역|토지보상|도시개발|복합도시|복합단지", t):
        return True

    # 주택시장·상가 임대료·상업용 부동산·외국인 토지 소유 등도 부동산 기사로 본다  # cleanup4
    if re.search(
        r"(?:주택|아파트|분양|전세|월세|매매|재건축|재개발|임대)\s*시장|"
        r"상가\s*(?:임대료|공실|매매|투자|시장)|공실률|상업\s*빌딩|상업용\s*부동산|"
        r"외국인.{0,30}(?:토지|주택|아파트)|"
        r"촉진\s*\d*\s*구역|토지\s*보상|도시\s*개발|복합\s*도시|복합\s*단지",
        t,
    ):
        return True

    # 공시지가·표준지·땅값·㎡당 가격 기사도 부동산 기사로 본다  # cleanup5
    if re.search(
        r"공시\s*지가|표준지|표준\s*주택|땅값|"
        r"(?:땅|토지|부지|지가).{0,30}당\s*[\d,.]+\s*(?:만|억)",
        t,
    ):
        return True

    if RE_ESTATE_STRONG.search(t):
        return True

    if RE_ESTATE_WEAK.search(t) and RE_ESTATE_CONTEXT.search(t):
        return True

    return False
    


def is_market_valid(title: str) -> bool:
    """
    시장동향 2차 필터.

    시장동향으로 분류된 기사 중에서도
    실제 부동산 시장과 직접 관련된 기사만 통과시킨다.
    """

    if not title:
        return False

    t = normalize(title)

    # "전세계/전 세계"는 부동산 "전세"와 무관하므로 먼저 제거해서 오인식 방지
    t = t.replace("전세계", "").replace("전 세계", "").replace("전세기", "").replace("전세버스", "").replace("전세 버스", "").replace("전세선", "").replace("전세열차", "")

    # ---------------------------------------------------------
    # 1. 기존 비부동산 제외어
    # ---------------------------------------------------------

    if RE_EXCLUDE.search(t):
        return False

    # ---------------------------------------------------------
    # 2. 사건·범죄 기사 차단
    # ---------------------------------------------------------

    if re.search(
        r"살인|살해|흉기|인신매매|폭행|강도|절도|시신|변사|"
        r"체포|구속|검거|입건|범행|범죄",
        t,
    ):
        return False

    # ---------------------------------------------------------
    # 3. 금융·산업 기사 차단
    # ---------------------------------------------------------

    if re.search(
        r"SK하이닉스|삼성전자|반도체|배터리|전기차|"
        r"코스피|코스닥|나스닥|주가|주식|증시|ETF|"
        r"기업대출|기업금융|회사채|자사주|중고차|"
        r"KDB생명|롯데손보|보험|M&A|인수합병",
        t,
    ):
        # 단, 실제 주택·부동산 시장을 직접 다루면 허용
        if not re.search(
            r"아파트|주택시장|부동산시장|부동산|"
            r"전세|월세|임대차|분양|청약|재건축|재개발|"
            r"정비사업|집값|매매가격|매매시장|전셋값|"
            r"분양가|미분양|입주|주거|토지|"
            r"오피스텔|빌라|공동주택",
            t,
        ):
            return False

    # ---------------------------------------------------------
    # 4. 스포츠 기사 차단
    # ---------------------------------------------------------

    if re.search(
        r"축구|야구|농구|배구|선수|구단|이적|득점|골|"
        r"경기|토트넘|프리미어리그|K리그|월드컵|손흥민",
        t,
    ):
        return False

    # ---------------------------------------------------------
    # 5. 제품·가전·소비재 기사 차단
    # ---------------------------------------------------------

    if re.search(
        r"에어컨|실외기|냉방|난방|온수|가전|"
        r"신제품|제품 출시|제품 공개|신기술",
        t,
    ):
        # 주택시장 정책·하자·공급 등과 직접 관련된 경우만 허용
        if not re.search(
            r"주택시장|부동산시장|분양|청약|재건축|재개발|"
            r"정비사업|주택공급|아파트 하자|공동주택 하자",
            t,
        ):
            return False

    # ---------------------------------------------------------
    # 6-00. 행사·교육 기사 제외
    if re.search(
        r"실무교육|세미나|포럼|기념식|출범식|시상식",
        t,
    ):
        return False

    # ---------------------------------------------------------
    # 6-0. 시장 전체 흐름 표현 필요
    # 단지·사건 등 개별 기사는 시장동향에서 뺀다.
    # 너무 많이 걸러지면 아래 표현을 추가해서 조절한다.
    # ---------------------------------------------------------

    if not re.search(
        r"아파트값|집값|매매가|전셋값|전세가|주택가격|매매가격|"
        r"전세가율|매매시장|전세시장|주택시장|부동산시장|"
        r"거래량|거래절벽|실거래|거래 증가|거래 감소|거래 급증|거래 급감|"
        r"미분양|입주물량|시세|호가|가격지수|매매수급|전세수급|"
        r"매수심리|상승률|하락률|변동률|상승세|하락세|상승 전환|하락 전환|"
        r"보합|전망|전월세|월세화|가격 상승|가격 하락|값 상승|값 하락|"
        r"오른|올랐|오르|내린|내렸|떨어|급등|급락|신고가|가격|거래|매매|전세|월세",
        t,
    ):
        return False

    # ---------------------------------------------------------
    # 6. 실제 시장 관련 핵심어
    # ---------------------------------------------------------

    if not re.search(
        r"아파트|부동산|주택|전세|월세|임대차|매매|"
        r"집값|전셋값|매매가격|거래량|거래|매물|"
        r"분양|분양가|청약|입주|미분양|"
        r"오피스텔|빌라|다세대|공동주택|"
        r"토지|상가|공시가|실거래|"
        r"재건축|재개발|정비사업|"
        r"건설사|시행사|공사비|PF|HUG|LH|SH|"
        r"주택공급|주거|역세권|용적률|정비구역",
        t,
    ):
        return False

    return True


# ══════════════════════════════════════════════════════════════════════════════
# 제목 정규화
# ══════════════════════════════════════════════════════════════════════════════

def normalize(title: str) -> str:
    """
    제목 정규화.

    - 매체명 꼬리표 제거
    - [속보] 등의 대괄호 제거
    - 날짜 제거
    - 특수문자 제거
    - 한자 제거
    - 공백 정리
    """

    if not title:
        return ""

    title = str(title).strip()

    # ----------------------------------------------------------
    # 제목 뒤 매체명 제거
    # 예:
    #   기사 제목 - 매일경제
    #   기사 제목 | 한국경제
    # ----------------------------------------------------------

    title = re.split(
        r"\s[-|]\s",
        title,
        maxsplit=1,
    )[0].strip()

    # ----------------------------------------------------------
    # [속보], [단독], [종합] 등 제거
    # ----------------------------------------------------------

    title = re.sub(
        r"^\[[^\]]+\]\s*",
        "",
        title,
    )

    # ----------------------------------------------------------
    # 날짜 제거
    # ----------------------------------------------------------

    title = re.sub(
        r"\d{4}[./-]\d{1,2}[./-]\d{1,2}",
        " ",
        title,
    )

    # ----------------------------------------------------------
    # 특수문자 제거
    # ----------------------------------------------------------

    title = re.sub(
        r"[^\w\s]",
        " ",
        title,
    )

    # ----------------------------------------------------------
    # 단독 한자 제거
    # ----------------------------------------------------------

    title = re.sub(
        r"(?<!\w)[\u4e00-\u9fff](?!\w)",
        " ",
        title,
    )

    # ----------------------------------------------------------
    # 공백 정리
    # ----------------------------------------------------------

    return re.sub(
        r"\s+",
        " ",
        title,
    ).strip()


# ══════════════════════════════════════════════════════════════════════════════
# 키워드 추출
# ══════════════════════════════════════════════════════════════════════════════

def synonym_normalize(text: str) -> str:
    """
    중복 판별 전 동의어/표기 차이를 하나로 통일한다.
    (예: "세금 질의" vs "세법 문의", "7달" vs "7개월")
    """

    text = re.sub(r"질의", "문의", text)
    text = re.sub(r"(\d+)달(?!러)", r"\1개월", text)

    return text


DEDUP_BOILERPLATE = {
    "재건축",
    "재개발",
    "시공",
    "시공권",
    "시공자",
    "확보",
    "선정",
    "나선다",
    "나섰다",
    "정비사업",
    "추진",
}


def keywords(title: str) -> set:
    """
    정규화된 제목에서 중복 판별용 핵심 키워드를 추출한다.
    """

    normalized = normalize(
        title
    )

    if not normalized:
        return set()

    normalized = synonym_normalize(
        normalized
    )

    return {
        word
        for word in normalized.split()
        if word not in STOPWORDS
        and word not in DEDUP_BOILERPLATE
        and len(word) >= 2
    }


def stem_keywords(title: str, n: int = 2) -> set:
    """
    핵심 키워드를 앞 n글자로 축약한 어간 집합.
    조사/접미사 차이(예: 종부세/종부세액, 1주택/1주택자)를 흡수한다.
    """

    return {
        word[:n]
        for word in keywords(title)
        if len(word) >= n
    }


SPECIFIC_TERM_GROUPS = [
    {"기본형건축비"},
    {"분양가상한제", "분상제"},
]


def has_specific_term_match(a: str, b: str) -> bool:
    """
    두 제목에 특정 정책·제도 고유 용어(약칭 포함)가 동시에
    등장하면 다른 신호 없이도 중복으로 판정한다.
    """

    a_nospace = a.replace(" ", "")
    b_nospace = b.replace(" ", "")

    for group in SPECIFIC_TERM_GROUPS:
        if (
            any(term in a_nospace for term in group)
            and any(term in b_nospace for term in group)
        ):
            return True

    return False


def has_price_rise_match(a: str, b: str) -> bool:
    """
    "분양가"(분양가격)와 상승 표현이 두 제목 모두에 나타나면
    같은 기본형건축비/분양가 인상 이슈로 보고 중복 판정한다.
    """

    price_terms = ("분양가", "분양가격")
    rise_terms = ("오르", "상승", "인상", "뛴다")

    def has_price_and_rise(text: str) -> bool:
        return (
            any(p in text for p in price_terms)
            and any(r in text for r in rise_terms)
        )

    return has_price_and_rise(a) and has_price_and_rise(b)


FAKE_SUBSCRIPTION_TERMS = (
    "부정청약", "위장미혼", "위장퇴사", "청약꼼수",
)


def has_fake_subscription_match(a: str, b: str) -> bool:
    """
    부정청약 계열 용어(위장미혼·위장퇴사 등)가 두 제목에 모두 있으면
    같은 단속 이슈로 보고 중복 판정한다.
    """
    a_ns = a.replace(" ", "")
    b_ns = b.replace(" ", "")

    def _hit(ns):
        if any(t in ns for t in FAKE_SUBSCRIPTION_TERMS):
            return True
        return (
            ("퇴사" in ns or "위장" in ns)
            and ("청약" in ns or "당첨" in ns)
        )

    return _hit(a_ns) and _hit(b_ns)


# 두 제목에 (그룹1 중 하나) + (그룹2 중 하나)가 모두 있으면 같은 이슈로 본다.
# 새 중복 사례가 생기면 여기에 한 줄씩 추가한다.
SPECIFIC_COMBO_RULES = [
    (("금감원", "금융감독원"), ("신탁",)),
    (("건산연", "건설산업연구원"), ("집값", "전셋값")),
    (("종부세",), ("당정",)),
    (("부동산산업의날",), ("제11회", "11회")),
    # cleanup-2026-12
    (("주담대", "주택담보대출"),
     ("문턱", "위험가중치", "자본규제", "자본부담", "고위험", "고액", "고가주택")),
    (("입주전망",), ("지수", "악화", "하락", "밑돌", "급락", "최저")),
    # cleanup2
    (("고가주택", "고위험", "15억", "고액"), ("대출", "주담대", "주택담보대출")),
    (("가계대출",), ("증가", "늘어", "늘었", "증가폭")),
    (("매입확약",), ("미분양", "LH")),
    (("캠코",), ("온비드", "공매")),
    # cleanup3
    (("토허제", "토허구역", "토지거래허가"),
     ("연장", "연내", "재검토", "해제", "갈림길", "결판", "운명")),
    (("전월세", "월세"), ("물가",)),
    (("서부산스마트밸리",), ("스마트밸리",)),
]


def has_combo_match(a: str, b: str) -> bool:
    """
    SPECIFIC_COMBO_RULES의 조합이 두 제목 모두에 나타나면 중복 판정한다.
    """
    a_ns = a.replace(" ", "")
    b_ns = b.replace(" ", "")

    for g1, g2 in SPECIFIC_COMBO_RULES:
        if (
            any(t in a_ns for t in g1) and any(t in a_ns for t in g2)
            and any(t in b_ns for t in g1) and any(t in b_ns for t in g2)
        ):
            return True

    return False


def has_busan_gap_match(a: str, b: str) -> bool:
    """
    "부산"+"집값/아파트값"+"격차/양극화" 조합이 두 제목 모두에
    나타나면 같은 부산 집값 격차ㆍ양극화 이슈로 보고 중복 판정한다.
    """

    price_terms = ("집값", "아파트값")
    gap_terms = ("격차", "양극화")

    def has_busan_price_gap(text: str) -> bool:
        return (
            "부산" in text
            and any(p in text for p in price_terms)
            and any(g in text for g in gap_terms)
        )

    return has_busan_price_gap(a) and has_busan_price_gap(b)


# ══════════════════════════════════════════════════════════════════════════════
# 엔티티 추출
# ══════════════════════════════════════════════════════════════════════════════

def extract_entities(title: str) -> set:
    """
    숫자·단위·지명·기관명을 추출한다.

    중복 기사에서
    동일 지역 / 동일 기관 / 동일 금액 등의
    핵심 엔티티가 겹치는지를 판단하는 데 사용한다.
    """

    if not title:
        return set()

    text = re.sub(
        r"[^\w\s.%]",
        " ",
        str(title),
    )

    entities = set()

    # ----------------------------------------------------------
    # 숫자 + 단위
    # ----------------------------------------------------------

    number_pattern = re.compile(
        r"\d+(?:\.\d+)?\s*"
        r"(?:억|만|건|%|개월|층|평|채|명|가구|조|억원|만원|km|년|세대)"
    )

    for match in number_pattern.finditer(text):

        entities.add(
            match.group().strip()
        )

    # ----------------------------------------------------------
    # 지역
    # ----------------------------------------------------------

    for location in LOC_ENTITIES:

        if location in text:

            entities.add(
                location
            )

    # ----------------------------------------------------------
    # 기관
    # ----------------------------------------------------------

    for organization in ORG_ENTITIES:

        if organization in text:

            entities.add(
                organization
            )

    return entities

# ══════════════════════════════════════════════════════════════════════════════
# 통계 용어 + 숫자 구간 추출 (근본적 중복 판정용)
# ══════════════════════════════════════════════════════════════════════════════

def extract_topics(title: str) -> set:
    """
    제목에서 부동산 통계 개념어(TOPIC_TERMS)를 추출한다.
    """

    if not title:
        return set()

    text = normalize(title)

    return {
        term
        for term in TOPIC_TERMS
        if term in text
    }


def extract_number_buckets(title: str) -> set:
    """
    제목에 나오는 퍼센트/소수 숫자를 10 단위 구간으로 묶어서 반환한다.
    "59.5%"와 "50대"가 둘 다 50구간으로 묶여, 표기가 달라도 같은 값으로 인식된다.
    """

    if not title:
        return set()

    text = str(title)

    buckets = set()

    for match in re.finditer(r'(\d+)(?:[.,](\d+))?\s*(?:%|퍼센트|대|포인트)', text):

        try:
            value = int(match.group(1))
        except Exception:
            continue

        bucket = (value // 10) * 10
        buckets.add(bucket)

    return buckets



# ══════════════════════════════════════════════════════════════════════════════
# 중복 제거
# ══════════════════════════════════════════════════════════════════════════════

def is_duplicate(
    new_title: str,
    seen: list,
) -> bool:
    """
    3단계 중복 판별.

    1단계:
        문자열 유사도

    2단계:
        키워드 Jaccard 유사도

    3단계:
        핵심 엔티티 중복
    """

    if not new_title:
        return False

    if not seen:
        return False

    new_normalized = normalize(
        new_title
    )

    if not new_normalized:
        return False

    new_keywords = keywords(
        new_title
    )

    new_entities = extract_entities(
        new_title
    )

    new_stems = stem_keywords(
        new_title
    )

    for old_title in seen:

        if not old_title:
            continue

        old_normalized = normalize(
            old_title
        )

        if not old_normalized:
            continue

        # ------------------------------------------------------
        # 0단계
        # 특정 정책/제도 고유 용어 동시 등장
        # ------------------------------------------------------

        if has_specific_term_match(
            new_normalized,
            old_normalized,
        ):
            return True

        if has_price_rise_match(
            new_normalized,
            old_normalized,
        ):
            return True

        if has_fake_subscription_match(
            new_normalized,
            old_normalized,
        ):
            return True

        if has_combo_match(
            new_normalized,
            old_normalized,
        ):
            return True

        if has_busan_gap_match(
            new_normalized,
            old_normalized,
        ):
            return True

        # ------------------------------------------------------
        # 1단계
        # 문자열 유사도
        # ------------------------------------------------------

        similarity = SequenceMatcher(
            None,
            new_normalized,
            old_normalized,
        ).ratio()

        if similarity >= 0.60:

            return True

        # ------------------------------------------------------
        # 2단계
        # 키워드 Jaccard
        # ------------------------------------------------------

        old_keywords = keywords(
            old_title
        )

        union = (
            new_keywords
            | old_keywords
        )
        jaccard = 0.0

        if union:

            intersection = (
                new_keywords
                & old_keywords
            )

            jaccard = (
                len(intersection)
                / len(union)
            )

            if jaccard >= 0.35:

                return True

        # ------------------------------------------------------
        # 2-1단계
        # 어간(앞 2글자) 기준 키워드 Jaccard
        # 조사/접미사 차이로 2단계에서 놓치는 동일 사안 기사를 잡는다.
        # ------------------------------------------------------

        old_stems = stem_keywords(
            old_title
        )

        if new_stems and old_stems:

            stem_union = new_stems | old_stems
            stem_intersection = new_stems & old_stems

            stem_jaccard = (
                len(stem_intersection) / len(stem_union)
                if stem_union else 0.0
            )

            if stem_jaccard >= 0.20:
                return True


        # ------------------------------------------------------
        # 3단계
        # 핵심 엔티티
        # ------------------------------------------------------

        old_entities = extract_entities(
            old_title
        )

        if (
            new_entities
            and old_entities
        ):

            common_entities = (
                new_entities
                & old_entities
            )

            if len(common_entities) >= 2:
                return True

            # 기관명이 겹치면 1개만 겹쳐도 중복 의심 + 키워드 절반 이상 겹칠 때만 확정
            common_org = common_entities & set(ORG_ENTITIES)
            if common_org and jaccard >= 0.30:
                return True

        # ------------------------------------------------------
        # 4단계
        # 통계 개념어 + 숫자 구간 (표현이 완전히 달라도 같은 통계 보도를 잡는다)
        # ------------------------------------------------------

        new_topics = extract_topics(new_title)
        old_topics = extract_topics(old_title)

        if new_topics and old_topics and (new_topics & old_topics):

            new_buckets = extract_number_buckets(new_title)
            old_buckets = extract_number_buckets(old_title)

            if new_buckets and old_buckets and (new_buckets & old_buckets):
                return True

    return False

# ══════════════════════════════════════════════════════════════════════════════
# 카테고리 분류
# ══════════════════════════════════════════════════════════════════════════════

_BUSAN_KEYS = (
    "부산", "해운대", "수영구", "동래구", "센텀", "광안", "명지", "에코델타", "오시리아",
    "기장군", "사하구", "사상구", "연제구", "금정구", "북항", "부산진", "영도", "강서구",
    "창원", "김해", "양산", "밀양", "진주", "거제", "통영", "경남", "울산",
    "대연", "초량", "범일동", "화명", "덕천", "다대포", "용호동", "문현", "남천", "전포",
    "괴정", "동삼",
)
_BUSAN_HOUSING = re.compile(
    r"아파트|주택|집값|전세|월세|분양|청약|재건축|재개발|정비|입주|부동산|매매|단지|"
    r"건설|주거|미분양|공급|토지|택지|개발|오피스텔|상가|임대|시세|공시|건축|분담금|조합"
)
_OTHER_REGIONS = re.compile(
    r"서울|경기도|경기지역|인천|수도권|대구|대전|광주|세종|제주|강원|충북|충남|전북|전남|경북|전국"
)


def _classify_busan(title, t, strict=True):
    """부산·경남·울산 기사면 '부산경남' 또는 '제외'를, 해당 없으면 None을 돌려준다.
    strict=False 이면 부동산 단어가 없는 기사는 판단하지 않고(None) 기존 분류에 맡긴다."""
    base = re.sub(r"르\s*센텀", "", re.sub(r"동\s*경남", "동", t))
    if not any(k in base for k in _BUSAN_KEYS):
        return None
    # 부산경남 현안 중 촉구·요구 성격의 정치 기사는 제외한다.
    if re.search(r"촉구|나서라|질타|규탄|요구|건의", title):
        return "제외"
    # 주택·부동산 단어가 없는 기사(공연장·행사 등)는 관련성이 약하다.
    if not _BUSAN_HOUSING.search(title):
        return "제외" if strict else None
    return "부산경남"


def classify(title: str) -> str:
    """
    부동산 뉴스 카테고리 분류.

    분류 우선순위:
    1. 청약
    2. 재건축
    3. 세제
    4. 정책
    5. 공급개발
    6. 부산경남
    7. 시장동향
    """
    t = normalize(title)

    # 단지 하나의 거래를 나열한 자동 생성 기사(MAI부동산)는 제외한다.
    if "MAI부동산" in t:
        return "제외"

    # 해외 부동산 기사는 국내 부동산 브리핑 대상이 아니므로 제외한다.
    # (나라 이름은 국내 기사와 섞일 수 있어 도시 이름 위주로 판정한다)
    if re.search(
        r"하노이|호치민|호찌민|푸미흥|하이퐁|푸꾸옥|베트남|방콕|자카르타|마닐라|쿠알라룸푸르|"
        r"뉴욕|맨해튼|런던|도쿄|오사카|상하이|베이징|홍콩|싱가포르|"
        r"두바이|시드니|멜버른|밴쿠버|토론토|샌프란시스코|로스앤젤레스",
        title,
    ):
        return "제외"

    # 지방의원·의회 발언 기사는 정치 기사로 보고 제외한다.
    if re.search(
        r"시의원|도의원|구의원|군의원|시의회|도의회|구의회|군의회",
        title,
    ):
        return "제외"

    # 정당·의원 간 공방 등 정치 기사는 부동산 뉴스가 아니므로 제외한다.
    # (한자는 normalize에서 지워지므로 원문 title에서 찾는다)
    if re.search(
        r"與|野|여야|여당|야당|국민의힘|국힘|민주당",
        title,
    ) and re.search(
        r"저격|공방|강온|대립|모임|결성|설전|탄핵|특검|갈등|충돌",
        title,
    ):
        return "제외"

    # 행사 결과 보도, 조합 공고, 의원 질의·촉구, 은행 상품 판촉은 부동산 뉴스가 아니다.
    if "성료" in t:
        return "제외"
    # 행사·공모·증시 시황·광고성 제목은 부동산 뉴스가 아니다.
    if re.search(r"토론회|세미나|포럼|간담회|설명회|워크숍", title):
        return "제외"
    if re.search(r"수기\s?공모|공모전|경진대회|사진전|백일장|캠페인", title):
        return "제외"
    if re.search(
        r"부동산주|건설주|은행주|증권주|보험주|리츠주|배당주|코스피|코스닥|증시|주가|목표가|종목|투자의견",
        title,
    ):
        return "제외"
    if re.search(r"지지율|탄핵", title):
        return "제외"
    if re.search(r"송치|불구속|구속|기소|검거|피의자|체포|징역|구속영장", title):
        return "제외"
    if re.search(r"하세요[\W_]*뉴스\s*$", title.strip()):
        return "제외"
    if "공고" in t and "조합" in t:
        return "제외"
    if re.search(r"[가-힣]{2,4}\s?의원(?![가-힣])", title) and re.search(
        r"질의|질타|촉구|건의", title
    ):
        return "제외"
    if re.search(
        r"카카오뱅크|토스뱅크|케이뱅크|(신한|국민|하나|우리|농협|기업|부산|경남|SC제일)은행",
        title,
    ) and re.search(r"면제|출시|이벤트|특판|프로모션|신상품", title):
        return "제외"

    # 입주전망지수 등 시장 심리 지표는 대출·금리 단어가 있어도 시장동향이다.
    if re.search(r"입주\s?전망|입주\s?경기", t):
        return "시장동향"

    # 부산·경남·울산 지역 기사는 분야와 상관없이 '부산경남'으로 모은다.
    # (다른 지역어가 함께 있는 전국 비교 기사는 기존 분류를 따른다)
    if not _OTHER_REGIONS.search(title):
        bc = _classify_busan(title, t, strict=False)
        if bc:
            return bc

    # ---------------------------------------------------------
    # 1. 청약
    # ---------------------------------------------------------

    if any(
        k in t.replace("미분양", "")
        for k in [
            "청약",
            "무순위",
            "청약통장",
            "특별공급",
            "특공",
            "일반공급",
            "청약경쟁률",
            "청약률",
            "분양권",
            "전매제한",
            "분양",
        ]
    ):
        return "청약"

    # ---------------------------------------------------------
    # 2. 재건축 / 재개발
    # ---------------------------------------------------------

    if any(
        k in t
        for k in [
            "재건축",
            "재개발",
            "정비사업",
            "정비구역",
            "가로주택",
            "리모델링",
            "통합재건축",
            "사업시행인가",
            "관리처분",
            "재건축조합",
            "재개발조합",
            "정비조합",
        ]
    ):
        return "재건축"

    # ---------------------------------------------------------
    # 3. 세제
    # ---------------------------------------------------------

    if any(
        k in t.replace("전세금", "").replace("월세금", "")
        for k in [
            "종부세",
            "취득세",
            "양도세",
            "재산세",
            "보유세",
            "세금",
            "세제",
            "세법",
            "비과세",
            "감면",
            "절세",
            "공시가",
            "장특공제",
        ]
    ):
        return "세제"

    # 전세사기 피해·점검, 불법거래 조사·단속은 정책 기사로 분류한다.
    if (
        "전세사기" in t and re.search(r"피해|방지|점검|지원|특별법|인정|대책|근절|예방", t)
    ) or re.search(r"불법\s?거래|불법\s?중개|기획조사|자율점검|거래\s?조사|부동산\s?단속", t):
        return "정책"

    # ---------------------------------------------------------
    # 4. 정책
    # ---------------------------------------------------------

    if any(
        k in t
        for k in [
            "가계대출",
            "가계부채",
            "금융당국",
            "금융위",
            "한국은행",
            "기준금리",
            "규제지역",
            "조정대상지역",
            "스트레스",
            "대출",
            "금리",
            "정책",
            "규제",
            "완화",
            "DSR",
            "LTV",
            "DTI",
            "주담대",
            "담보대출",
            "전세대출",
            "임대차",
            "계약갱신",
            "전월세상한",
            "토허제",
            "토지거래허가",
        ]
    ):
        return "정책"

    # ---------------------------------------------------------
    # 5. 공급개발
    # ---------------------------------------------------------

    # 주택 공급·개발과 직접 연결되는 핵심어
    strong_supply_context = any(
        k in t
        for k in [
            "신도시",
            "공공주택",
            "주택공급",
            "공급대책",
            "공급확대",
            "공급촉진",
            "택지개발",
            "도시개발",
            "복합개발",
            "역세권개발",
            "역세권 개발",
            "개발사업",
            "토지보상",
            "사업시행자",
            "공공분양",
            "공공임대",
            "공공주택사업",
            "주택개발",
            "도시정비",
        ]
    )

    # 단독으로는 공급개발로 보지 않는 보조 키워드
    weak_supply_context = any(
        k in t
        for k in [
            "역세권",
            "용적률",
            "준공업지역",
            "산업단지",
        ]
    )

    # 보조 키워드는 주택·건축·개발 문맥이 함께 있을 때만 인정
    housing_development_context = any(
        k in t
        for k in [
            "아파트",
            "주택",
            "공동주택",
            "오피스텔",
            "분양",
            "공공주택",
            "주거",
            "주택공급",
            "주택개발",
            "개발사업",
            "건축",
            "착공",
            "입주",
            "택지",
        ]
    )

    if strong_supply_context:
        return "공급개발"

    if weak_supply_context and housing_development_context:
        return "공급개발"

    # ---------------------------------------------------------
    # 6. 부산경남
    # ---------------------------------------------------------

    if not _OTHER_REGIONS.search(title):
        bc = _classify_busan(title, t, strict=True)
        if bc:
            return bc

    # ---------------------------------------------------------
    # 7. 시장동향
    # ---------------------------------------------------------

    return "시장동향"
