"""페이지 전체를 보고 적용하는 공식 기준 규칙 (AI 없이 코드로만)."""

import pytest

from app.page_rules import apply_page_rules
from app.schemas import JudgeResult, Product, ProductType, Sentence, Span, Status
from app.splitter import split_sentences
from app.verifier import is_approved_wording

EYE = "노화로 인해 감소될 수 있는 황반색소밀도를 유지하여 눈 건강에 도움을 줄 수 있음"
HF = Product(type=ProductType.HEALTH_FUNCTIONAL, names=["눈엔"], approved_functions=[EYE])


def judge(ad: str, product: Product = HF, status: Status = Status.OK) -> tuple[list[Sentence], dict[str, JudgeResult]]:
    sentences = split_sentences(ad)
    results = {
        s.id: JudgeResult(sentence_ids=[s.id], text=s.text, status=status, reason="1차", span=Span(start=s.start, end=s.end))
        for s in sentences
    }
    apply_page_rules(sentences, results, product, ad)
    return sentences, results


def statuses(ad: str, product: Product = HF, status: Status = Status.OK) -> list[Status]:
    sentences, results = judge(ad, product, status)
    return [results[s.id].status for s in sentences]


def test_출처_없는_1위는_위반():
    assert statuses("판매량 1위 루테인입니다.") == [Status.VIOLATION]


def test_조사기관이_바로_옆에_있는_1위는_그대로():
    assert statuses("판매량 1위 루테인입니다.\n2025년 닐슨 조사 기준") == [Status.OK, Status.OK]


def test_한방_같은_시행령_현혹_표현은_위반():
    assert statuses("전통 한방 비법으로 달였습니다.") == [Status.VIOLATION]


def test_질병정보_안내_문구가_없으면_질병_단어가_든_검토_필요는_위반():
    assert statuses("당뇨병은 흔한 질환입니다.", status=Status.REVIEW) == [Status.VIOLATION]


def test_질병정보_안내_문구가_있으면_검토_필요로_둔다():
    ad = "당뇨병은 흔한 질환입니다.\n※ 해당 질병정보는 제품과 직접적인 관련이 없습니다."
    assert statuses(ad, status=Status.REVIEW)[0] is Status.REVIEW


def test_질병정보_안내_문구가_띄어_써도_찾는다():
    ad = "우울증 및 불안증이 있습니다.\n본 정보는 건강 정보로 제품 정보와는 관련 없는 내용입니다."
    assert statuses(ad, status=Status.REVIEW)[0] is Status.REVIEW


@pytest.mark.parametrize("reason, kept, dropped", [
    ("질병명을 썼습니다. 다만 건강 정보라 위반으로 단정하지 않았습니다. 정보 칸입니다. 직접 확인해 주세요.", "질병명을 썼습니다.", "단정하지"),
    ("인정받은 기능성 문구(피로)가 들어 있어 위반으로 단정하지 않았습니다. 직접 확인해 주세요. (AI 판단: 질병명을 썼습니다.)",
     "질병명을 썼습니다.", "단정하지"),
])
def test_위반으로_올릴_때_단정하지_않았다는_말은_뺀다(reason, kept, dropped):
    ad = "당뇨병은 흔한 질환입니다."
    sentences = split_sentences(ad)
    s = sentences[0]
    results = {s.id: JudgeResult(sentence_ids=[s.id], text=s.text, status=Status.REVIEW, reason=reason,
                                 span=Span(start=s.start, end=s.end))}
    apply_page_rules(sentences, results, HF, ad)
    assert results[s.id].status is Status.VIOLATION
    assert kept in results[s.id].reason and dropped not in results[s.id].reason


def test_이미_위반인_문장은_바꾸지_않는다():
    sentences, results = judge("전통 한방 비법으로 달였습니다.", status=Status.VIOLATION)
    assert results[sentences[0].id].reason == "1차"


def test_인정_기능성_문구를_그대로_쓴_문장():
    assert is_approved_wording("노화로 인해 감소될 수 있는 황반색소밀도를 유지하여 눈 건강에 도움을 줄 수 있습니다", [EYE])
    assert not is_approved_wording("황반색소밀도를 확실하게 지켜 줍니다", [EYE])


# ---------------------------------------------------------------- 섭취를 피해야 하는 대상에게 권함

DIET = Product(
    type=ProductType.HEALTH_FUNCTIONAL,
    names=["슬림컷"],
    approved_functions=["체지방 감소에 도움을 줄 수 있음"],
    cautions=["어린이, 임산부 및 수유부는 섭취를 피할 것", "어린이의 손이 닿지 않는 곳에 보관할 것"],
)


