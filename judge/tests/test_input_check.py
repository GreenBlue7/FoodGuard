"""입력 점검(식품 광고인지, 고른 제품의 광고인지)을 Gemini·DB 없이 확인한다."""

import re

import pytest

import app.pipeline as pipeline
from app.input_check import NOT_FOOD_REASON, apply_input_check, build_prompt
from app.llm import LlmError
from app.llm_schema import InputCheckOutput, LlmOutput, LlmVerdict, ProductMatch
from app.schemas import JudgeRequest, JudgeResult, Product, ProductType, Span, Status
from app.splitter import split_sentences

GINSENG = Product(
    type=ProductType.HEALTH_FUNCTIONAL,
    names=["에브리타임 밸런스"],
    approved_functions=["면역력 증진에 도움을 줄 수 있음"],
    ingredients=["홍삼농축액"],
)
GOAT_AD = "공앤진 흑염소진액으로 하루를 시작하세요.\n국내산 흑염소 92% 함유\n누린내 없이 순한 맛으로 드세요"


def check(food=True, match=ProductMatch.YES, ad_product="", evidence=()):
    return InputCheckOutput(is_food_ad=food, product_match=match, ad_product=ad_product, evidence=list(evidence), reason="이유")


def judged(ad: str, status=Status.OK):
    sentences = split_sentences(ad)
    results = {
        s.id: JudgeResult(sentence_ids=[s.id], text=s.text, status=status, reason="정상", span=Span(start=s.start, end=s.end))
        for s in sentences
    }
    return sentences, results


# ---------------------------------------------------------------- 결과 반영


def test_다른_제품이면_근거_문장을_검토_필요로_둔다():
    sentences, results = judged(GOAT_AD)
    applied = apply_input_check(
        sentences, results, check(match=ProductMatch.NO, ad_product="흑염소 진액", evidence=["국내산 흑염소 92% 함유"]), GINSENG
    )
    assert applied == "MISMATCH"
    marked = [results[s.id] for s in sentences if results[s.id].status is Status.REVIEW]
    assert [r.text for r in marked] == ["국내산 흑염소 92% 함유"]
    assert "에브리타임 밸런스" in marked[0].reason and "흑염소 진액" in marked[0].reason
    assert marked[0].violation_type is None
    # 나머지 문장은 그대로
    assert sum(r.status is Status.OK for r in results.values()) == len(sentences) - 1


def test_근거_문장을_못_찾으면_광고_제품을_말한_첫_문장에_알린다():
    sentences, results = judged(GOAT_AD)
    apply_input_check(sentences, results, check(match=ProductMatch.NO, ad_product="흑염소", evidence=["없는 문장입니다"]), GINSENG)
    assert results[sentences[0].id].status is Status.REVIEW
    assert sum(r.status is Status.REVIEW for r in results.values()) == 1


def test_이미_걸린_문장에는_이유만_덧붙인다():
    sentences, results = judged(GOAT_AD, status=Status.VIOLATION)
    apply_input_check(sentences, results, check(match=ProductMatch.NO, ad_product="흑염소", evidence=[sentences[1].text]), GINSENG)
    result = results[sentences[1].id]
    assert result.status is Status.VIOLATION
    assert result.reason.startswith("정상 참고: 선택한 제품")


def test_같은_제품이거나_알_수_없으면_바꾸지_않는다():
    for match in (ProductMatch.YES, ProductMatch.UNKNOWN):
        sentences, results = judged(GOAT_AD)
        before = dict(results)
        assert apply_input_check(sentences, results, check(match=match), GINSENG) is None
        assert results == before


def test_제품을_고르지_않았으면_다른_제품이라는_답을_쓰지_않는다():
    sentences, results = judged(GOAT_AD)
    unknown = Product(type=ProductType.UNKNOWN)
    assert apply_input_check(sentences, results, check(match=ProductMatch.NO, evidence=[GOAT_AD]), unknown) is None
    assert all(r.status is Status.OK for r in results.values())


