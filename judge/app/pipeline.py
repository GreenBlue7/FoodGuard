"""
판정 파이프라인을 실제로 지휘함.

판정 순서: 문장 나누기 → 사전 태그 → (사례 검색) → Gemini 판정 → 코드 검증 → 응답 형식으로 변환.

사전 태그는 의무 문구 제외와 코드 검증에만 쓰고, Gemini에는 보여 주지 않음.
문장이 많으면 BATCH_SIZE 개씩 나눠서 Gemini 를 여러 번 호출.

mode A: 문구만 / mode B: + 사례 검색 / mode C: + 사례 검색 + 제품 정보
"""

import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

from app.config import GEMINI_MODEL
from app.fact_check import _registry_block, check_facts
from app.laws import article
from app.llm import LlmError, generate_json
from app.llm_schema import (
    ConfirmOutput,
    Downgrade,
    InputCheckOutput,
    LlmOutput,
    LlmVerdict,
    Recheck,
    RecheckOutput,
    RewriteOutput,
    Step,
)
from app.product_rules import PRODUCT_LABEL, case_applicability
from app.retriever import CaseHit, kb_version, search_cases
from app.schemas import (
    Evidence,
    JudgeRequest,
    JudgeResponse,
    JudgeResult,
    Mode,
    Product,
    ProductType,
    Sentence,
    Span,
    Status,
)
from app.input_check import apply_input_check, build_prompt
from app.splitter import split_sentences
from app.tagger import Tag, TagType, tag_sentence
from app.page_rules import apply_page_rules, has_disease_notice
from app.parallel import ordered_map
from app.revision_check import RewriteAsk, check_revisions
from app.verifier import VerifyContext, is_approved_wording, verify

logger = logging.getLogger("judge")

_PROMPTS = Path(__file__).parent / "prompts" / "service"
_PROMPT = (_PROMPTS / "judge_ab_v0.md").read_text(encoding="utf-8")  # mode A, B
_CASE_RULES = (_PROMPTS / "cases_v0.md").read_text(encoding="utf-8")  # mode B
_PROMPT_C = (_PROMPTS / "judge_c_v2.md").read_text(encoding="utf-8")  # mode C

# 아래 스위치는 .env 로 단계를 끄고 켠다 (기본은 모두 켬). 평가 때 단계를 하나씩 끄고 효과를 비교할 수 있다

# 위반 판정을 한 번 더 확인해서, 분명하지 않으면 검토 필요로 내린다
JUDGE_CONFIRM = os.environ.get("JUDGE_CONFIRM", "1") == "1"
_PROMPT_CONFIRM = (_PROMPTS / "judge_confirm_v2.md").read_text(encoding="utf-8")
CONTEXT_SIZE = 3  # 다시 확인할 때 앞뒤로 보여 줄 문장 수
CONFIRM_RUNS = int(os.environ.get("JUDGE_CONFIRM_RUNS", "2"))  # 위반 확인을 몇 번 물을지

# 숫자·성분 주장을 등록 정보와 페이지 표시사항에 맞춰 보는 사실 대조를 한다
JUDGE_FACT = os.environ.get("JUDGE_FACT", "1") == "1"
# 위반을 확정하는 단계(다시 확인, 사실 대조)에만 쓰는 상위 모델. 비우면 1차 판정과 같은 모델을 쓴다
STRONG_MODEL = os.environ.get("JUDGE_STRONG_MODEL", "gemini-3.6-flash") or None
# 수정안을 같은 판정 과정에 한 번 더 넣어, 정상으로 나온 수정안만 내보낸다 (revision_check.py)
REVISION_CHECK = os.environ.get("JUDGE_REVISION_CHECK", "1") == "1"
_PROMPT_REWRITE = (_PROMPTS / "revision_rewrite_v1.md").read_text(encoding="utf-8")
# 판정과 함께 광고 전체가 식품 광고인지, 고른 제품의 광고인지 한 번 본다 (input_check.py)
INPUT_CHECK = os.environ.get("JUDGE_INPUT_CHECK", "1") == "1"
_PROMPT_INPUT_CHECK = (_PROMPTS / "input_check_v1.md").read_text(encoding="utf-8")
_DOWNGRADE_LABEL = {
    Downgrade.NO_BODY_EFFECT: "몸의 기능 효과를 말하지 않은 문장",
    Downgrade.PARAPHRASE: "인정받은 기능성을 바꿔 말한 표현",
    Downgrade.TRIAL: "인체적용시험 결과",
    Downgrade.HEALTH_INFO: "제품 효과와 이어지지 않은 건강 정보",
    Downgrade.QUALITY_SERVICE: "품질·원료 자랑이나 서비스 안내",
    Downgrade.TESTIMONIAL: "인정받은 기능성 범위 안의 효과를 말하는 후기",
    Downgrade.BROKEN_TEXT: "글자가 깨지거나 잘린 문장",
}