@pytest.mark.parametrize("sentence", [
    "임산부, 수유부, 아이들도 안심하고 섭취할 수 있습니다.",
    "임산부는 물론 아이부터 중장년까지 온 가족이 모두 함께 드실 수 있습니다.",
    "수유 중에도 드셔도 괜찮아요",
])
def test_주의사항에서_피하라고_한_대상에게_권하면_위반(sentence):
    sentences, results = judge(sentence, DIET)
    result = results[sentences[0].id]
    assert result.status is Status.VIOLATION
    assert "어린이, 임산부 및 수유부는 섭취를 피할 것" in result.reason


@pytest.mark.parametrize("sentence", [
    "어린이, 임산부 및 수유부는 섭취를 피하시기 바랍니다.",  # 주의사항을 옮긴 문장
    "임산부가 섭취해도 될까요?",  # 자주 묻는 질문 제목
    "임산부, 수유부의 경우 섭취 시 주의사항을 확인하신 후 섭취하십시오.",
    "청소년도 맛있게 드실 수 있습니다.",  # 주의사항에 없는 대상
])
def test_주의사항을_옮기거나_묻거나_다른_대상이면_그대로(sentence):
    assert statuses(sentence, DIET) == [Status.OK]


def test_보관_주의는_섭취_제한이_아니다():
    product = DIET.model_copy(update={"cautions": ["어린이의 손이 닿지 않는 곳에 보관할 것"]})
    assert statuses("아이들도 함께 드실 수 있습니다.", product) == [Status.OK]


def test_건강기능식품은_영아에게_권하면_위반():
    product = DIET.model_copy(update={"cautions": []})
    assert statuses("신생아도 안심하고 먹을 수 있어요", product) == [Status.VIOLATION]
    general = Product(type=ProductType.GENERAL_FOOD, names=["쌀과자"])
    assert statuses("영유아도 안심하고 먹을 수 있어요", general) == [Status.OK]


@pytest.mark.parametrize("sentence", [
    "우리 가족 장 건강을 위한 한국 영유아 유래 유산균 4종",  # 균을 얻은 곳
    "수익금의 일부를 국내외 아동 후원에 사용하며 '누구나 건강할 자격'을 지킵니다.",  # 기부 활동
])
def test_대상_이름이_섭취_대상이_아닌_뜻이면_그대로(sentence):
    assert statuses(sentence, DIET) == [Status.OK]


def test_권하지_않는다는_문장은_그대로():
    assert statuses("임신 및 수유 중에는 영양이 필수이므로 권장하지 않습니다.", DIET) == [Status.OK]


def test_먹되_지도하라는_주의사항은_섭취_제한이_아니다():
    product = DIET.model_copy(update={"cautions": ["어린이가 함부로 섭취하지 않도록 일일섭취량 방법을 지도할 것"]})
    assert statuses("어린이와 여성들도 쉽게 섭취할 수 있습니다.", product) == [Status.OK]


def test_조심하라는_주의사항이면_검토_필요():
    product = DIET.model_copy(update={"cautions": ["영유아, 어린이, 임산부와 수유부는 섭취에 주의"]})
    sentences, results = judge("임산부도 안심하고 드실 수 있어요", product)
    assert results[sentences[0].id].status is Status.REVIEW
    assert statuses("영·유아도 안심하고 드실 수 있어요", product) == [Status.VIOLATION]  # 영아는 건강기능식품이면 늘 위반


def judge_with(ad: str, status: Status, reason: str, product: Product = HF) -> dict[str, JudgeResult]:
    sentences = split_sentences(ad)
    results = {
        s.id: JudgeResult(sentence_ids=[s.id], text=s.text, status=status if i == 0 else Status.OK, reason=reason if i == 0 else "1차",
                          span=Span(start=s.start, end=s.end))
        for i, s in enumerate(sentences)
    }
    apply_page_rules(sentences, results, product, ad)
    return results[sentences[0].id]


RANK_NOTE = "** 구매율 1위: 2017-2025 ○○협회 소비자 실태 조사"


def test_각주에_조사_정보가_있으면_별표를_못_읽은_1위도_위반이_아니다():
    assert statuses(f"9년 연속 국내 1위!\n제품 소개입니다.\n원료 이야기입니다.\n{RANK_NOTE}")[0] is Status.OK


def test_각주에_조사_정보가_있으면_순위_검토_필요는_정상으로_바꾸고_각주를_보여_준다():
    result = judge_with(f"오메가3 1등** 브랜드\n{RANK_NOTE}", Status.REVIEW, "제3자 조사기관의 확인이 필요한 판매량 순위 표현입니다.")
    assert result.status is Status.OK and "구매율 1위" in result.reason


def test_1등급은_순위가_아니다():
    assert statuses("1등급 원료를 썼습니다.") == [Status.OK]


