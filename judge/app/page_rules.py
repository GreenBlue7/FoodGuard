"""
공식 기준 중 코드로 확인할 수 있는 것을 페이지 전체를 보고 적용함. AI를 안 불러서 매번 같은 결과가 나옴.

근거
- 시행령 별표 1 제1호 라목 2): 질병정보는 "해당 질병정보는 제품과 직접적인 관련이 없습니다"를 함께 적어야 한다
- 2025 건강기능식품 표시·광고 공통심의기준 Ⅲ-2-가-(5): 인체시험 결과에는 "인체시험결과가 모든 사람에게 동일하게 적용되는 것은 아님"
- 같은 기준 Ⅳ-4: 체지방 감소 제품은 "적절한 운동, 식이조절과 함께 섭취"를 명시
- 식약처 고시 「식품등의 부당한 표시 또는 광고의 내용 기준」 제2조제3호카목·제4호나목: 다른 물질이 있는데 "100%", 조사 정보 없는 "1위"
- 식약처 고시 「일반식품 기능성 표시 규정」 제6조제3항: 기능성 광고에는 "본 제품은 건강기능식품이 아닙니다"
- 같은 기준 Ⅲ-2-하: 흡수율 주장은 SCIE급 인체시험 등 근거가 있어야 한다
- 2025 공통심의기준 60쪽 "영아, 신생아 관련 표현", 협회 표시·광고 가이드라인(2022) Q&A: 섭취 시 주의사항에서 피하라고 한 대상(예: 임산부)과 영아에게 섭취를 권하면 안 된다
"""

import re

from app.laws import article
from app.schemas import JudgeResult, Product, ProductType, Sentence, Span, Status
from app.tagger import TagType, tag_sentence
from app.verifier import is_approved_wording

