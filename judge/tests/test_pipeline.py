"""판정 흐름 전체를 Gemini 와 DB 없이 확인한다 (둘 다 가짜로 바꿔 끼운다)."""

import re
from datetime import date

import pytest

import app.pipeline as pipeline
from app.laws import article
from app.llm_schema import ConfirmItem, ConfirmOutput, Downgrade, LlmOutput, LlmVerdict, Recheck, RecheckItem, RecheckOutput
from app.retriever import CaseHit
from app.schemas import JudgeRequest, JudgeResult, Product, Span, Status

AD = "홍삼으로 면역력 증진에 도움을 줄 수 있습니다.\n환절기 감기 걱정 끝!\n본 제품은 질병의 예방 및 치료를 위한 의약품이 아닙니다."
HEALTH_FOOD_CASE = CaseHit(
    "mfds-1-01", "면역력 증진", "건강기능식품 오인·혼동", "제8조 제1항 제3호", "일반식품",
    date(2024, 5, 29), "보도자료", "https://example.com/1", 0.68,
)
DISEASE_CASE = CaseHit(
    "mfds-2-01", "감기예방", "질병 예방·치료 효능", "제8조 제1항 제1호", "일반식품",
    date(2025, 6, 9), "보도자료", "https://example.com/2", 0.65,
)
HF_PRODUCT = {"type": "HEALTH_FUNCTIONAL", "names": ["홍삼정"], "approved_functions": ["면역력 증진"]}
GENERAL_PRODUCT = {"type": "GENERAL_FOOD", "names": ["홍삼차"]}


def verdict(sentence_id: str, **fields) -> LlmVerdict:
    base = {"status": "OK", "step": "NONE", "reason": "이유", "problem_text": "", "revision": ""}
    return LlmVerdict(sentence_id=sentence_id, **{**base, **fields})


@pytest.fixture
def fake(monkeypatch):
    """Gemini 와 사례 검색을 가짜로 바꾸고, 호출 내용을 기록한다."""
    calls = {"prompts": [], "searches": []}
    answers: list[LlmVerdict] = []

    def generate_json(prompt, schema, model=None):
        calls["prompts"].append(prompt)
        if schema is LlmOutput:
            return LlmOutput(verdicts=list(answers))
        # 위반 확인·재확인·사실 대조 단계: 답이 없으면 1차 판정을 그대로 둔다
        return schema(items=[])

    def search_cases(texts):
        calls["searches"].append(texts)
        return [[HEALTH_FOOD_CASE] if "면역력" in t else [DISEASE_CASE] if "감기" in t else [] for t in texts]

    monkeypatch.setattr(pipeline, "generate_json", generate_json)
    monkeypatch.setattr(pipeline, "search_cases", search_cases)
    monkeypatch.setattr(pipeline, "kb_version", lambda: "2025-11-06")
    monkeypatch.setattr(pipeline, "REVISION_CHECK", False)  # 수정안 다시 검사는 test_revision_check.py 에서 본다
    monkeypatch.setattr(pipeline, "INPUT_CHECK", False)  # 입력 점검은 test_input_check.py 에서 본다
    calls["answers"] = answers
    return calls


def run(mode: str, product: dict | None = None, ad: str = AD):
    return pipeline.run_judge(JudgeRequest(request_id="t", mode=mode, product=product, ad_text=ad))


def test_의무_문구만_있는_문장은_Gemini_에_보내지_않는다(fake):
    response = run("A")
    assert "의약품이 아닙니다" not in fake["prompts"][0].split("# 검토할 문장")[1]
    assert (response.results[2].status, response.results[2].reason) == (Status.OK, "법정 의무 문구입니다.")


def test_문구_전체가_의무_문구면_Gemini_를_호출하지_않는다(fake):
    response = run("C", HF_PRODUCT, ad="본 제품은 질병의 예방 및 치료를 위한 의약품이 아닙니다.")
    assert fake["prompts"] == []
    assert [r.status for r in response.results] == [Status.OK]


def test_답이_빠진_문장은_검토_필요로_채운다(fake):
    fake["answers"].append(verdict("s1"))
    response = run("A")
    assert len(response.results) == len(response.sentences) == 3
    assert response.results[1].status is Status.REVIEW