def _confirm_prompts(
    sentences: list[Sentence], results: dict[str, JudgeResult], product: Product, disease_notice: bool = False
) -> tuple[set[str], list[str]]:
    """위반 판정을 엄격한 기준으로 다시 확인할 질문을 만든다. (확인할 문장 번호, 프롬프트 목록)"""
    flagged = [i for i, s in enumerate(sentences) if results[s.id].status is Status.VIOLATION]
    if not flagged:
        return set(), []
    blocks = []
    for i in flagged:
        sentence = sentences[i]
        before = " / ".join(s.text for s in sentences[max(0, i - CONTEXT_SIZE) : i]) or "없음"
        after = " / ".join(s.text for s in sentences[i + 1 : i + 1 + CONTEXT_SIZE]) or "없음"
        blocks.append(
            f"[{sentence.id}] {sentence.text}\n  앞: {before}\n  뒤: {after}\n  1차 판정 이유: {results[sentence.id].reason}"
        )
    product_info = _product_block(product) + ("\n- 페이지의 질병정보 안내 문구: 있음" if disease_notice else "")
    prompts = []
    # 같은 입력에도 답이 흔들리므로 순서를 바꿔 여러 번 묻고, 한 번이라도 단정하기 어렵다고 하면 낮춘다
    for run in range(CONFIRM_RUNS):
        ordered = blocks if run % 2 == 0 else blocks[::-1]
        for first in range(0, len(ordered), BATCH_SIZE):
            prompts.append(
                _PROMPT_CONFIRM.replace("{{PRODUCT}}", product_info).replace(
                    "{{ITEMS}}", "\n".join(ordered[first : first + BATCH_SIZE])
                )
            )
    return {sentences[i].id for i in flagged}, prompts


def _ira(word: str) -> str:
    # 받침이 있으면 "이라", 없으면 "라" (결과라, 문장이라)
    last = word[-1]
    has_final = "가" <= last <= "힣" and (ord(last) - ord("가")) % 28 != 0
    return f"{word}{'이라' if has_final else '라'}"


# 공식 기준상 문제가 되지 않는 이유. 여러 번 물어 매번 이 이유들로만 답하면 검토 필요가 아니라 정상으로 둔다
_CLEAR_DOWNGRADES = {Downgrade.NO_BODY_EFFECT, Downgrade.PARAPHRASE, Downgrade.QUALITY_SERVICE}
# 일반식품 광고에 건강기능식품 인증·제조기준을 내세우면 건강기능식품으로 오인될 수 있어 사람이 본다
_HEALTH_FOOD_WORD = re.compile(r"건강\s*기능\s*식품|GMP", re.IGNORECASE)
# 건강기능식품 기능성으로 쓰이는 말. 일반식품이 이 말을 쓰면 몸 효과를 직접 말하지 않아도 오인될 수 있다
# (식약처 적발 사례: 일반식품의 "피로회복", "면역력 강화"는 건강기능식품 오인·혼동)
GF_FUNCTION_WORD = re.compile(r"기력|체력|원기|피로|피곤|면역|활력|기운")
# 공식 기준에 이름이 나온 표현은 다시 확인의 답과 상관없이 정상으로 두지 않는다
_NEVER_CLEAR = re.compile(r"슈퍼\s*푸드|한방(?!울)|특수\s*제법|주문\s*쇄도|단체\s*추천")


def _has_disease_tag(text: str) -> bool:
    sentence = Sentence(id="tmp", text=text, start=0, end=len(text))
    return any(t.type is TagType.DISEASE for t in tag_sentence(sentence))


def _apply_confirm(
    results: dict[str, JudgeResult], flagged_ids: set[str], outputs: list[ConfirmOutput], product: Product,
    disease_notice: bool = False,
) -> None:
    """위반 확인 답을 반영한다. 위반을 내리기만 하고, 올리지는 않는다.

    한 번이라도 단정하기 어렵다고 하면 검토 필요로 내린다. 모든 답이 공식 기준상 문제없는 이유(_CLEAR_DOWNGRADES,
    페이지에 질병정보 안내 문구가 있을 때의 건강정보)로 일치하면 정상으로 둔다.
    """
    answers: dict[str, list] = {}
    for item in (item for output in outputs for item in output.items):
        if item.sentence_id in flagged_ids:
            answers.setdefault(item.sentence_id, []).append(item)
    clear = _CLEAR_DOWNGRADES | ({Downgrade.HEALTH_INFO} if disease_notice else set())
    for sentence_id, items in answers.items():
        old = results[sentence_id]
        if old.status is not Status.VIOLATION:
            continue
        lowered = [item for item in items if item.decision is not Downgrade.KEEP]
        if not lowered:
            continue  # 답이 빠진 문장은 1차 판정을 그대로 둔다
        first = lowered[0]
        all_clear = len(lowered) == len(items) and all(item.decision in clear for item in items)
        # 질병 단어가 있으면 질병정보 안내 문구가 있는 페이지의 건강정보일 때만 정상으로 둔다
        disease = _has_disease_tag(old.text) and any(item.decision is not Downgrade.HEALTH_INFO for item in items)
        if _NEVER_CLEAR.search(old.text) or disease or (
            product.type is ProductType.GENERAL_FOOD
            and (_HEALTH_FOOD_WORD.search(old.text) or GF_FUNCTION_WORD.search(old.text))
        ):
            all_clear = False
        if all_clear:
            update = {
                "status": Status.OK,
                "violation_type": None,
                "revision": None,
                "reason": f"{_ira(_DOWNGRADE_LABEL[first.decision])} 문제가 되지 않습니다. {first.reason}",
            }
        else:
            update = {
                "status": Status.REVIEW,
                "violation_type": None,
                # 위반을 의심한 이유 -> 단정하지 않은 이유 -> 할 일 순서로, 사용자에게 그대로 보여 줄 문장만 쓴다
                "reason": f"{old.reason} 다만 {_ira(_DOWNGRADE_LABEL[first.decision])} 위반으로 단정하지 않았습니다. "
                f"{first.reason} 직접 확인해 주세요.",
            }
        results[sentence_id] = old.model_copy(update=update)

