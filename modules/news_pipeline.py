# news_pipeline.py
from datetime import datetime, timedelta
import re
from urllib.parse import urlparse

from modules.news_config import (
    KST,
    RSS_FEEDS,
    SOURCE_LIMITS,
    CAT_LIMITS,
)

from modules.rss_engine import fetch_rss

from modules.crawler_engine import (
    scrape_busan,
    scrape_kookje,
    scrape_naver_land,
)

from modules.google_engine import fetch_google

from modules.news_filter import (
    classify,
    is_duplicate,
    is_estate_related,
    is_market_valid,
    normalize,
)


_LINK_CACHE = {}
_LINK_BUDGET = [100]
_LINK_FAIL = [0]
_LINK_STATS = {"시도": 0, "성공": 0, "실패": 0, "예외": 0, "예산초과": 0, "연속실패중단": 0}
_LINK_MSGS = []

# 같은 분류 안에서 한 출처가 차지할 수 있는 최대 건수(부산경남은 예외)
CAT_SOURCE_MAX = 2


_FUNNEL = {}
_FUNNEL_SRC = ("부산일보", "국제신문")


_FUNNEL_SAMPLES = {}


def _fn(src, key, title=None):
    """부산일보·국제신문 기사가 어느 단계에서 빠지는지 센다(진단용)."""
    if src in _FUNNEL_SRC:
        d = _FUNNEL.setdefault(src, {})
        d[key] = d.get(key, 0) + 1
        if title and key in ("부동산아님", "분류제외", "중복", "날짜없음"):
            lst = _FUNNEL_SAMPLES.setdefault((src, key), [])
            if len(lst) < 8:
                lst.append(title)


def _clean_src(src):
    """출처 이름이 URL로 들어온 경우 도메인으로 정리한다."""
    s = (src or "").strip()
    if s.lower().startswith(("http://", "https://")):
        host = urlparse(s).netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        return host or s
    if re.fullmatch(r"(www\.)?[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", s):
        return s[4:] if s.lower().startswith("www.") else s
    return s


def _resolve_link(link):
    """
    구글뉴스 중간 주소(news.google.com/rss/articles/...)를 언론사 원문 주소로 바꾼다.
    브리핑에 실리는 기사에만 쓰고, 한 번 실행에 최대 100건까지 시도한다.
    연속 8번 실패하면 더 이상 요청하지 않는다.
    실패하거나 패키지가 없으면 원래 주소를 그대로 돌려준다.
    성공/실패 사유는 _LINK_STATS, _LINK_MSGS에 모아 실행이 끝날 때 출력한다.
    """
    if "news.google.com/rss/articles" not in link:
        return link
    if link in _LINK_CACHE:
        return _LINK_CACHE[link]
    if _LINK_BUDGET[0] <= 0:
        _LINK_STATS["예산초과"] += 1
        return link
    _LINK_BUDGET[0] -= 1
    _LINK_STATS["시도"] += 1

    resolved = link
    try:
        from googlenewsdecoder import gnewsdecoder

        result = gnewsdecoder(link, interval=1)
        # 최신 버전은 "success", 예전 버전은 "status" 키를 쓴다  # linkfix
        if (result.get("success") or result.get("status")) and result.get("decoded_url"):
            resolved = result["decoded_url"]
            _LINK_FAIL[0] = 0
            _LINK_STATS["성공"] += 1
        else:
            _LINK_FAIL[0] += 1
            _LINK_STATS["실패"] += 1
            if len(_LINK_MSGS) < 3:
                _LINK_MSGS.append(str(result.get("message", ""))[:80])
    except Exception as e:
        _LINK_FAIL[0] += 1
        _LINK_STATS["예외"] += 1
        if len(_LINK_MSGS) < 3:
            _LINK_MSGS.append(f"{type(e).__name__}: {str(e)[:60]}")

    if _LINK_FAIL[0] >= 8 and _LINK_BUDGET[0] > 0:
        _LINK_BUDGET[0] = 0
        _LINK_STATS["연속실패중단"] += 1

    _LINK_CACHE[link] = resolved
    return resolved