def test_mode_A_는_사례를_찾지_않고_제품_정보를_쓰지_않는다(fake):
    response = run("A", HF_PRODUCT)
    assert fake["searches"] == []
    assert "이 제품의 정보" not in fake["prompts"][0]
    assert "# 참고 사례" not in fake["prompts"][0]
    assert response.kb_version == "none"


def test_mode_B_는_사례를_붙이고_제품_정보는_쓰지_않는다(fake):
    fake["answers"].append(verdict("s2", status="VIOLATION", step="DISEASE", evidence_ids=["mfds-2-01", "mfds-9-99"]))
    response = run("B", HF_PRODUCT)
    prompt = fake["prompts"][0]
    assert "(mfds-2-01) '감기예방'" in prompt and "# 참고 사례" in prompt
    assert "이 제품의 정보" not in prompt and "적용:" not in prompt.split("# 검토할 문장")[1]
    evidence = response.results[1].evidence
    assert [(e.id, e.url) for e in evidence] == [("mfds-2-01", "https://example.com/2")]
    assert response.kb_version == "2025-11-06"


def test_mode_C_건강기능식품은_인정_기능성과_사례_적용_여부를_쓴다(fake):
    fake["answers"].append(verdict("s1", matched_function="면역력 증진", evidence_ids=["mfds-1-01"]))
    response = run("C", HF_PRODUCT)
    prompt = fake["prompts"][0]
    assert "- 제품 종류: 건강기능식품" in prompt and "- 인정받은 기능성: 면역력 증진" in prompt
    assert "적용: 이 제품(건강기능식품)에는 적용되지 않음" in prompt
    result = response.results[0]
    assert result.status is Status.OK and result.evidence == []
    assert result.reason.endswith("(인정받은 기능성: 면역력 증진)")


def test_mode_C_일반식품은_건기식_오인으로_제3호가_붙는다(fake):
    fake["answers"].append(
        verdict("s1", status="VIOLATION", step="HEALTH_FOOD_CONFUSION", problem_text="면역력 증진에 도움",
                revision="홍삼의 깊은 맛", evidence_ids=["mfds-1-01"])
    )
    result = run("C", GENERAL_PRODUCT).results[0]
    assert (result.status, result.violation_type) == (Status.VIOLATION, article(3))
    assert [e.id for e in result.evidence] == ["mfds-1-01"]
    assert AD[result.span.start : result.span.end] == "면역력 증진에 도움"


def test_mode_C_제품_정보가_없으면_판단_보류를_허용한다(fake):
    fake["answers"].extend(
        [
            verdict("s1", status="HOLD", revision="쓰면 안 되는 수정안", evidence_ids=["mfds-1-01"]),
            verdict("s2", status="VIOLATION", step="DISEASE"),
        ]
    )
    response = run("C")
    assert "- 제품 종류: 알 수 없음" in fake["prompts"][0]
    hold = response.results[0]
    assert (hold.status, hold.revision, hold.evidence) == (Status.HOLD, None, [])
    assert "제품 종류를 확인" in hold.reason
    assert response.results[1].status is Status.VIOLATION


def test_사전_태그는_프롬프트에_넣지_않는다(fake):
    for mode, product in [("A", None), ("B", None), ("C", HF_PRODUCT)]:
        run(mode, product, ad="100% 국내산 원료만 사용했습니다.\n보장균수 100억 CFU.\n환절기 감기 걱정 끝!")
    assert all("주의 단어" not in prompt for prompt in fake["prompts"])