# 1차에서 정상으로 나온 문장 중 위험 신호가 있는 것을 다시 봐서, 애매하면 검토 필요로 올린다
JUDGE_RECHECK = os.environ.get("JUDGE_RECHECK", "1") == "1"
_PROMPT_RECHECK = (_PROMPTS / "judge_recheck_v2.md").read_text(encoding="utf-8")
# 위험 신호: 후기 말투·따옴표, 효과를 장담하는 말, 흡수·순도·최초 같은 사실 주장, 권위, 증상 있는 대상
_RISK = re.compile(
    r"[\"“”‘’'「」]|후기|리뷰|님\s*\)|구매|재구매|먹어\s*보|먹고\s*나|먹으니|드셔\s*보|섭취\s*후|"
    r"(?:졌|었|았|였|했|되)(?:어요|어용|더라|네요|습니다)|느낌이|좋아요|좋았|"
    r"DOWN|UP\b|CUT|OUT|ZERO|FREE|타파|저격|싹|확실|마법|입증|공략|걱정\s*(?:없|끝|안녕)|"
    r"흡수|생체\s*이용|세포|해독|디톡스|순도|순수|오직|단일|100\s*%|최초|유일|권장|필수|꼭\s*(?:챙|드)|"
    r"식약처|식품의약품안전처|정부|특허|전문가|의사|약사|박사|교수|추천|"
    r"(?:하신|있으신|많으신|잦으신|느끼시는|걱정되시는|불편하신|힘드신)\s*분|"
    # 원산지, 판매량·순위, 유명인, 원료의 일반 효능, 질병 정보
    r"[가-힣]{1,4}산\s*(?:원료|원재료)|원산지|만\s*(?:고집|사용|담|넣)|"
    r"\d[\d,.]*\s*만\s*(?:명|개|병|포|박스|세트|통)|누적|판매\s*(?:량|\d)|\d\s*위\b|인기|베스트|선택한|"
    r"배우|연예인|셀럽|스타(?!일)|인플루언서|선수|"
    r"항산화|따뜻|노화|피로|피곤|기력|체력|원기|활력|기운|면역|질환|질병|발병|환자|장기",
    re.IGNORECASE,
)
_RECHECK_LABEL = {
    Recheck.TESTIMONIAL: "소비자 후기·체험기로 몸의 효과를 말하는 문장",
    Recheck.STRONGER_CLAIM: "인정받은 기능성을 장담하거나 과장한 표현",
    Recheck.UNAPPROVED_EFFECT: "인정받은 기능성에 없는 효과를 내비치는 표현",
    Recheck.FACT_CLAIM: "근거 자료로 확인해야 하는 사실 주장",
    Recheck.AUTHORITY: "기관·전문가가 인정·보증하는 것처럼 보이는 표현",
    Recheck.SYMPTOM_TARGET: "증상 개선을 내비치는 섭취 대상 표현",
    Recheck.DISEASE_INFO: "제품이 질병을 막는 것처럼 보일 수 있는 질병 정보",
}
# 이보다 짧은 조각("UP", "100%", "ZERO")은 앞뒤 문장에서 이미 다뤄지므로 다시 보지 않는다
_RECHECK_MIN_CHARS = 6
# 후기라도 맛·향·먹기 편함만 말하고 몸의 변화를 말하지 않으면 정상으로 둔다
_TASTE = re.compile(r"맛|향|냄새|비린|시큼|새콤|달콤|깔끔|목\s*넘김|알약|크기|작아서|먹기\s*편|마시기\s*편|간편|배송|포장")
_BODY = re.compile(
    r"좋아졌|편해졌|나아졌|달라졌|가벼워|개운|피곤|피로|몸|피부|눈|화장실|변비|잘\s*맞|차이|효과|변화|줄었|늘었|빠졌|덜\s|"
    r"아침|컨디션|활력|기운|잠|수치|혈당|혈압|관절|붓기|속이"
)


