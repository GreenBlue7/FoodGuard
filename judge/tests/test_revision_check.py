"""수정안 다시 검사를 Gemini·DB 없이 확인한다."""

import re

import pytest

import app.pipeline as pipeline
from app.llm import LlmError
from app.llm_schema import LlmOutput, LlmVerdict, RewriteItem, RewriteOutput
from app.revision_check import check_revisions
from app.schemas import JudgeRequest, JudgeResult, Sentence, Span, Status
from app.splitter import split_sentences


# ---------------------------------------------------------------- 다시 검사 순서 (판정·다시 쓰기는 가짜 함수)


def judged(ad: str, revisions: dict[str, str]) -> tuple[list[Sentence], dict[str, JudgeResult]]:
    """문장마다 위반 결과를 만들고, revisions 에 있는 문장에는 그 수정안을 붙인다."""
    sentences = split_sentences(ad)
    results = {
        s.id: JudgeResult(sentence_ids=[s.id], text=s.text, status=Status.VIOLATION, reason=f"{s.text} 이유",
                          span=Span(start=s.start, end=s.end), revision=revisions.get(s.text))
        for s in sentences
    }
    return sentences, results


class FakeJudge:
    """'감기' 가 든 수정안은 통과하지 못한다. 물어본 수정안을 기록한다."""

    def __init__(self):
        self.asked: list[list[str]] = []

    def __call__(self, texts):
        self.asked.append(list(texts))
        return [(Status.VIOLATION, "질병 이름") if "감기" in t else (Status.OK, "") for t in texts]


def revisions_of(sentences, results):
    return [results[s.id].revision for s in sentences]


def test_통과한_수정안은_그대로_두고_같은_수정안은_한_번만_묻는다():
    sentences, results = judged("A 문장\nB 문장", {"A 문장": "좋은 수정안", "B 문장": "좋은 수정안"})
    judge = FakeJudge()
    stats = check_revisions(sentences, results, judge, rewrite=lambda asks: pytest.fail("다시 쓰지 않아야 함"))
    assert revisions_of(sentences, results) == ["좋은 수정안", "좋은 수정안"]
    assert judge.asked == [["좋은 수정안"]]
    assert (stats.asked, stats.passed_first, stats.dropped) == (2, 2, 0)


def test_같은_문장에는_처음_나온_수정안_하나만_쓴다():
    sentences, results = judged("탄수화물 CUT\n설명\n탄수화물 CUT", {})
    results["s1"] = results["s1"].model_copy(update={"revision": "첫 수정안"})
    results["s3"] = results["s3"].model_copy(update={"revision": "다른 수정안"})
    check_revisions(sentences, results, FakeJudge(), rewrite=lambda asks: {})
    assert revisions_of(sentences, results) == ["첫 수정안", None, "첫 수정안"]


def test_통과하지_못하면_이유를_알려_주고_다시_써서_통과한_것을_쓴다():
    sentences, results = judged("감기 걱정 끝", {"감기 걱정 끝": "감기 예방에 좋은 차"})
    seen = []

    def rewrite(asks):
        seen.extend(asks)
        return {asks[0].item_id: "따뜻하게 즐기는 차"}

    stats = check_revisions(sentences, results, FakeJudge(), rewrite)
    assert results["s1"].revision == "따뜻하게 즐기는 차"
    [ask] = seen
    assert (ask.original, ask.revision, ask.failed_reason) == ("감기 걱정 끝", "감기 예방에 좋은 차", "질병 이름")
    assert ask.original_reason == "감기 걱정 끝 이유"
    assert (stats.passed_first, stats.passed_rewrite, stats.dropped) == (0, 1, 0)


@pytest.mark.parametrize("answer", ["감기 없이 즐기는 차", "", None])
def test_다시_써도_통과하지_못하거나_답이_없으면_수정안을_뺀다(answer):
    sentences, results = judged("감기 걱정 끝", {"감기 걱정 끝": "감기 예방에 좋은 차"})
    stats = check_revisions(sentences, results, FakeJudge(), lambda asks: {} if answer is None else {asks[0].item_id: answer})
    assert results["s1"].revision is None
    assert stats.dropped == 1


def test_원래_문장과_같은_수정안은_고친_것이_아니라_뺀다():
    sentences, results = judged("체지방 감소", {"체지방 감소": "체지방  감소"})
    judge = FakeJudge()
    check_revisions(sentences, results, judge, rewrite=lambda asks: {})
    assert results["s1"].revision is None and judge.asked == []


@pytest.mark.parametrize("sentence, revision, expected", [
    ("02 체지방 DOWN", "02 체지방 관리", "체지방 관리"),
    ("임산부 맞춤 설계 비건 인증 2.", "맞춤 설계 비건 인증 2.", "맞춤 설계 비건 인증"),
    ("☑ 뼈가 약해지는 중년층", "☑ 칼슘 섭취가 필요한 분", "칼슘 섭취가 필요한 분"),
    ("1일 1회 2정으로 체중 감량", "1일 1회 2정으로 체지방 관리", "1일 1회 2정으로 체지방 관리"),
])
def test_수정안_앞뒤의_목록_번호와_글머리표를_뗀다(sentence, revision, expected):
    sentences, results = judged(sentence, {sentence: revision})
    judge = FakeJudge()
    check_revisions(sentences, results, judge, rewrite=lambda asks: pytest.fail("다시 쓰지 않아야 함"))
    assert results["s1"].revision == expected
    assert judge.asked == [[expected]]