def test_문장이_많으면_나눠서_보내고_결과는_원래_순서로_합친다(fake, monkeypatch):
    def answer_what_was_asked(prompt, schema):
        fake["prompts"].append(prompt)
        ids = re.findall(r"^\[(s\d+)\]", prompt.split("# 검토할 문장")[1], flags=re.M)
        # 묻지 않은 문장(s1)에 대한 답을 끼워 넣어도 섞이지 않아야 한다
        extra = [verdict("s1", status="VIOLATION", step="DISEASE")]
        return LlmOutput(verdicts=[verdict(i, reason=f"{i} 의 이유") for i in ids] + extra)

    monkeypatch.setattr(pipeline, "generate_json", answer_what_was_asked)
    count = pipeline.BATCH_SIZE * 2 + 5
    response = run("A", ad="\n".join(f"{n}번째 문장입니다" for n in range(1, count + 1)))
    assert len(fake["prompts"]) == 3
    asked = [len(re.findall(r"^\[s\d+\]", p.split("# 검토할 문장")[1], flags=re.M)) for p in fake["prompts"]]
    # 묶음을 동시에 보내므로 불리는 순서는 매번 다를 수 있다. 결과는 아래처럼 원래 순서로 합쳐진다
    assert sorted(asked) == [5, pipeline.BATCH_SIZE, pipeline.BATCH_SIZE]
    assert [r.reason for r in response.results] == [f"s{n} 의 이유" for n in range(1, count + 1)]
    assert all(r.status is Status.OK for r in response.results)

def test_프롬프트에_자리표시가_남지_않는다(fake):
    for mode, product in [("A", None), ("B", None), ("C", HF_PRODUCT), ("C", None)]:
        run(mode, product)
    assert all("{{" not in prompt for prompt in fake["prompts"])


def test_위반을_낮출_때_이유는_사용자에게_보여_줄_문장만_남긴다():
    first = JudgeResult(sentence_ids=["s1"], text="인체시험으로 체지방 감소 확인", status=Status.VIOLATION,
                        violation_type="제8조 제1항 제4호", reason="효과를 단정하는 표현입니다.", span=Span(start=0, end=5))
    results = {"s1": first}
    answer = ConfirmItem(sentence_id="s1", decision=Downgrade.TRIAL, reason="시험 결과를 옮긴 문장입니다.")
    pipeline._apply_confirm(results, {"s1"}, [ConfirmOutput(items=[answer])], Product(**HF_PRODUCT))
    lowered = results["s1"]
    assert (lowered.status, lowered.violation_type) == (Status.REVIEW, None)
    assert lowered.reason == (
        "효과를 단정하는 표현입니다. 다만 인체적용시험 결과라 위반으로 단정하지 않았습니다. "
        "시험 결과를 옮긴 문장입니다. 직접 확인해 주세요."
    )


def test_낮춘_이유의_조사는_받침에_맞춘다():
    assert pipeline._ira("후기") == "후기라"
    assert pipeline._ira("문장") == "문장이라"


def _violation(text: str) -> dict[str, JudgeResult]:
    return {"s1": JudgeResult(sentence_ids=["s1"], text=text, status=Status.VIOLATION, violation_type="제8조 제1항 제4호",
                              reason="과장 표현입니다.", revision="고친 문장", span=Span(start=0, end=2))}


def _confirm(results, product, *decisions, notice=False):
    outputs = [ConfirmOutput(items=[ConfirmItem(sentence_id="s1", decision=d, reason="확인한 이유입니다.")]) for d in decisions]
    pipeline._apply_confirm(results, {"s1"}, outputs, Product(**product), notice)
    return results["s1"]


def test_여러_번_물어_모두_문제없는_이유면_정상으로_둔다():
    result = _confirm(_violation("원재료 본연의 힘"), HF_PRODUCT, Downgrade.QUALITY_SERVICE, Downgrade.NO_BODY_EFFECT)
    assert (result.status, result.violation_type, result.revision) == (Status.OK, None, None)
    assert result.reason == "품질·원료 자랑이나 서비스 안내라 문제가 되지 않습니다. 확인한 이유입니다."


@pytest.mark.parametrize("decisions", [
    (Downgrade.QUALITY_SERVICE, Downgrade.KEEP),  # 한 번은 위반이라고 함
    (Downgrade.PARAPHRASE, Downgrade.TRIAL),  # 시험 결과는 사람이 본다
])
def test_답이_갈리거나_사람이_볼_이유면_검토_필요(decisions):
    assert _confirm(_violation("체지방 감소 확인"), HF_PRODUCT, *decisions).status is Status.REVIEW


def test_일반식품의_건강기능식품_인증_자랑은_정상으로_두지_않는다():
    result = _confirm(_violation("GMP 우수건강기능식품제조기준 인증 시설"), GENERAL_PRODUCT,
                      Downgrade.QUALITY_SERVICE, Downgrade.QUALITY_SERVICE)
    assert result.status is Status.REVIEW