def _recheck_prompts(sentences: list[Sentence], results: dict[str, JudgeResult], product: Product) -> tuple[set[str], list[str]]:
    """1차에서 정상으로 나온 위험 신호 문장을 다시 볼 질문을 만든다. (다시 볼 문장 번호, 프롬프트 목록)"""
    picked = [
        i for i, s in enumerate(sentences)
        if results[s.id].status is Status.OK
        and _RISK.search(s.text)
        and len(_squash_text(s.text)) >= _RECHECK_MIN_CHARS
        and results[s.id].reason not in ("법정 의무 문구입니다.", "제품에 등록된 섭취 시 주의사항입니다.")
        and not is_approved_wording(s.text, product.approved_functions)
    ]
    if not picked:
        return set(), []
    blocks = []
    for i in picked:
        sentence = sentences[i]
        before = " / ".join(s.text for s in sentences[max(0, i - CONTEXT_SIZE) : i]) or "없음"
        after = " / ".join(s.text for s in sentences[i + 1 : i + 1 + CONTEXT_SIZE]) or "없음"
        blocks.append(f"[{sentence.id}] {sentence.text}\n  앞: {before}\n  뒤: {after}")
    product_info = _product_block(product) + "\n" + "\n".join(_registry_block(product).splitlines()[1:])
    prompts = [
        _PROMPT_RECHECK.replace("{{PRODUCT}}", product_info).replace(
            "{{ITEMS}}", "\n".join(blocks[first : first + BATCH_SIZE])
        )
        for first in range(0, len(blocks), BATCH_SIZE)
    ]
    return {sentences[i].id for i in picked}, prompts


# 등록 정보가 없어도 사람이 근거를 확인해야 하는 사실 주장 (순위·판매량, 최초·유일, 흡수율, 순도, 권장량)
_CHECK_WITHOUT_REGISTRY = re.compile(
    r"판매|누적|\d\s*위\b|1\s*등|No\.?\s*1|최초|유일|흡수|생체\s*이용|순도|권장|기준치|인증|특허", re.IGNORECASE
)


def _has_registry(product: Product) -> bool:
    return bool(product.ingredients or product.other_ingredients or product.standards or product.function_source)


def _apply_recheck(
    results: dict[str, JudgeResult], picked_ids: set[str], outputs: list[RecheckOutput], product: Product,
    disease_notice: bool = False,
) -> set[str]:
    """다시 본 답을 반영한다. 검토 필요로 올리기만 하고, 위반으로 올리지는 않는다.

    사실 주장으로 올린 문장 번호를 돌려준다. 이 문장들은 뒤의 사실 대조에서 등록 정보와 맞춰 본다.
    """
    registry = _has_registry(product)
    facts: set[str] = set()
    for item in (item for output in outputs for item in output.items):
        if item.sentence_id not in picked_ids or item.decision is Recheck.OK:
            continue
        old = results[item.sentence_id]
        if item.decision is Recheck.TESTIMONIAL and _TASTE.search(old.text) and not _BODY.search(old.text):
            continue
        # 등록 정보가 없으면 원산지·원료 100%·무첨가 같은 원료 사실은 맞춰 볼 것이 없다. 사실이면 쓸 수 있는 표시라 올리지 않는다
        if item.decision is Recheck.FACT_CLAIM and not registry and not _CHECK_WITHOUT_REGISTRY.search(old.text):
            continue
        # 페이지에 "해당 질병정보는 제품과 직접적인 관련이 없습니다"가 있으면 제품과 구분한 질병정보는 쓸 수 있다 (시행령 별표 1 제1호 라목)
        if item.decision is Recheck.DISEASE_INFO and disease_notice:
            continue
        results[item.sentence_id] = old.model_copy(
            update={
                "status": Status.REVIEW,
                "reason": f"{_ira(_RECHECK_LABEL[item.decision])} 확인이 필요합니다. {item.reason}",
            }
        )
        if item.decision is Recheck.FACT_CLAIM:
            facts.add(item.sentence_id)
    return facts


