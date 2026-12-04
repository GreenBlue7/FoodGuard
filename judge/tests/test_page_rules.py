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