# ---------------------------------------------------------------- 판정 흐름에 붙였을 때 (Gemini 가짜)


PRODUCT = {"type": "HEALTH_FUNCTIONAL", "names": ["홍삼정"], "approved_functions": ["면역력 증진"]}


def _lines(prompt: str) -> list[tuple[str, str]]:
    return re.findall(r"^\[(s\d+)\] (.*)$", prompt.split("# 검토할 문장")[-1], flags=re.M)


@pytest.fixture
def fake(monkeypatch):
    """1차 판정: '걱정 끝' 이 든 문장은 위반 (수정안에도 '걱정 끝' 을 남긴 채로), 나머지는 정상. 확인 단계는 답하지 않는다.

    질병 이름이 든 수정안은 1차 검증(verifier)이 이미 버리므로, 단어 검사로는 못 거르는 표현으로 시험한다.
    """
    calls = {"judged": [], "rewrites": []}

    def generate_json(prompt, schema, model=None):
        if schema is LlmOutput:
            lines = _lines(prompt)
            calls["judged"].append([text for _, text in lines])
            return LlmOutput(verdicts=[
                LlmVerdict(sentence_id=i, status="VIOLATION", step="EXAGGERATION", reason="효과를 단정하는 표현",
                           problem_text="걱정 끝", revision="환절기 걱정 끝 홍삼")
                if "걱정 끝" in text else
                LlmVerdict(sentence_id=i, status="OK", step="NONE", reason="정상", problem_text="", revision="")
                for i, text in lines
            ])
        if schema is RewriteOutput:
            calls["rewrites"].append(prompt)
            ids = re.findall(r"^\[(r\d+)\]", prompt, flags=re.M)
            return RewriteOutput(items=[RewriteItem(item_id=i, revision="환절기에도 든든한 홍삼") for i in ids])
        return schema(items=[])

    monkeypatch.setattr(pipeline, "generate_json", generate_json)
    monkeypatch.setattr("app.fact_check.generate_json", generate_json)
    monkeypatch.setattr(pipeline, "search_cases", lambda texts: [[] for _ in texts])
    monkeypatch.setattr(pipeline, "kb_version", lambda: "2025-11-06")
    monkeypatch.setattr(pipeline, "REVISION_CHECK", True)
    monkeypatch.setattr(pipeline, "INPUT_CHECK", False)
    return calls


def run(ad="홍삼으로 면역력 증진에 도움을 줄 수 있습니다.\n환절기 감기 걱정 끝!"):
    return pipeline.run_judge(JudgeRequest(request_id="t", mode="C", product=PRODUCT, ad_text=ad))


def test_다시_검사에서_걸린_수정안을_다시_써서_내보낸다(fake):
    response = run()
    violation = next(r for r in response.results if r.status is Status.VIOLATION)
    assert violation.revision == "환절기에도 든든한 홍삼"
    # 원래 광고 → 처음 수정안 → 다시 쓴 수정안 순서로 판정했다
    assert fake["judged"][1] == ["환절기 걱정 끝 홍삼"]
    assert fake["judged"][2] == ["환절기에도 든든한 홍삼"]
    # 다시 쓸 때 원래 문장과 걸린 이유를 함께 보낸다
    [prompt] = fake["rewrites"]
    assert "환절기 감기 걱정 끝!" in prompt and "효과를 단정하는 표현" in prompt and "면역력 증진" in prompt


def test_원래_문장의_판정은_바뀌지_않는다(fake, monkeypatch):
    with_check = run()
    monkeypatch.setattr(pipeline, "REVISION_CHECK", False)
    without = run()
    strip = lambda response: [r.model_dump(exclude={"revision"}) for r in response.results]  # noqa: E731
    assert strip(with_check) == strip(without)


def test_수정안_다시_검사가_실패하면_수정안만_빼고_판정은_돌려준다(fake, monkeypatch):
    real = pipeline._judge_revisions

    def broken(texts, request):
        raise LlmError("가짜 실패")

    monkeypatch.setattr(pipeline, "_judge_revisions", broken)
    response = run()
    assert [r.status for r in response.results] == [Status.OK, Status.VIOLATION]
    assert all(r.revision is None for r in response.results)
    assert real is not broken