def _second_look(sentences: list[Sentence], results: dict[str, JudgeResult], product: Product, page_text: str = "") -> set[str]:
    """위반 다시 확인과 정상 다시 보기를 한꺼번에 동시에 묻고, 위반 확인 → 정상 다시 보기 순서로 반영한다.

    둘을 동시에 물어도 차례로 할 때와 결과가 같다. 위반 확인은 위반을 검토 필요로 내리기만 하고 정상으로 바꾸지 않으므로,
    다시 볼 정상 문장은 위반 확인 전에 골라도 같다. 두 단계가 바꾸는 문장도 겹치지 않는다 (위반 문장 / 정상 문장).
    """
    notice = has_disease_notice(page_text)
    confirm_ids, confirm_prompts = _confirm_prompts(sentences, results, product, notice) if JUDGE_CONFIRM else (set(), [])
    recheck_ids, recheck_prompts = _recheck_prompts(sentences, results, product) if JUDGE_RECHECK else (set(), [])
    jobs = [(prompt, ConfirmOutput) for prompt in confirm_prompts] + [(prompt, RecheckOutput) for prompt in recheck_prompts]
    outputs = ordered_map(lambda job: generate_json(job[0], job[1], model=STRONG_MODEL), jobs)
    _apply_confirm(results, confirm_ids, outputs[: len(confirm_prompts)], product, notice)
    return _apply_recheck(results, recheck_ids, outputs[len(confirm_prompts) :], product, notice)


# 조항 번호는 AI 가 아니라 코드가 붙인다 (지어내지 못하게)
_VIOLATION_TYPE = {
    Step.DISEASE: article(1),
    Step.DRUG: article(2),
    Step.HEALTH_FOOD_CONFUSION: article(3),
    Step.UNAPPROVED_FUNCTION: article(4),  # 식약처는 '인정하지 않은 기능성'을 거짓·과장으로 분류
    Step.EXAGGERATION: article(4),
    Step.DECEPTION: article(5),
    Step.COMPARISON: article(7),
}

# Gemini 를 한 번 부를 때 보내는 문장 수. 한꺼번에 너무 많이 보내면 답을 빠뜨린다 (450문장에서 9문장만 답함)
BATCH_SIZE = 30

# 의무 문구 앞뒤에 붙어도 되는 말: "본 제품은", 문장부호, 공백
_FILLER = re.compile(r"(?:본|이)\s*제품은|[\W_]+")

# 문장, 태그, (사례, 이 제품에 쓸 수 있는지, 설명) 목록
_Item = tuple[Sentence, list[Tag], list[tuple[CaseHit, bool, str]]]


# 법정 의무 문구만 있는 문장인지 (그러면 AI에 안 물음)
def _is_mandatory_only(sentence: Sentence, tags: list[Tag]) -> bool:
    mandatory = [t for t in tags if t.type is TagType.MANDATORY]
    if not mandatory:
        return False
    rest = sentence.text
    for tag in sorted(mandatory, key=lambda t: t.start, reverse=True):
        rest = rest[: tag.start - sentence.start] + rest[tag.end - sentence.start :]
    return _FILLER.sub("", rest) == ""


# 1차 판정 프롬프트에 넣을 제품 정보
def _product_block(product: Product) -> str:
    functions = " / ".join(product.approved_functions) or "없음"
    lines = [
        f"- 제품 종류: {PRODUCT_LABEL[product.type]}",
        f"- 제품명: {', '.join(product.names) or '없음'}",
        f"- 인정받은 기능성: {functions}",
    ]
    # 식약처 등록 정보에 있는 값만 그대로 보여 준다
    if product.ingredients:
        lines.append(f"- 기능성 원료: {', '.join(product.ingredients)}")
    if product.function_source:
        source = product.function_source.replace("\n", " / ")
        lines.append(f"- 원료별 기능성 원문: {source}")
    if product.intake:
        lines.append(f"- 섭취 방법: {product.intake}")
    return "\n".join(lines)


# 띄어쓰기·기호 빼기 (글자 비교용)
def _squash_text(text: str) -> str:
    return re.sub(r"[\W_]+", "", text)


def _is_registered_caution(sentence: Sentence, product: Product | None) -> bool:
    """제품에 등록된 섭취 시 주의사항(또는 그 일부)을 그대로 옮긴 문장인지 본다."""
    if product is None or not product.cautions:
        return False
    text = _squash_text(re.sub(r"^\s*(?:\([가-하]\)|[①-⑳]|\d{1,2}[.)])", "", sentence.text))
    if len(text) < 6:
        return False
    for caution in product.cautions:
        squashed = _squash_text(caution)
        if text in squashed or SequenceMatcher(None, text, squashed).ratio() >= 0.85:
            return True
    return False


# 1차 판정 프롬프트 만들기 (문장 + 참고 사례 + 제품 정보)
# 이 글자 수(띄어쓰기·기호 뺌) 이하이고 한글이 거의 없는 조각("ZERO!", "100%", "EASY CUT")은 혼자서 뜻이 없어서
# 앞뒤 문장을 붙여 보낸다 ("ZERO!" + "당류, 지방, 착색료"). 한글 조각("지흡*효과", "이명")은 그 자체로 뜻이 있어 붙이지 않는다
# (앞 줄 "제품 구성"을 보고 "지흡*효과"를 구성 안내로 읽은 일이 있었다)
SHORT_FRAGMENT = 8
_HANGUL = re.compile(r"[가-힣]")
FRAGMENT_CONTEXT = 2