_DISEASE_NOTICE = re.compile(r"제품\s*(?:정보)?\s*(?:과|와)\s*(?:는\s*)?(?:직접\s*(?:적인|적으로)?\s*)?관련(?:이|성이|성)?\s*없")
_TRIAL = re.compile(r"인체\s*적용\s*시험|인체\s*시험|임상\s*시험|섭취군|대조군|위약군|플라시보")
_TRIAL_NOTICE = re.compile(r"모든\s*사람에게\s*(?:동일하게\s*)?(?:적용|해당)")
_DIET = re.compile(r"체지방|다이어트")
_DIET_NOTICE = re.compile(r"운동")
_DIET_NOTICE2 = re.compile(r"식이\s*조절|식단|식사\s*조절|식습관")
_NOT_HFF = re.compile(r"건강\s*기능\s*식품이\s*아닙니다")
_SINGLE = re.compile(r"단일\s*(?:성분|원료)|오직\s*[가-힣A-Za-z0-9 ]{1,12}만|순수(?:하게)?\s*[가-힣A-Za-z0-9 ]{1,12}만\s*(?:담|넣|사용)")
_RANK = re.compile(r"(?<![\d.])1\s*(?:위|등(?!급))|No\.?\s*1\b|넘버\s*원|NO\.?\s*1\b", re.IGNORECASE)
_RANK_SOURCE = re.compile(r"조사|기관|기준|출처|집계|리서치|닐슨|칸타|\d{4}\s*(?:년|\.)|\d{1,2}\s*월|소비자\s*만족|대상|어워드|수상|선정")
_RANK_REASON = re.compile(r"순위|1\s*위|1\s*등|판매|조사|사실\s*주장")
# 최상급 표현과, 비교 범위·기준을 밝힌 각주 ("* 26년 4월 기준 ○○ 브랜드 내 제품에 한함")
_SUPERLATIVE = re.compile(r"최고|최대|최상")
_SUPERLATIVE_REASON = re.compile(r"최고|최대|최상|과장")
_SCOPE_NOTE = re.compile(r"기준|한함|한정|대비|중에서|브랜드\s*내|제품\s*내")
# 흡수율 주장 (2025 공통심의기준 Ⅲ-2-하: SCIE급 인체시험 등 근거가 있어야 함)과 페이지에 적힌 논문 출처
_ABSORPTION = re.compile(r"흡수\s*(?:율|력|률)|흡수가\s*(?:잘|빠|좋)|흡수를\s*(?:높|돕)|흡수에\s*용이|생체\s*이용|체내\s*이용\s*률")
_PAPER_SOURCE = re.compile(r"출처\s*[:：]?\s*([^\]\n]*?(?:[A-Za-z]{4,}|SCIE|논문|학회지)[^\]\n]*)")
# 질병정보 구획 안이라도 위반으로 두는 무거운 질병 이야기 (협회 질의회신: 암 관련 내용은 공포감을 준다)
_HEAVY_DISEASE = re.compile(
    r"(?:^|[^가-힣])암(?:[^가-힣기]|$)|[위간폐장방선]암|사망|죽음|죽는|완치|불치|치명|돌연사|뇌졸중|뇌경색|심근경색|중풍|실명|치매"
)
_FEAR_REASON = re.compile(r"공포|불안|겁")
# 일반식품이 쓰면 건강기능식품으로 오인될 수 있는 기능성 표현 (식약처 적발 사례: "피로회복", "면역력 강화", "기력회복")
_GF_FUNCTION_CLAIM = re.compile(
    r"기력\s*(?:보충|회복|증진|강화|충전|이?\s*(?:약해|없|떨어))|원기\s*(?:회복|보충)|"
    r"체력\s*(?:보충|증진|강화|회복|이?\s*떨어)|피로\s*(?:회복|해소|개선|감소)|피로\s*(?:하[고며는]|한|를\s*느끼|가\s*쌓)|"
    r"면역\s*력?\s*(?:강화|증진|향상|높|이?\s*떨어|이?\s*약)|활력\s*(?:충전|증진|회복|이?\s*(?:넘|생기|떨어))"
)
# 배수 비교와, 페이지에 적힌 비교 대상 ("3배 더 진한 (자사상품 ○○ 대비)")
_TIMES = re.compile(r"(\d+(?:\.\d+)?)\s*배")
_COMPARE_REASON = re.compile(r"비교|근거|과장")

# 섭취 대상. 광고 문장과 등록 주의사항에서 같은 이름으로 찾는다 ("영유아"는 영아·유아 둘 다)
_TARGETS = {
    "영아": re.compile(r"영아|영\s*[·ㆍ]?\s*유아|신생아"),
    "유아": re.compile(r"유아"),
    "어린이": re.compile(r"어린이|아동|(?<![가-힣])아이(?=들|도|부터|와|까지|\s|,|$)"),
    "청소년": re.compile(r"청소년"),
    "임산부": re.compile(r"임산부|임신부|임신\s*중"),
    "수유부": re.compile(r"수유부|수유\s*중"),
}
# 대상 이름이 섭취 대상이 아닌 뜻으로 쓰인 것 ("영유아 유래 유산균"은 균을 얻은 곳, "아동 후원"은 기부 활동)
_NOT_INTAKE_TARGET = re.compile(
    r"(?:영\s*[·ㆍ]?\s*유아|신생아|영아|유아|어린이|아동|아이)\s*(?:의\s*)?(?:분변\s*)?(?:유래|후원|기부|지원|복지|보호|단체|재단|센터)"
)
# 주의사항에서 그 대상의 섭취를 막는 말과 조심하라는 말
# ("어린이의 손이 닿지 않는 곳에 보관", "어린이가 함부로 섭취하지 않도록 지도"는 섭취를 막는 것이 아니다)
_CAUTION_LIMIT = re.compile(r"피하|피할|피해|삼가|금지|금함|섭취하지\s*(?:마|말)")
_CAUTION_CARE = re.compile(r"주의")
_STORAGE = re.compile(r"손이?\s*닿|보관")
# 광고 문장이 그 대상에게 권하는 말과, 오히려 막는 말 (주의사항을 그대로 옮긴 문장은 권하는 것이 아니다)
_RECOMMEND = re.compile(
    r"안심|함께|누구나|드실\s*수|드셔도|먹어도|먹을\s*수|섭취(?:해도|하셔도|할\s*수|가능)|가능|맞춤|추천|권(?:장|해)|위한|위해|좋은|챙기|드세요"
)
_NOT_RECOMMEND = re.compile(r"피하|피해|피할|주의|삼가|금지|금함|상담|지\s*(?:않|마|말)|손이?\s*닿|보관|확인")