def test_일반식품의_기력_피로_표현은_몸_효과가_없다고_해도_정상으로_풀지_않는다():
    result = _confirm(_violation("엄마 기력이 약해지셔서 걱정이었는데 광고 보고 구매했어요"), GENERAL_PRODUCT,
                      Downgrade.NO_BODY_EFFECT, Downgrade.NO_BODY_EFFECT)
    assert result.status is Status.REVIEW


def test_기력_면역_같은_말은_정상_다시_보기_대상이다():
    assert pipeline._RISK.search("기력보충 필요한 중년 여성")
    assert pipeline._RISK.search("면역력이 걱정되는 분")


def test_질병정보_안내_문구가_있으면_건강정보는_정상():
    decisions = (Downgrade.HEALTH_INFO, Downgrade.HEALTH_INFO)
    assert _confirm(_violation("우울증 및 불안증"), HF_PRODUCT, *decisions, notice=True).status is Status.OK
    assert _confirm(_violation("우울증 및 불안증"), HF_PRODUCT, *decisions).status is Status.REVIEW


def _recheck(text, product, decision, notice=False):
    results = {"s1": JudgeResult(sentence_ids=["s1"], text=text, status=Status.OK, reason="정상", span=Span(start=0, end=2))}
    output = RecheckOutput(items=[RecheckItem(sentence_id="s1", decision=decision, reason="다시 본 이유")])
    pipeline._apply_recheck(results, {"s1"}, [output], Product(**product), notice)
    return results["s1"].status


def test_등록_정보가_없으면_원료_사실은_올리지_않는다():
    assert _recheck("국내산 홍삼 100%로 만들었습니다", GENERAL_PRODUCT, Recheck.FACT_CLAIM) is Status.OK
    assert _recheck("누적 판매 100만 병 돌파", GENERAL_PRODUCT, Recheck.FACT_CLAIM) is Status.REVIEW
    registered = {**HF_PRODUCT, "ingredients": ["홍삼농축액"], "other_ingredients": ["정제수"]}
    assert _recheck("국내산 홍삼 100%로 만들었습니다", registered, Recheck.FACT_CLAIM) is Status.REVIEW


def test_질병정보_안내_문구가_있으면_질병정보는_올리지_않는다():
    assert _recheck("심장질환 환자가 해마다 늘고 있습니다", HF_PRODUCT, Recheck.DISEASE_INFO, notice=True) is Status.OK
    assert _recheck("심장질환 환자가 해마다 늘고 있습니다", HF_PRODUCT, Recheck.DISEASE_INFO) is Status.REVIEW


@pytest.mark.parametrize("text", ["이 시대 슈퍼푸드", "변비 걱정 없는 원료 자랑"])
def test_공식_기준에_나온_표현이나_질병_단어는_정상으로_두지_않는다(text):
    result = _confirm(_violation(text), GENERAL_PRODUCT, Downgrade.NO_BODY_EFFECT, Downgrade.QUALITY_SERVICE)
    assert result.status is Status.REVIEW


def test_짧은_조각에는_앞뒤_문장을_붙여_1차에_보낸다(fake):
    run("C", HF_PRODUCT, ad="맛은 새콤달콤한 사과맛입니다\nZERO!\n당류, 지방, 착색료, 보존료")
    first = fake["prompts"][0].split("# 검토할 문장")[1]
    assert "[s2] ZERO!\n  짧은 조각이라 함께 읽을 앞뒤 문장: 앞: 맛은 새콤달콤한 사과맛입니다 / 뒤: 당류, 지방, 착색료, 보존료" in first
    assert first.count("짧은 조각이라") == 1  # 긴 문장에는 붙이지 않는다


def test_한글_조각은_혼자서_뜻이_있어_앞뒤를_붙이지_않는다():
    texts = ["제품 구성", "지흡*효과", "100%", "홍삼진고"]
    sentences = [pipeline.Sentence(id=f"s{i}", text=t, start=0, end=len(t)) for i, t in enumerate(texts)]
    assert set(pipeline._fragment_context(sentences)) == {"s2"}