def _fragment_context(sentences: list[Sentence]) -> dict[str, str]:
    """짧은 조각 문장 번호 → "앞: … / 뒤: …". 묶음으로 나눠 물어도 앞뒤는 페이지 전체에서 찾는다."""
    context = {}
    for i, sentence in enumerate(sentences):
        if len(_squash_text(sentence.text)) > SHORT_FRAGMENT or len(_HANGUL.findall(sentence.text)) >= 2:
            continue
        before = " / ".join(s.text for s in sentences[max(0, i - FRAGMENT_CONTEXT) : i]) or "없음"
        after = " / ".join(s.text for s in sentences[i + 1 : i + 1 + FRAGMENT_CONTEXT]) or "없음"
        context[sentence.id] = f"앞: {before} / 뒤: {after}"
    return context


def _build_prompt(
    items: list[_Item], mode: Mode, product: Product | None, page_text: str = "", context: dict[str, str] | None = None
) -> str:
    lines = []
    for sentence, _, cases in items:
        # 사전 태그는 프롬프트에 넣지 않는다 ("100% 국내산", "보장균수" 같은 정상 문장을 AI 가 의심하게 만들었다)
        lines.append(f"[{sentence.id}] {sentence.text}")
        if context and sentence.id in context:
            lines.append(f"  짧은 조각이라 함께 읽을 앞뒤 문장: {context[sentence.id]}")
        if cases:
            lines.append("  참고 사례:")
            for hit, _, applicability in cases:
                lines.append(
                    f"    - ({hit.id}) '{hit.phrase}' : {hit.violation_type}, "
                    f"제품 종류 {hit.product_type}, {hit.case_date:%Y-%m} 적발"
                )
                if product is not None:
                    lines.append(f"      적용: {applicability}")
    if product is not None:
        block = _product_block(product)
        if has_disease_notice(page_text):
            block += "\n- 페이지의 질병정보 안내 문구: 있음"
        prompt = _PROMPT_C.replace("{{PRODUCT}}", block)
    else:
        prompt = _PROMPT.replace("{{CASE_RULES}}", _CASE_RULES if mode is Mode.B else "")
    return prompt.replace("{{SENTENCES}}", "\n".join(lines))


# 적발 사례를 응답의 근거 형식으로
def _evidence(hit: CaseHit) -> Evidence:
    title = f"'{hit.phrase}' 적발 ({hit.violation_type}, 식약처 {hit.case_date:%Y-%m-%d})"
    return Evidence(id=hit.id, title=title, url=hit.source_url)


# 응답 형식의 판정 결과 하나 만들기 (문제 구간 기본값은 문장 전체)
def _result(sentence: Sentence, status: Status, reason: str, **extra) -> JudgeResult:
    extra.setdefault("span", Span(start=sentence.start, end=sentence.end))
    return JudgeResult(sentence_ids=[sentence.id], text=sentence.text, status=status, reason=reason, **extra)


def _to_result(sentence: Sentence, verdict: LlmVerdict, hits: list[CaseHit]) -> JudgeResult:
    """검증을 거친 Gemini 의 답을 API 응답 형식으로 바꾼다."""
    extra = {}
    if verdict.status is not Status.OK and verdict.problem_text:
        start = sentence.start + sentence.text.find(verdict.problem_text)
        extra["span"] = Span(start=start, end=start + len(verdict.problem_text))
    if verdict.status is Status.VIOLATION:
        extra["violation_type"] = _VIOLATION_TYPE.get(verdict.step)
    if verdict.status in (Status.VIOLATION, Status.REVIEW) and verdict.step is not Step.NONE:
        # 해당 단계가 없으면(제품 정보 확인이 필요한 경우 등) 고쳐 쓸 대상이 없다
        extra["revision"] = verdict.revision or None
    by_id = {hit.id: hit for hit in hits}
    extra["evidence"] = [_evidence(by_id[i]) for i in verdict.evidence_ids]
    reason = verdict.reason
    if verdict.status is Status.HOLD:
        reason = "건강기능식품인지에 따라 판정이 달라지는 표현입니다. 제품 종류를 확인해 주세요."
    elif verdict.status is Status.OK and verdict.matched_function:
        reason = f"{reason} (인정받은 기능성: {verdict.matched_function})"
    return _result(sentence, verdict.status, reason, **extra)