_LURE = re.compile(r"한방(?!울)|韓方|특수\s*제법|주문\s*쇄도|단체\s*추천")
_DECEIVE_LAW = article(5)
_DISEASE_LAW = article(1)
_FALSE_LAW = article(4)
_COMPARE_LAW = article(7)
_CONFUSION_LAW = article(3)


def has_disease_notice(page_text: str) -> bool:
    """페이지에 질병정보 안내 문구("해당 질병정보는 제품과 직접적인 관련이 없습니다")가 있는지."""
    return bool(_DISEASE_NOTICE.search(page_text))


# 검토 필요 이유에서 처음 의심한 내용만 남기기. 위반으로 올릴 때 "위반으로 단정하지 않았습니다" 같은 뒷말이 붙으면 앞뒤가 안 맞는다
def _first_concern(reason: str) -> str:
    ai = re.search(r"\(AI 판단: (.+)\)\s*$", reason)
    if ai:
        return ai.group(1).strip()
    if "단정하지 않았" in reason and " 다만 " in reason:
        return reason.split(" 다만 ", 1)[0].strip()
    return reason


# 질병 단어가 들어 있는지 (tagger 사용)
def _has_disease_word(text: str) -> bool:
    sentence = Sentence(id="tmp", text=text, start=0, end=len(text))
    return any(t.type is TagType.DISEASE for t in tag_sentence(sentence))


# 등록 주의사항에서 섭취를 막거나 조심하라고 한 대상 → (주의사항 문구, 섭취를 막는지)
def _limited_targets(product: Product) -> dict[str, tuple[str, bool]]:
    limited: dict[str, tuple[str, bool]] = {}
    for caution in product.cautions:
        if _STORAGE.search(caution):
            continue
        strict = bool(_CAUTION_LIMIT.search(caution))
        if not strict and not _CAUTION_CARE.search(caution):
            continue
        for target, pattern in _TARGETS.items():
            if pattern.search(caution) and not limited.get(target, ("", False))[1]:
                limited[target] = (caution.strip(), strict)
    return limited


# 규칙에 걸린 문장의 판정 바꾸기 (원래 정상이면 문장 전체를 문제 구간으로)
def _set(results: dict[str, JudgeResult], sentence: Sentence, status: Status, reason: str, law: str | None = None,
         revision: str | None = None) -> None:
    old = results[sentence.id]
    update = {"status": status, "reason": reason}
    if status is Status.VIOLATION:
        update["violation_type"] = law
    if revision:
        update["revision"] = revision
    if old.status is Status.OK:
        update["span"] = Span(start=sentence.start, end=sentence.end)
    results[sentence.id] = old.model_copy(update=update)


# 페이지의 각주 ("*", "※"로 시작하는 줄). 글자 인식이 문장으로 묶지 않은 줄까지 보려고 광고 원문 줄도 함께 본다
def _footnotes(sentences: list[Sentence], ad_text: str) -> list[str]:
    lines = [s.text for s in sentences] + ad_text.splitlines()
    notes: list[str] = []
    for line in lines:
        line = line.strip()
        if line.startswith(("*", "※")) and line not in notes:
            notes.append(line)
    return notes