def test_문제_구간_밖_내용을_지우면_남기라고_다시_쓰게_한다():
    ad = "탄수화물 CUT 건강기능식품 900mg x 112정"
    sentences, results = judged(ad, {ad: "탄수화물 섭취 관리"})
    results["s1"] = results["s1"].model_copy(update={"span": Span(start=0, end=len("탄수화물 CUT"))})
    seen = []

    def rewrite(asks):
        seen.extend(asks)
        return {asks[0].item_id: "탄수화물 섭취 관리 건강기능식품 900mg x 112정"}

    stats = check_revisions(sentences, results, FakeJudge(), rewrite)
    assert results["s1"].revision == "탄수화물 섭취 관리 건강기능식품 900mg x 112정"
    assert "건강기능식품 900mg x 112정" in seen[0].failed_reason
    assert stats.passed_rewrite == 1


def test_내용만_지운_수정안은_다시_쓴_것이_안_되면_처음_것을_쓴다():
    ad = "하루 2알로 지방타파!"
    sentences, results = judged(ad, {ad: "체지방 감소에 도움"})
    results["s1"] = results["s1"].model_copy(update={"span": Span(start=7, end=11)})  # "지방타파"
    stats = check_revisions(sentences, results, FakeJudge(), lambda asks: {asks[0].item_id: "하루 2알로 감기 예방"})
    assert results["s1"].revision == "체지방 감소에 도움"
    assert (stats.kept_first, stats.dropped) == (1, 0)


def test_짧은_조각은_지워져도_따지지_않는다():
    ad = "인체시험 결과 체중감소를 확인!"
    sentences, results = judged(ad, {ad: "인체시험 결과 체지방 감소 확인"})
    results["s1"] = results["s1"].model_copy(update={"span": Span(start=8, end=12)})  # "체중감소", 뒤는 "를 확인!"
    stats = check_revisions(sentences, results, FakeJudge(), rewrite=lambda asks: pytest.fail("다시 쓰지 않아야 함"))
    assert stats.passed_first == 1


def test_같은_말을_되풀이한_수정안은_다시_쓰게_하고_다시_써도_되풀이하면_뺀다():
    ad = "체지방DOWN 슬림핏 UP"
    sentences, results = judged(ad, {ad: "체지방 감소 체지방 관리"})
    seen = []

    def rewrite(asks):
        seen.extend(asks)
        return {asks[0].item_id: "체지방 관리 체지방 케어"}

    stats = check_revisions(sentences, results, FakeJudge(), rewrite)
    assert "체지방" in seen[0].failed_reason
    assert results["s1"].revision is None and stats.dropped == 1


def test_원래_문장에도_있던_되풀이는_따지지_않는다():
    ad = "볼록 볼록 체지방 집중공략"
    sentences, results = judged(ad, {ad: "볼록 볼록 체지방 관리"})
    stats = check_revisions(sentences, results, FakeJudge(), rewrite=lambda asks: pytest.fail("다시 쓰지 않아야 함"))
    assert stats.passed_first == 1


def test_제품명만_남긴_수정안은_다시_쓰게_하고_다시_써도_제품명뿐이면_뺀다():
    sentences, results = judged("관절 건강까지", {"관절 건강까지": "#추출물 분말"})
    seen = []

    def rewrite(asks):
        seen.extend(asks)
        return {asks[0].item_id: "추출물분말"}

    stats = check_revisions(sentences, results, FakeJudge(), rewrite, product_names=["추출물분말"])
    assert "제품명만" in seen[0].failed_reason
    assert results["s1"].revision is None and stats.dropped == 1


def test_제품명만_남긴_수정안을_다시_써서_원료를_살리면_쓴다():
    sentences, results = judged("#관절건강", {"#관절건강": "올인원 콘드로이친"})
    stats = check_revisions(sentences, results, FakeJudge(), lambda asks: {asks[0].item_id: "#보스웰리아 #커큐민"},
                            product_names=["올인원 콘드로이친"])
    assert results["s1"].revision == "#보스웰리아 #커큐민" and stats.passed_rewrite == 1


class ReviewJudge(FakeJudge):
    """'수험생' 이 든 수정안은 검토 필요, '감기' 는 위반."""

    def __call__(self, texts):
        self.asked.append(list(texts))
        return [(Status.REVIEW, "검토 필요") if "수험생" in t else (Status.VIOLATION, "질병 이름") if "감기" in t
                else (Status.OK, "") for t in texts]


def test_검토_필요만_나온_수정안은_다시_쓰게_하고_다시_쓴_것이_안_되면_처음_것을_쓴다():
    sentences, results = judged("수험생 집중력 영양제", {"수험생 집중력 영양제": "수험생을 위한 간식"})
    stats = check_revisions(sentences, results, ReviewJudge(), lambda asks: {asks[0].item_id: "감기 걱정 없는 간식"})
    assert results["s1"].revision == "수험생을 위한 간식"
    assert (stats.kept_first, stats.dropped) == (1, 0)


def test_검토_필요만_나온_수정안도_다시_쓴_것이_통과하면_다시_쓴_것을_쓴다():
    sentences, results = judged("수험생 집중력 영양제", {"수험생 집중력 영양제": "수험생을 위한 간식"})
    stats = check_revisions(sentences, results, ReviewJudge(), lambda asks: {asks[0].item_id: "공부할 때 즐기는 간식"})
    assert results["s1"].revision == "공부할 때 즐기는 간식" and stats.passed_rewrite == 1
