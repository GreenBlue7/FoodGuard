"""
입력 점검: 광고 전체를 한 번 보고, 식품 광고인지와 판매자가 고른 제품의 광고인지 확인함.

제품을 잘못 고르면 다른 제품의 등록 정보로 판정해서 결과를 믿을 수 없고, 식품이 아닌 광고는 판정할 대상이 아니다.
그런데 문장마다 판정하면 이런 문장은 대부분 정상으로 나와서, 판매자는 "다 통과했다"고 오해한다.

결과는 응답의 기존 칸(상태·이유)에만 반영한다 (API 모양은 그대로).
- 다른 제품의 광고로 보이면: 정상 문장을 모두 검토 필요로 두고 이유에 알린다.
  위반·검토 필요는 그대로 두고, 근거 문장에만 이유를 덧붙인다 (제품과 상관없는 위반을 가리지 않게)
- 식품 광고가 아니면: 위반이 하나도 없을 때만, 모든 문장을 보류로 두고 이유에 알린다
  (위반이 나왔다면 식품 광고일 가능성이 높으니, 점검이 틀려 진짜 위반을 가리지 않게 그대로 둔다)
"""

import logging
import re

from app.llm_schema import InputCheckOutput, ProductMatch
from app.product_rules import PRODUCT_LABEL
from app.schemas import JudgeResult, Product, ProductType, Sentence, Status

logger = logging.getLogger("judge")

MAX_TEXT = 4000  # 광고 앞부분만 본다. 주된 제품은 보통 앞에 나온다
MAX_INGREDIENTS = 15

NOT_FOOD_REASON = "식품 광고가 아닌 것으로 보여 판정하지 않았습니다. 식품이나 건강기능식품의 광고 문구인지 확인해 주세요."


# 프롬프트에 고른 제품 정보와 광고 글 넣기
def build_prompt(template: str, product: Product, ad_text: str) -> str:
    return template.replace("{{PRODUCT}}", _product_block(product)).replace("{{AD_TEXT}}", ad_text[:MAX_TEXT])


# 고른 제품 정보를 프롬프트용 글로 만들기
def _product_block(product: Product) -> str:
    if product.type is ProductType.UNKNOWN and not product.names:
        return "- 고른 제품 없음 (제품 종류도 모름)"
    lines = [f"- 제품 종류: {PRODUCT_LABEL[product.type]}", f"- 제품명: {', '.join(product.names) or '없음'}"]
    if product.ingredients:
        lines.append(f"- 기능성 원료: {', '.join(product.ingredients)}")
    if product.other_ingredients:
        lines.append(f"- 그 밖의 원재료: {', '.join(product.other_ingredients[:MAX_INGREDIENTS])}")
    if product.approved_functions:
        lines.append(f"- 인정받은 기능성: {' / '.join(product.approved_functions)}")
    return "\n".join(lines)


# 띄어쓰기·기호 빼기 (글자 비교용)
def _squash(text: str) -> str:
    return re.sub(r"[\W_]+", "", text)


# 알림에 쓸 고른 제품 이름 (없으면 원료나 제품 종류)
def _chosen_product(product: Product) -> str:
    if product.names:
        return product.names[0]
    return ", ".join(product.ingredients) or PRODUCT_LABEL[product.type]


def _mismatch_targets(sentences: list[Sentence], check: InputCheckOutput) -> list[Sentence]:
    """다른 제품이라고 본 근거 문장. 못 찾으면 광고 제품을 말한 첫 문장, 그것도 없으면 첫 문장."""
    quotes = [_squash(q) for q in check.evidence if len(_squash(q)) >= 4]
    found = [
        s for s in sentences
        if len(_squash(s.text)) >= 4 and any(_squash(s.text) in q or q in _squash(s.text) for q in quotes)
    ]
    if found:
        return found
    name = _squash(check.ad_product)
    if name:
        found = [s for s in sentences if name in _squash(s.text)][:1]
    return found or sentences[:1]


def apply_input_check(
    sentences: list[Sentence], results: dict[str, JudgeResult], check: InputCheckOutput, product: Product
) -> str | None:
    """점검 결과를 판정 결과에 반영한다 (results 를 바꾼다). 반영한 경우 "NOT_FOOD" 또는 "MISMATCH" 를 돌려준다."""
    if not sentences:
        return None
    if not check.is_food_ad:
        if any(r.status is Status.VIOLATION for r in results.values()):
            logger.warning("식품 광고가 아니라는 점검 결과를 쓰지 않음 (위반 판정이 있음): %s", check.reason)
            return None
        for sentence in sentences:
            results[sentence.id] = results[sentence.id].model_copy(
                update={"status": Status.HOLD, "violation_type": None, "reason": NOT_FOOD_REASON, "revision": None}
            )
        return "NOT_FOOD"

    known = product.type is not ProductType.UNKNOWN or bool(product.names)
    if check.product_match is not ProductMatch.NO or not known:
        return None
    other = check.ad_product.strip() or "다른 제품"
    note = (
        f"선택한 제품({_chosen_product(product)})이 아닌 다른 제품({other})의 광고로 보입니다. "
        "선택한 제품의 등록 정보로 판정해서 결과가 맞지 않을 수 있으니, 제품을 맞게 골랐는지 확인해 주세요."
    )
    targets = {sentence.id for sentence in _mismatch_targets(sentences, check)}
    for sentence in sentences:
        result = results[sentence.id]
        if result.status is Status.OK:
            update = {"status": Status.REVIEW, "violation_type": None, "reason": note, "revision": None}
        elif sentence.id in targets:
            update = {"reason": f"{result.reason} 참고: {note}"}
        else:
            continue
        results[sentence.id] = result.model_copy(update=update)
    return "MISMATCH"