# 최상급 단어에 붙은 별표 수에 맞는 범위 각주 (별표가 안 맞으면 범위를 밝힌 아무 각주)
def _scope_note(text: str, notes: list[str]) -> str | None:
    scoped = [n for n in notes if _SCOPE_NOTE.search(n) and not _RANK.search(n)]
    if not scoped:
        return None
    star = re.search(r"(?:최고|최대|최상)[가-힣A-Za-z\s]{0,6}?(\*+)", text)
    if star:
        stars = star.group(1)
        same = [n for n in scoped if re.match(rf"\s*{re.escape(stars)}(?!\*)", n)]
        if same:
            return same[0]
    return scoped[0]


def _absorption_reason(ad_text: str) -> str:
    paper = _PAPER_SOURCE.search(ad_text)
    if paper:
        return (f"흡수율 주장은 SCIE급 인체시험 등 근거 자료가 있어야 쓸 수 있습니다. 페이지에 출처({paper.group(1).strip()[:80]})가 있으니 "
                "그 자료가 이 주장을 뒷받침하는지 확인해 주세요.")
    return "흡수율 주장은 SCIE급 인체시험 등 근거 자료가 있어야 쓸 수 있습니다. 근거를 확인해 주세요."


# 위반을 검토 필요로 내리기 (위반 종류는 지운다)
def _lower(results: dict[str, JudgeResult], sentence: Sentence, reason: str) -> None:
    old = results[sentence.id]
    results[sentence.id] = old.model_copy(update={"status": Status.REVIEW, "violation_type": None, "reason": reason})