def get_clean_news():

    cats = [
        "청약",
        "재건축",
        "공급개발",
        "세제",
        "정책",
        "부산경남",
        "시장동향",
    ]

    results = {c: [] for c in cats}

    seen = []
    src_cnt = {}
    cat_src_cnt = {}

    now_kst = datetime.now(KST)

    print(f"[실행시각] {now_kst.strftime('%Y-%m-%d %H:%M KST')}")

    all_entries = []

    print("\n[A] RSS 피드")
    for name, url, eo in RSS_FEEDS:
        all_entries.extend(fetch_rss(name, url, eo, now_kst))

    print("\n[B] 스크래핑 (부산일보/국제신문/네이버부동산)")
    all_entries.extend(scrape_busan(now_kst))
    all_entries.extend(scrape_kookje(now_kst))
    all_entries.extend(scrape_naver_land(now_kst))

    print("\n[C] Google News RSS")
    all_entries.extend(fetch_google(now_kst))

    print(f"\n수집 합계(필터전): {len(all_entries)}건")

    all_entries.sort(
        key=lambda x: (x[0] or datetime.max.replace(tzinfo=KST)),
        reverse=True,
    )

    total = 0
    dup = 0
    nonre = 0

    for pub_dt, title, link, src in all_entries:

        total += 1
        src = _clean_src(src)
        if any(b in src for b in ("회사소개", "프리미엄콘텐츠", "Investing.com")):
            continue
        _fn(src, "수집")

        if pub_dt is None:
            _fn(src, "날짜없음", title)
            continue
        _win = 72 if (src in ("부산일보", "국제신문") and "news.google.com" not in link) else 24
        if (now_kst - pub_dt) > timedelta(hours=_win):
            _fn(src, "24시간초과")
            continue

        if not is_estate_related(title):
            nonre += 1
            _fn(src, "부동산아님", title)
            continue

        if is_duplicate(title, seen):
            dup += 1
            _fn(src, "중복", title)
            continue

        cat = classify(title)
        # 부산일보·국제신문 섹션에서 직접 수집한 지역 기사는 '부산경남'으로 모은다  # busan-source2
        # (정책 분류이거나 서울·수도권·전국·대통령·정부·국토부가 제목에 있으면 기존 분류를 따른다)
        if (
            cat in results
            and cat not in ("부산경남", "정책")
            and src in ("부산일보", "국제신문")
            and "news.google.com" not in link
            and not re.search(r"서울|수도권|전국|경기도|인천|대통령|정부|국토부", title)
        ):
            cat = "부산경남"

        if cat not in results:
            _fn(src, "분류제외", title)
            continue

        if cat == "시장동향" and not is_market_valid(title):
            nonre += 1
            _fn(src, "시장필터")
            continue

        if src in SOURCE_LIMITS:
            if src_cnt.get(src, 0) >= SOURCE_LIMITS[src]:
                _fn(src, "출처한도")
                continue

        limit = CAT_LIMITS.get(cat)
        if limit is not None:
            if len(results[cat]) >= limit:
                _fn(src, "분류한도")
                continue

        if cat != "부산경남" and cat_src_cnt.get((cat, src), 0) >= CAT_SOURCE_MAX:
            _fn(src, "분류별출처상한")
            continue

        pub_str = pub_dt.strftime("%m/%d %H:%M") if pub_dt else ""

        results[cat].append({
            "title": normalize(title),
            "link": _resolve_link(link),
            "src": src,
            "pub_str": pub_str,
        })

        seen.append(title)
        _fn(src, "채택")
        src_cnt[src] = src_cnt.get(src, 0) + 1
        cat_src_cnt[(cat, src)] = cat_src_cnt.get((cat, src), 0) + 1

    saved = sum(len(v) for v in results.values())

    print(
        f"\n[결과] 수집 {total}건 | 중복제거 {dup}건 | "
        f"시장필터 {nonre}건 | HTML 저장 {saved}건"
    )

    for cat in cats:
        print(f"  [{cat}] {len(results[cat])}건")

    print("\n[구글 링크 변환]")
    print("  " + " | ".join(f"{k} {v}" for k, v in _LINK_STATS.items()))
    for m in _LINK_MSGS:
        print(f"  실패 사유 예시: {m}")

    print("\n[부산 기사 깔때기]")
    for s in _FUNNEL_SRC:
        d = _FUNNEL.get(s, {})
        print(f"  {s}: " + (" | ".join(f"{k} {v}" for k, v in d.items()) or "수집 0"))

    for (s, k), lst in _FUNNEL_SAMPLES.items():
        print(f"  [{s} {k} 예시]")
        for ti in lst:
            print(f"    - {ti[:60]}")

    print("\n[매체별]")
    for k, v in sorted(src_cnt.items(), key=lambda x: -x[1]):
        print(f"  {k}: {v}건")

    return results