# 판정 시작점 (main.py의 /judge와 이미지 검사가 부름)
def run_judge(request: JudgeRequest) -> JudgeResponse:
    started = time.perf_counter()
    # 입력 점검은 판정과 따로 한 번 부르는 것이라 판정과 동시에 보낸다 (시간이 늘지 않게)
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="input-check") as pool:
        checking = pool.submit(_check_input, request) if INPUT_CHECK and request.mode is Mode.C else None
        sentences, results = _judge(request, request.ad_text, page_rules=True)
        check = checking.result() if checking else None
    if check is not None:
        applied = apply_input_check(sentences, results, check, _input_product(request))
        if applied:
            logger.info("[%s] 입력 점검 반영: %s (%s)", request.request_id, applied, check.reason)
    if REVISION_CHECK:
        try:
            check_revisions(
                sentences,
                results,
                judge=lambda texts: _judge_revisions(texts, request),
                rewrite=lambda asks: _rewrite_revisions(asks, request),
                product_names=request.product.names if request.product else [],
            )
        except LlmError:
            # 수정안을 확인하지 못했으면 보여 주지 않는다. 판정 결과는 그대로 돌려준다
            logger.exception("[%s] 수정안 다시 검사 실패. 수정안을 빼고 돌려준다", request.request_id)
            for sentence_id, result in results.items():
                results[sentence_id] = result.model_copy(update={"revision": None})

    use_cases = request.mode in (Mode.B, Mode.C)
    return JudgeResponse(
        sentences=sentences,
        results=[results[s.id] for s in sentences],
        model=GEMINI_MODEL,
        kb_version=kb_version() if use_cases else "none",  # 사례 DB 기준일
        elapsed_ms=int((time.perf_counter() - started) * 1000),
    )


# 고른 제품 (없으면 종류 모름)
def _input_product(request: JudgeRequest) -> Product:
    return request.product or Product(type=ProductType.UNKNOWN)


def _check_input(request: JudgeRequest) -> InputCheckOutput | None:
    """식품 광고인지, 고른 제품의 광고인지 본다. 실패하면 None (판정 결과는 그대로 돌려준다)."""
    try:
        prompt = build_prompt(_PROMPT_INPUT_CHECK, _input_product(request), request.ad_text)
        return generate_json(prompt, InputCheckOutput)
    except Exception:
        # 덧붙인 점검이라 어떤 오류가 나도 판정 결과는 돌려준다
        logger.exception("[%s] 입력 점검 실패. 판정 결과만 돌려준다", request.request_id)
        return None


# 수정안의 문장 판정 중 가장 나쁜 것을 고를 때의 순서
_SEVERITY = {Status.OK: 0, Status.REVIEW: 1, Status.HOLD: 2, Status.VIOLATION: 3}


def _judge_revisions(texts: list[str], request: JudgeRequest) -> list[tuple[Status, str]]:
    """수정안을 한 줄에 하나씩 이어 붙여 같은 판정 과정에 넣는다. 수정안마다 가장 나쁜 판정과 그 이유를 돌려준다.

    페이지 규칙(필수 안내 문구 등)은 페이지 전체를 보는 것이라 수정안에는 쓰지 않는다.
    사실 대조의 근거는 원래 페이지에서 찾는다 (수정안에 남긴 용량·원료 표시의 근거가 원래 페이지에 있다).
    """
    ad_text = "\n".join(" ".join(text.split()) for text in texts)
    sub = request.model_copy(update={"request_id": f"{request.request_id}-revision", "ad_text": ad_text})
    sentences, results = _judge(sub, request.ad_text, page_rules=False)
    verdicts, start = [], 0
    for text in texts:
        end = start + len(" ".join(text.split()))
        judged = [results[s.id] for s in sentences if start <= s.start < end]
        problems = [r for r in judged if r.status is not Status.OK]
        worst = max((r.status for r in judged), key=_SEVERITY.get, default=Status.HOLD)  # 읽힌 문장이 없으면 통과시키지 않는다
        verdicts.append((worst, " ".join(r.reason for r in problems)))
        start = end + 1
    return verdicts


def _rewrite_revisions(asks: list[RewriteAsk], request: JudgeRequest) -> dict[str, str]:
    """통과하지 못한 수정안을, 걸린 이유를 알려 주고 다시 쓰게 한다. item_id → 다시 쓴 수정안."""
    product = (request.product or Product(type=ProductType.UNKNOWN)) if request.mode is Mode.C else None
    product_block = _product_block(product) if product is not None else "- 제품 정보 없음"

    def prompt(batch: list[RewriteAsk]) -> str:
        items = "\n".join(
            f"[{ask.item_id}] 원래 문장: {ask.original}\n"
            f"  원래 문장이 걸린 이유: {ask.original_reason}\n"
            f"  통과하지 못한 수정안: {ask.revision}\n"
            f"  통과하지 못한 이유: {ask.failed_reason}"
            for ask in batch
        )
        return _PROMPT_REWRITE.replace("{{PRODUCT}}", product_block).replace("{{ITEMS}}", items)

    batches = [asks[first : first + BATCH_SIZE] for first in range(0, len(asks), BATCH_SIZE)]
    outputs = ordered_map(lambda batch: generate_json(prompt(batch), RewriteOutput, model=STRONG_MODEL), batches)
    asked = {ask.item_id for ask in asks}
    answers: dict[str, str] = {}
    for item in (item for output in outputs for item in output.items):
        if item.item_id in asked:
            answers.setdefault(item.item_id, item.revision)  # 같은 항목에 답이 여러 개면 첫 번째만
    return answers