def test_식품_광고가_아니면_모든_문장을_보류로_둔다():
    sentences, results = judged("이번 주말 강남 아파트 분양 상담 예약하세요\n역세권 대단지 프리미엄")
    results[sentences[1].id] = results[sentences[1].id].model_copy(update={"status": Status.REVIEW, "revision": "고친 문장"})
    assert apply_input_check(sentences, results, check(food=False), Product(type=ProductType.UNKNOWN)) == "NOT_FOOD"
    for s in sentences:
        assert results[s.id].status is Status.HOLD
        assert results[s.id].reason == NOT_FOOD_REASON
        assert results[s.id].revision is None


def test_위반이_있으면_식품_광고가_아니라는_답을_쓰지_않는다():
    sentences, results = judged(GOAT_AD)
    results[sentences[0].id] = results[sentences[0].id].model_copy(update={"status": Status.VIOLATION})
    assert apply_input_check(sentences, results, check(food=False), GINSENG) is None
    assert results[sentences[1].id].status is Status.OK


def test_프롬프트에_고른_제품과_광고가_들어간다():
    prompt = build_prompt("{{PRODUCT}}\n---\n{{AD_TEXT}}", GINSENG, GOAT_AD)
    assert "에브리타임 밸런스" in prompt and "홍삼농축액" in prompt and "흑염소" in prompt
    assert "고른 제품 없음" in build_prompt("{{PRODUCT}}", Product(type=ProductType.UNKNOWN), GOAT_AD)


# ---------------------------------------------------------------- 판정 과정에 넣었을 때


@pytest.fixture
def fake(monkeypatch):
    answer = {"check": check()}

    def generate_json(prompt, schema, model=None):
        if schema is InputCheckOutput:
            if isinstance(answer["check"], Exception):
                raise answer["check"]
            return answer["check"]
        if schema is LlmOutput:
            ids = re.findall(r"^\[(s\d+)\]", prompt, flags=re.M)
            return LlmOutput(verdicts=[
                LlmVerdict(sentence_id=i, status="OK", step="NONE", reason="정상", problem_text="", revision="") for i in ids
            ])
        return schema(items=[])

    monkeypatch.setattr(pipeline, "generate_json", generate_json)
    monkeypatch.setattr("app.fact_check.generate_json", generate_json)
    monkeypatch.setattr(pipeline, "search_cases", lambda texts: [[] for _ in texts])
    monkeypatch.setattr(pipeline, "kb_version", lambda: "2025-11-06")
    monkeypatch.setattr(pipeline, "REVISION_CHECK", False)
    monkeypatch.setattr(pipeline, "INPUT_CHECK", True)
    return answer


def run(product=GINSENG, ad=GOAT_AD, mode="C"):
    return pipeline.run_judge(JudgeRequest(request_id="t", mode=mode, product=product, ad_text=ad))


def test_판정에서_다른_제품_광고를_알린다(fake):
    fake["check"] = check(match=ProductMatch.NO, ad_product="흑염소 진액", evidence=["국내산 흑염소 92% 함유"])
    response = run()
    statuses = {r.text: r.status for r in response.results}
    assert statuses["국내산 흑염소 92% 함유"] is Status.REVIEW
    assert statuses["누린내 없이 순한 맛으로 드세요"] is Status.OK


def test_판정에서_식품이_아닌_광고는_보류로_돌려준다(fake):
    fake["check"] = check(food=False)
    response = run(product=None, ad="주름 개선 기능성 화장품 세일\n피부 탄력을 되찾아 드립니다")
    assert {r.status for r in response.results} == {Status.HOLD}


@pytest.mark.parametrize("error", [LlmError("시간 초과"), RuntimeError("처음 보는 오류")])
def test_입력_점검이_실패해도_판정_결과는_돌려준다(fake, error):
    fake["check"] = error
    response = run()
    assert {r.status for r in response.results} == {Status.OK}


def test_제품_정보를_쓰지_않는_방식에서는_점검하지_않는다(fake):
    fake["check"] = check(food=False)
    response = run(mode="A")
    assert Status.HOLD not in {r.status for r in response.results}