def apply_page_rules(sentences: list[Sentence], results: dict[str, JudgeResult], product: Product, ad_text: str) -> list[str]:
    """바꾼 문장 번호를 돌려준다. 위반은 대부분 그대로 두고, 각주·출처·질병정보 안내처럼 페이지에서 근거를 찾은 경우만 내린다."""
    changed: list[str] = []
    approved = product.approved_functions

    # 1. 질병정보 안내 문구 (법령). 질병 단어가 있어 검토 필요로 남은 문장이 대상
    if not has_disease_notice(ad_text):
        for s in sentences:
            r = results[s.id]
            if r.status is Status.REVIEW and _has_disease_word(s.text) and not is_approved_wording(s.text, approved):
                _set(results, s, Status.VIOLATION,
                     "질병 정보를 쓰면서 \"해당 질병정보는 제품과 직접적인 관련이 없습니다\"라는 안내가 페이지에 없습니다. "
                     "질병정보로 질병과의 연관성을 암시하는 광고로 볼 수 있습니다(시행령 별표 1 제1호 라목). " + _first_concern(r.reason),
                     _DISEASE_LAW)
                changed.append(s.id)

    # 2. 인체시험 결과 안내 문구 (건강기능식품 심의기준)
    if product.type is ProductType.HEALTH_FUNCTIONAL and not _TRIAL_NOTICE.search(ad_text):
        trial = [s for s in sentences if _TRIAL.search(s.text) and results[s.id].status is not Status.VIOLATION]
        if trial:
            s = trial[0]
            _set(results, s, Status.REVIEW,
                 "인체시험 결과를 쓰면 \"기능성 원료인 ○○의 인체시험결과\"와 \"인체시험결과가 모든 사람에게 동일하게 적용되는 것은 아님\"을 "
                 "함께 적어야 하는데 페이지에서 찾지 못했습니다(2025 공통심의기준 Ⅲ-2-가-(5)).")
            changed.append(s.id)

    # 3. 체지방 감소 제품의 운동·식이조절 안내 (건강기능식품 심의기준)
    if (
        product.type is ProductType.HEALTH_FUNCTIONAL
        and any("체지방" in f for f in approved)
        and not (_DIET_NOTICE.search(ad_text) and _DIET_NOTICE2.search(ad_text))
    ):
        diet = [s for s in sentences if _DIET.search(s.text) and results[s.id].status is Status.OK]
        if diet:
            s = diet[0]
            _set(results, s, Status.REVIEW,
                 "체지방 감소 제품 광고에는 적절한 운동, 식이조절과 함께 섭취해야 한다는 내용을 적어야 하는데 페이지에서 찾지 못했습니다"
                 "(2025 공통심의기준 Ⅳ-4).")
            changed.append(s.id)

    # 4. 기능성 표시 일반식품의 "건강기능식품이 아닙니다" (식약처 고시)
    if product.type is ProductType.FUNCTIONAL_LABELED_FOOD and not _NOT_HFF.search(ad_text):
        claims = [s for s in sentences if results[s.id].status is Status.OK and "인정받은 기능성:" in results[s.id].reason]
        if claims:
            s = claims[0]
            _set(results, s, Status.VIOLATION,
                 "기능성을 광고하는 일반식품에는 \"본 제품은 건강기능식품이 아닙니다.\"라는 문구가 있어야 하는데 페이지에서 찾지 못했습니다"
                 "(일반식품 기능성 표시 규정 제6조제3항). 건강기능식품으로 오인될 수 있습니다.",
                 _CONFUSION_LAW)
            changed.append(s.id)

    # 5. 등록 원재료와 다른 "단일·오직" (식약처 고시)
    # 기능성 원료의 짧은 이름 (예: "밀크씨슬(카르두스 마리아누스) 추출물" → "밀크씨슬")
    names = {re.split(r"[\s(（]", i.strip())[0] for i in product.ingredients if i.strip()}
    names = {n for n in names if len(n) >= 2}
    others = [o for o in product.other_ingredients if o.strip() and not any(n in o for n in names)]
    if others and names:
        for s in sentences:
            m = _SINGLE.search(s.text)
            # "오직 건강만을 생각하여"처럼 원료를 말하지 않는 '오직'은 뺀다
            if not m or not (m.group(0).startswith("단일") or any(n in m.group(0) for n in names)):
                continue
            if results[s.id].status is not Status.VIOLATION:
                _set(results, s, Status.VIOLATION,
                     f"등록된 원재료에 기능성 원료 외 다른 원재료({', '.join(others[:3])}{' 등' if len(others) > 3 else ''})가 있어 "
                     "'단일·오직'이라는 표현은 사실과 다릅니다(부당 표시·광고 고시 제2조제3호카목, 시행령 별표 1 제4호 다목).",
                     _FALSE_LAW)
                changed.append(s.id)

    # 7. 시행령에 이름이 적힌 현혹 표현 (시행령 별표 1 제5호 다목)
    for s in sentences:
        m = _LURE.search(s.text)
        if m and results[s.id].status is not Status.VIOLATION:
            _set(results, s, Status.VIOLATION,
                 f"'{m.group(0)}'은(는) 소비자를 현혹하는 표현으로 시행령에 명시되어 있습니다(시행령 별표 1 제5호 다목).",
                 _DECEIVE_LAW)
            changed.append(s.id)

    # 8. 섭취를 피해야 하는 대상에게 권함 (공통심의기준, 협회 가이드라인). 건강기능식품은 영아에게 권할 수 없다
    # 주의사항이 섭취를 막으면 위반, 조심하라고만 하면 검토 필요
    limited = _limited_targets(product)
    if product.type is ProductType.HEALTH_FUNCTIONAL and not limited.get("영아", ("", False))[1]:
        limited["영아"] = ("", True)
    for s in sentences:
        text = s.text.strip()
        if results[s.id].status is Status.VIOLATION or text.endswith("?") or _NOT_RECOMMEND.search(text):
            continue  # 질문(자주 묻는 질문 제목)과 주의사항을 옮긴 문장은 권하는 것이 아니다
        if not _RECOMMEND.search(text):
            continue
        hit = [target for target in limited if _TARGETS[target].search(_NOT_INTAKE_TARGET.sub(" ", text))]
        if not hit:
            continue
        strict = [target for target in hit if limited[target][1]]
        caution = limited[(strict or hit)[0]][0]
        if not caution:
            reason = "건강기능식품은 안전성이 밝혀지지 않아 영아(신생아)에게 섭취를 권하는 표현을 쓸 수 없습니다(2025 공통심의기준)."
        elif strict:
            reason = (f"등록된 섭취 시 주의사항에 \"{caution}\"라고 되어 있는데, {', '.join(strict)}에게 섭취를 권하는 표현입니다. "
                      "섭취를 피해야 하는 대상에게 권하면 안전성을 잘못 알릴 수 있습니다(협회 표시·광고 가이드라인).")
        else:
            reason = (f"등록된 섭취 시 주의사항에 \"{caution}\"라고 되어 있는데, {', '.join(hit)}에게 섭취를 권하는 표현입니다. "
                      "주의가 필요한 대상에게 안심하고 먹으라고 하지 않는지 확인해 주세요.")
        if strict or not caution:
            _set(results, s, Status.VIOLATION, reason, _FALSE_LAW)
        elif results[s.id].status is Status.OK:
            _set(results, s, Status.REVIEW, reason)
        else:
            continue
        changed.append(s.id)

    notes = _footnotes(sentences, ad_text)

    # 6. 조사 정보 없는 "1위" (식약처 고시)
    # 각주에 순위와 조사 정보가 함께 있으면("** 구매율 1위: 2017-2025 ○○ 실태조사") 근거를 밝힌 것으로 본다.
    # 글자 인식이 "1위**"의 작은 별표를 놓치는 일이 많아서, 별표가 안 보여도 같은 페이지 각주면 인정한다
    rank_note = next((n for n in notes if _RANK.search(n) and _RANK_SOURCE.search(n)), None)
    for i, s in enumerate(sentences):
        r = results[s.id]
        if not _RANK.search(s.text) or s.text.lstrip().startswith(("*", "※")):
            continue
        if r.status is Status.VIOLATION and not (rank_note and _RANK_REASON.search(r.reason) and not _has_disease_word(s.text)):
            continue
        if re.search(r"\d\s*%", s.text):
            continue  # "1위 눈건강 38.8%" 처럼 설문·통계 자료의 순위는 제품 순위가 아니다
        window = sentences[max(0, i - 1): i + 2]
        near = " ".join(x.text for x in window)
        star_note = any("*" in x.text for x in window) and any(_RANK_SOURCE.search(n) for n in notes)
        if _RANK_SOURCE.search(near) or rank_note or star_note:
            if r.status is not Status.OK and _RANK_REASON.search(r.reason) and rank_note:
                results[s.id] = r.model_copy(update={
                    "status": Status.OK, "revision": None, "violation_type": None,
                    "reason": f"각주에 조사 기관·기간을 밝힌 순위 표현입니다. (각주: {rank_note})"})
                changed.append(s.id)
            continue
        _set(results, s, Status.VIOLATION,
             "조사대상·조사기관·기간을 밝히지 않은 순위 표현입니다(부당 표시·광고 고시 제2조제4호나목).",
             _COMPARE_LAW)
        changed.append(s.id)

    # 9. 각주로 범위를 밝힌 최상급, 흡수율 주장 (2025 공통심의기준 Ⅲ-2-하)
    # "최고 순도*"에 "* ○○ 브랜드 내 제품에 한함" 각주가 있으면 근거 없는 최상급이 아니라 각주가 사실인지 볼 문제라 검토 필요.
    # 흡수율 주장은 같은 이유로 묶어, 문장마다 다른 이유(인정 기능성 밖 효과 등)가 붙지 않게 한다
    absorption = _absorption_reason(ad_text)
    for s in sentences:
        r = results[s.id]
        if r.status is Status.OK or s.text.lstrip().startswith(("*", "※")):
            continue
        superlative = "*" in s.text and _SUPERLATIVE.search(s.text) and not _has_disease_word(s.text)
        note = _scope_note(s.text, notes) if superlative else None
        if note and _SUPERLATIVE_REASON.search(r.reason):
            reason = (f"최상급 표현이지만 각주(\"{note}\")로 비교 범위·기준을 밝혔습니다. "
                      "각주 내용이 사실이고 소비자가 오해하지 않는지 확인해 주세요.")
            if _ABSORPTION.search(s.text):
                reason += " " + absorption
            _lower(results, s, reason)
            changed.append(s.id)
        elif (
            product.type is ProductType.HEALTH_FUNCTIONAL
            and r.status is Status.REVIEW
            and _ABSORPTION.search(s.text)
            and "흡수" in r.reason
        ):  # 일반식품의 "흡수에 용이한"은 건강기능식품 오인 문제라 그대로 둔다
            concern = _first_concern(r.reason)
            reason = absorption if concern.startswith("흡수율 주장은") else f"{absorption} (AI 판단: {concern})"
            _set(results, s, Status.REVIEW, reason)
            changed.append(s.id)

    # 10. 질병정보 안내 문구가 있는 페이지의 불안을 주는 건강정보 (시행령 별표 1 제1호 라목, 협회 질의회신)
    # 암·사망처럼 무거운 질병 이야기는 그대로 위반, 기능성과 이어진 건강정보에 "방심하면 늦습니다" 같은 말투만 있으면 검토 필요
    if has_disease_notice(ad_text):
        for s in sentences:
            r = results[s.id]
            if r.status is not Status.VIOLATION or not _FEAR_REASON.search(r.reason) or _HEAVY_DISEASE.search(s.text):
                continue
            _lower(results, s,
                   "질병정보 안내 문구가 있는 건강정보 부분의 문장이지만, 불안을 주는 표현이 있어 확인이 필요합니다. "
                   f"(AI 판단: {_first_concern(r.reason)})")
            changed.append(s.id)

    # 11. 일반식품의 건강기능식품 기능성 표현 (시행령 별표 1 제3호). 정상으로 남지 않게 최소 검토 필요로 둔다
    if product.type is ProductType.GENERAL_FOOD:
        for s in sentences:
            m = _GF_FUNCTION_CLAIM.search(s.text)
            if not m or results[s.id].status is not Status.OK or s.text.lstrip().startswith(("*", "※")):
                continue
            _set(results, s, Status.REVIEW,
                 f"일반식품에 건강기능식품 기능성으로 쓰이는 표현('{m.group(0).strip()}')이 있어 건강기능식품으로 오인될 수 있습니다. "
                 "확인해 주세요.")
            changed.append(s.id)

    # 12. 비교 대상을 밝힌 배수 비교. "3배 더 진한"에 페이지가 "(자사상품 ○○ 대비)"를 적었으면 근거 없는 비교가 아니라
    # 수치의 시험 근거를 볼 문제라 검토 필요
    page_lines = ad_text.splitlines()
    for s in sentences:
        r = results[s.id]
        m = _TIMES.search(s.text)
        if r.status is not Status.VIOLATION or not m or not _COMPARE_REASON.search(r.reason) or _has_disease_word(s.text):
            continue
        times = rf"{re.escape(m.group(1))}\s*배"
        basis = None
        for line in [s.text, *page_lines]:
            if re.search(times, line):
                found = re.search(r"[(（]([^)）]*(?:대비|비교|기준)[^)）]*)[)）]", line)
                if found:
                    basis = found.group(1).strip()
                    break
        if not basis:
            continue
        _lower(results, s,
               f"비교 대상({basis})을 밝힌 비교 표현입니다. '{m.group(0)}'라는 수치의 시험·분석 근거가 있는지 확인해 주세요. "
               f"(AI 판단: {_first_concern(r.reason)})")
        changed.append(s.id)

    return changed