def _judge(request: JudgeRequest, page_text: str, page_rules: bool) -> tuple[list[Sentence], dict[str, JudgeResult]]:
    """판정 본체. page_text 는 사실 대조·페이지 규칙이 근거를 찾는 페이지 전체 글자."""
    mode = request.mode
    use_cases = mode in (Mode.B, Mode.C)
    # mode C 에서만 제품 정보를 쓴다. 정보가 없으면 종류를 모르는 것으로 본다.
    product = (request.product or Product(type=ProductType.UNKNOWN)) if mode is Mode.C else None
    sentences = split_sentences(request.ad_text)

    results: dict[str, JudgeResult] = {}
    to_ask: list[tuple[Sentence, list[Tag]]] = []
    for sentence in sentences:
        tags = tag_sentence(sentence)
        if _is_mandatory_only(sentence, tags):
            # 판단 흐름 1단계: 법정 의무 문구는 AI 에 보내지 않고 제외한다
            results[sentence.id] = _result(sentence, Status.OK, "법정 의무 문구입니다.")
        elif _is_registered_caution(sentence, product):
            results[sentence.id] = _result(sentence, Status.OK, "제품에 등록된 섭취 시 주의사항입니다.")
        else:
            to_ask.append((sentence, tags))

    if to_ask:
        if use_cases:
            all_hits = search_cases([sentence.text for sentence, _ in to_ask])
        else:
            all_hits = [[] for _ in to_ask]
        items: list[_Item] = []
        for (sentence, tags), hits in zip(to_ask, all_hits):
            if product is not None:
                # 사례가 이 제품에 적용되는지는 코드가 정한다
                cases = [(hit, *case_applicability(hit, product.type)) for hit in hits]
            else:
                cases = [(hit, True, "") for hit in hits]
            items.append((sentence, tags, cases))

        # 묶음들을 동시에 묻는다. 답은 묶음 순서대로 오므로, 아래 setdefault 는 차례로 물을 때와 같은 답을 남긴다
        batches = [items[first : first + BATCH_SIZE] for first in range(0, len(items), BATCH_SIZE)]
        context = _fragment_context([sentence for sentence, _ in to_ask])  # 의무 문구·등록 주의사항은 보내지 않는다
        outputs = ordered_map(
            lambda batch: generate_json(_build_prompt(batch, mode, product, page_text, context), LlmOutput), batches
        )
        verdicts: dict[str, LlmVerdict] = {}
        for batch, output in zip(batches, outputs):
            asked = {sentence.id for sentence, _, _ in batch}
            for v in output.verdicts:
                if v.sentence_id in asked:  # 이번에 묻지 않은 문장에 대한 답은 버린다
                    verdicts.setdefault(v.sentence_id, v)  # 같은 문장에 답이 여러 개면 첫 번째만
        for sentence, tags, cases in items:
            verdict = verdicts.get(sentence.id)
            if verdict is None:
                logger.warning("[%s] %s: Gemini 가 답을 빠뜨림", request.request_id, sentence.id)
                results[sentence.id] = _result(
                    sentence, Status.REVIEW, "판정 결과를 받지 못했습니다. 직접 확인이 필요합니다."
                )
                continue
            # 근거로 들 수 있는 사례는 이 제품에 쓸 수 있는 사례뿐이다
            usable_hits = [hit for hit, usable, _ in cases if usable]
            ctx = VerifyContext(
                allowed_evidence_ids=frozenset(hit.id for hit in usable_hits),
                product_type=product.type if product else None,
                approved_functions=tuple(product.approved_functions) if product else (),
            )
            fixed, notes = verify(sentence, tags, verdict, ctx)
            if notes:
                logger.warning(
                    "[%s] %s 검증 기록: %s | 원래 답: %s",
                    request.request_id, sentence.id, "; ".join(notes), verdict.model_dump(mode="json"),
                )
            results[sentence.id] = _to_result(sentence, fixed, [hit for hit, _, _ in cases])

    raised_facts: set[str] = set()
    if product is not None:
        raised_facts = _second_look(sentences, results, product, page_text)
    if JUDGE_FACT and product is not None:
        # 위반 다시 확인 뒤에 한다. 사실 대조로 올린 위반은 근거가 등록 정보·페이지에 있어서 다시 내리지 않는다
        # 정상 다시 보기 뒤에도 해야 한다. 정상 다시 보기가 사실 주장으로 올린 문장을 받아 등록 정보와 맞춰 본다
        check_facts(sentences, results, product, page_text, model=STRONG_MODEL, raised=raised_facts)
    if page_rules and product is not None:
        # 공식 기준 중 코드로 확인할 수 있는 것 (필수 안내 문구, 등록 원재료와 다른 '단일·오직', 출처 없는 1위)
        apply_page_rules(sentences, results, product, page_text)
    return sentences, results