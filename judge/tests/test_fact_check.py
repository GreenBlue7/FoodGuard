"""사실 대조: 정상 다시 보기가 사실 주장으로 올린 문장을 등록 정보와 맞춰 보는지 (AI 는 가짜로 바꿔 끼운다)."""

import app.fact_check as fact_check
from app.llm_schema import FactItem, FactOutput, FactVerdict
from app.schemas import JudgeResult, Product, ProductType, Sentence, Span, Status

PRODUCT = Product(
    type=ProductType.HEALTH_FUNCTIONAL, names=["콜라겐"], ingredients=["피쉬콜라겐펩타이드"], other_ingredients=["정제수"]
)
RAISED_REASON = "근거 자료로 확인해야 하는 사실 주장이라 확인이 필요합니다. 국내 최초 주장입니다."


def _run(monkeypatch, text: str, verdict: FactVerdict, evidence: str):
    sentence = Sentence(id="s1", text=text, start=0, end=len(text))
    results = {"s1": JudgeResult(sentence_ids=["s1"], text=text, status=Status.REVIEW, reason=RAISED_REASON,
                                 span=Span(start=0, end=len(text)))}
    answer = FactOutput(items=[FactItem(sentence_id="s1", verdict=verdict, claim=text, evidence=evidence, reason="대조한 이유")])
    monkeypatch.setattr(fact_check, "generate_json", lambda *args, **kwargs: answer)
    fact_check.check_facts([sentence], results, PRODUCT, "원재료: 피쉬콜라겐펩타이드, 정제수", raised={"s1"})
    return results["s1"]


def test_올린_사실_주장이_등록_정보와_맞으면_정상으로_되돌린다(monkeypatch):
    result = _run(monkeypatch, "피쉬콜라겐펩타이드를 담았습니다", FactVerdict.CONSISTENT, "피쉬콜라겐펩타이드")
    assert result.status is Status.OK
    assert result.reason.startswith("등록 정보·표시사항과 맞습니다.")


def test_맞춰_볼_근거가_없으면_검토_필요로_두고_이유를_분명히_쓴다(monkeypatch):
    result = _run(monkeypatch, "국내 최초 모발 기능성 인정 원료", FactVerdict.UNVERIFIED, "")
    assert result.status is Status.REVIEW
    assert result.reason.startswith("등록 정보와 페이지 표시사항으로는 확인할 수 없는 사실 주장입니다.")


def test_근거를_지어내면_맞다고_보지_않는다(monkeypatch):
    result = _run(monkeypatch, "피쉬콜라겐펩타이드를 담았습니다", FactVerdict.CONSISTENT, "등록 정보에 없는 글")
    assert result.status is Status.REVIEW


def test_숫자가_많은_주장도_올린_것이면_대조한다(monkeypatch):
    result = _run(monkeypatch, "피쉬콜라겐펩타이드 100% (3270mg)", FactVerdict.UNVERIFIED, "")
    assert result.reason.startswith("등록 정보와 페이지 표시사항으로는 확인할 수 없는 사실 주장입니다.")