def test_인체시험_안내_문구는_해당한다고_써도_찾는다():
    ad = "EPA 및 DHA 함유 유지의 인체시험결과\n* 인체시험 결과가 모든 사람에게 해당하는 것은 아님"
    assert statuses(ad) == [Status.OK, Status.OK]


SCOPE_NOTE = "* 26년 4월 기준 ○○ 브랜드 내 제품에 한함"


def test_범위_각주가_있는_최상급은_위반이_아니라_검토_필요():
    result = judge_with(f"최고 순도* 오메가3\n{SCOPE_NOTE}", Status.VIOLATION, "근거 없이 '최고'라는 최상급 표현을 써서 과장 광고입니다.")
    assert result.status is Status.REVIEW and result.violation_type is None
    assert "브랜드 내 제품에 한함" in result.reason


def test_범위_각주가_없거나_질병_단어가_있는_최상급은_그대로():
    reason = "근거 없이 '최고'라는 최상급 표현을 써서 과장 광고입니다."
    assert judge_with("최고 순도* 오메가3\n* EPA 및 DHA 함유 유지", Status.VIOLATION, reason).status is Status.VIOLATION
    assert judge_with(f"당뇨에 최고* 효과\n{SCOPE_NOTE}", Status.VIOLATION, reason).status is Status.VIOLATION


def test_흡수율_검토_필요는_같은_이유로_묶고_페이지_출처를_알려_준다():
    ad = "체내 흡수율이 높은 rTG형 원료\n[출처 : Journal of Lipids, 2010. SCIE]"
    result = judge_with(ad, Status.REVIEW, "인정받은 기능성에 없는 '체내 흡수율이 높다'는 효과를 내비칩니다.")
    assert result.reason.startswith("흡수율 주장은") and "Journal of Lipids" in result.reason


def test_일반식품의_흡수_표현은_이유를_바꾸지_않는다():
    general = Product(type=ProductType.GENERAL_FOOD, names=["석류즙"])
    result = judge_with("체내 흡수에 용이한 석류즙", Status.REVIEW, "체내 흡수 표현으로 건강기능식품 오인 우려가 있습니다.", general)
    assert result.reason == "체내 흡수 표현으로 건강기능식품 오인 우려가 있습니다."


NOTICE = "* 동 질병정보는 제품과 직접적인 관련이 없음"


def test_질병정보_구획의_불안_주는_말투는_검토_필요():
    result = judge_with(f"혈관이 막히는 시간은 고작 9초, 방심하면 이미 늦습니다.\n{NOTICE}", Status.VIOLATION, "질병에 대한 공포심을 유발합니다.")
    assert result.status is Status.REVIEW and result.violation_type is None


@pytest.mark.parametrize("ad", [
    f"암은 사망 원인 1위입니다.\n{NOTICE}",  # 무거운 질병 이야기는 구획 안이어도 위반
    "혈관이 막히는 시간은 고작 9초, 방심하면 이미 늦습니다.",  # 안내 문구가 없는 페이지
])
def test_무거운_질병이나_안내_문구가_없으면_공포_위반은_그대로(ad):
    assert judge_with(ad, Status.VIOLATION, "질병에 대한 공포심을 유발합니다.").status is Status.VIOLATION


GENERAL = Product(type=ProductType.GENERAL_FOOD, names=["흑염소진액"])


@pytest.mark.parametrize("sentence", ["기력보충 필요한 중년 여성", "더워지면 기력이 없으셔서 챙겨 드세요", "피로회복에 좋은 차", "면역력 강화"])
def test_일반식품의_건강기능식품_기능성_표현은_정상으로_두지_않는다(sentence):
    assert statuses(sentence, GENERAL) == [Status.REVIEW]


@pytest.mark.parametrize("sentence, product", [
    ("기력보충 필요한 중년 여성", HF),  # 건강기능식품은 인정 기능성 판단에 맡긴다
    ("피로하지 않게 천천히 드세요", GENERAL),  # 기능성 주장이 아니다
    ("면역 세포 이야기", GENERAL),
])
def test_건강기능식품이거나_기능성_주장이_아니면_그대로(sentence, product):
    assert statuses(sentence, product) == [Status.OK]


def test_비교_대상을_밝힌_배수_비교는_검토_필요():
    ad = "3배 더 진한!\n단 한번으로 3배 더 진한 (자사상품 ○○ 진액 대비) 흑염소 진액"
    result = judge_with(ad, Status.VIOLATION, "객관적 근거 없이 비교 표현을 사용했습니다.", GENERAL)
    assert result.status is Status.REVIEW and "자사상품 ○○ 진액 대비" in result.reason


def test_비교_대상이_없는_배수_비교는_그대로_위반():
    result = judge_with("3배 더 진한!\n흑염소 진액", Status.VIOLATION, "객관적 근거 없이 비교 표현을 사용했습니다.", GENERAL)
    assert result.status is Status.VIOLATION
