"""
수정안 다시 검사: 보여 줄 수정안을 같은 판정 과정에 한 번 더 넣어서, 정상으로 나온 것만 남김.

1) 같은 문장의 수정안은 하나로 맞춘다 (같은 문장인데 위치마다 다른 수정안이 나오지 않게)
2) 수정안을 같은 제품 정보로 판정한다. 수정안의 모든 문장이 정상이어야 통과
   또 원래 문장에서 문제 구간 밖의 내용(제품명·용량 등)을 지우지 않았는지, 같은 말을 되풀이하지 않았는지,
   제품명만 남기지 않았는지 코드로 본다
3) 통과하지 못한 수정안은 걸린 이유를 알려 주고 한 번 다시 쓰게 해서 다시 판정한다
4) 그래도 통과하지 못하면 수정안을 뺀다 (잘못된 수정안을 보여 주는 것보다 없는 편이 낫다).
   단, 처음 수정안이 위반은 아니고 내용을 지웠거나 검토 필요만 나왔다면, 다시 쓴 것이 통과하지 못했을 때 처음 수정안을 쓴다

판정과 다시 쓰기는 부르는 쪽(pipeline)이 함수로 넘긴다. 판정 프롬프트는 건드리지 않으므로 원래 문장의 판정 결과는 바뀌지 않는다.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from app.schemas import JudgeResult, Sentence, Status

logger = logging.getLogger("judge")

# 수정안 목록을 받아, 수정안마다 (가장 나쁜 판정, 걸린 이유) 를 같은 순서로 돌려준다
Judge = Callable[[list[str]], list[tuple[Status, str]]]


# 다시 쓰기를 부탁할 항목 하나
@dataclass
class RewriteAsk:
    item_id: str
    original: str  # 원래 문장
    original_reason: str  # 원래 문장이 걸린 이유
    revision: str  # 통과하지 못한 수정안
    failed_reason: str  # 수정안이 통과하지 못한 이유


# 다시 쓸 항목 목록을 받아, item_id → 다시 쓴 수정안 (고칠 수 없으면 빈 문자열)
Rewrite = Callable[[list[RewriteAsk]], dict[str, str]]


@dataclass
class RevisionStats:
    """수정안이 어떻게 처리됐는지 (문장 기준, 같은 문장은 하나로 셈)."""

    asked: int = 0  # 수정안이 있던 문장
    passed_first: int = 0  # 처음 수정안이 바로 통과
    passed_rewrite: int = 0  # 다시 써서 통과
    kept_first: int = 0  # 위반은 아닌 처음 수정안을, 다시 쓴 것이 통과하지 못해 그대로 씀
    dropped: int = 0  # 끝내 통과하지 못해 뺌
    failed_reasons: list[str] = field(default_factory=list)


# 띄어쓰기 빼기 (같은 문장인지 비교용)
def _key(text: str) -> str:
    return re.sub(r"\s+", "", text)


# 상세페이지의 목록 번호·글머리표. 이미지에서 함께 읽혀 문장 앞뒤에 붙지만 광고 문구가 아니다 ("02 체지방 관리", "비건 인증 2.")
_LEADING_MARK = re.compile(r"^(?:[#☑✔✓•·▶►※*-]|[①-⑳]|\d{1,2}[.)]|0\d)\s+")
_TRAILING_MARK = re.compile(r"\s+(?:[①-⑳]|\d{1,2}[.)]|0\d)$")


def _clean(text: str | None) -> str:
    """공백을 하나로 맞추고, 수정안 앞뒤에 남은 목록 번호·글머리표를 뗀다."""
    text = " ".join((text or "").split())
    previous = None
    while text != previous:
        previous = text
        text = _TRAILING_MARK.sub("", _LEADING_MARK.sub("", text))
    return text


# 문제 구간 밖 조각 중 이보다 짧은 것(조사, 문장부호)은 지워져도 따지지 않는다
MIN_KEPT_LENGTH = 4


# 띄어쓰기·기호 빼기 (내용이 남았는지 비교용)
def _squash(text: str) -> str:
    return re.sub(r"[\W_]+", "", text)


def _dropped_parts(sentence: Sentence, result: JudgeResult, revision: str) -> list[str]:
    """원래 문장에서 문제 구간 앞뒤의 내용 중 수정안에 없는 것."""
    start, end = result.span.start - sentence.start, result.span.end - sentence.start
    if not (0 <= start < end <= len(sentence.text)):
        return []
    kept = _squash(revision)
    parts = [sentence.text[:start].strip(), sentence.text[end:].strip()]
    return [part for part in parts if len(_squash(part)) >= MIN_KEPT_LENGTH and _squash(part) not in kept]


_WORD = re.compile(r"[가-힣]{2,}|[A-Za-z]{2,}")


def _repeated_words(original: str, revision: str) -> list[str]:
    """수정안에서 두 번 넘게 나오는 낱말 중 원래 문장보다 더 자주 나오는 것 (예: "체지방 감소 체지방 관리")."""
    words, before = _WORD.findall(revision), _WORD.findall(original)
    return sorted({word for word in words if words.count(word) >= 2 and words.count(word) > before.count(word)})


def _only_product_name(revision: str, product_names: list[str]) -> bool:
    """수정안이 제품명 그대로인지 (띄어쓰기·기호 무시). 위반은 없어도 광고 문구로 쓸 수 없다.
    제품명에 원료 이름이 들어 있는 경우가 많아, 일부만 겹치는 것(예: 원료 이름 해시태그)은 따지지 않는다."""
    text = _squash(revision)
    return bool(text) and any(text == _squash(name) for name in product_names)


def check_revisions(
    sentences: list[Sentence],
    results: dict[str, JudgeResult],
    judge: Judge,
    rewrite: Rewrite,
    product_names: list[str] | None = None,
) -> RevisionStats:
    """results 의 수정안을 다시 검사해서, 통과한 수정안만 남긴다 (results 를 바꾼다)."""
    product_names = product_names or []
    stats = RevisionStats()
    # 1) 같은 문장(공백 무시)은 처음 나온 수정안 하나로 맞춘다
    first: dict[str, tuple[Sentence, str]] = {}
    targets = [s for s in sentences if _clean(results[s.id].revision)]
    for sentence in targets:
        first.setdefault(_key(sentence.text), (sentence, _clean(results[sentence.id].revision)))
    # 원래 문장과 같은 수정안은 고친 것이 아니다
    candidates = {key: revision for key, (_, revision) in first.items() if _key(revision) != key}
    stats.asked = len(first)

    # 2) 수정안 판정. 같은 수정안은 한 번만 묻는다. 문제 구간 밖 내용을 지웠는지도 본다
    verdicts = _judge_unique(judge, list(candidates.values()))
    accepted: dict[str, str] = {}
    failed: dict[str, tuple[str, str]] = {}  # key → (수정안, 통과하지 못한 이유)
    fallback: dict[str, str] = {}  # 위반은 아니고 내용을 지웠거나 검토 필요만 나온 수정안
    for key, revision in candidates.items():
        sentence = first[key][0]
        status, why = verdicts[revision]
        dropped = _dropped_parts(sentence, results[sentence.id], revision)
        repeated = _repeated_words(sentence.text, revision)
        name_only = _only_product_name(revision, product_names)
        notes = [] if status is Status.OK else [why]
        if dropped:
            notes.append(f"원래 문장에서 문제없는 부분({', '.join(dropped)})을 지웠습니다. 그 부분은 그대로 남겨야 합니다.")
        if repeated:
            notes.append(f"같은 말({', '.join(repeated)})을 되풀이해 어색합니다. 자연스러운 한 문장으로 써야 합니다.")
        if name_only:
            notes.append("제품명만 남겨 광고 문구로 쓸 수 없습니다. 원래 문장의 원료·맛·먹는 상황을 살려 써야 합니다.")
        if status is Status.OK and not (dropped or repeated or name_only):
            accepted[key] = revision
            continue
        failed[key] = (revision, " ".join(note for note in notes if note))
        if status in (Status.OK, Status.REVIEW) and not (repeated or name_only):
            fallback[key] = revision
    stats.passed_first = len(accepted)
    stats.failed_reasons = [why for _, why in failed.values()]

    # 3) 통과하지 못한 수정안은 한 번 다시 쓰고 다시 판정한다
    if failed:
        asks = [
            RewriteAsk(
                item_id=f"r{number}",
                original=first[key][0].text,
                original_reason=results[first[key][0].id].reason,
                revision=revision,
                failed_reason=why,
            )
            for number, (key, (revision, why)) in enumerate(failed.items(), start=1)
        ]
        answers = rewrite(asks)
        rewritten = {}
        for ask, key in zip(asks, failed):
            text = _clean(answers.get(ask.item_id))
            if text and _key(text) != key:
                rewritten[key] = text
        second = _judge_unique(judge, list(rewritten.values()))
        for key, revision in rewritten.items():
            # 다시 쓴 것은 판정을 통과하고 되풀이가 없고 제품명뿐이 아니면 쓴다 (내용을 덜 남겼어도 처음 것보다 낫다)
            if (second[revision][0] is Status.OK and not _repeated_words(first[key][0].text, revision)
                    and not _only_product_name(revision, product_names)):
                accepted[key] = revision
                stats.passed_rewrite += 1
        for key, revision in fallback.items():
            if key not in accepted:
                accepted[key] = revision
                stats.kept_first += 1
    stats.dropped = stats.asked - stats.passed_first - stats.passed_rewrite - stats.kept_first

    # 4) 통과한 수정안만 남긴다
    for sentence in targets:
        results[sentence.id] = results[sentence.id].model_copy(update={"revision": accepted.get(_key(sentence.text))})
    logger.info(
        "수정안 다시 검사: 문장 %d, 바로 통과 %d, 다시 써서 통과 %d, 처음 수정안 유지 %d, 뺌 %d",
        stats.asked, stats.passed_first, stats.passed_rewrite, stats.kept_first, stats.dropped,
    )
    return stats


# 같은 수정안은 한 번만 판정
def _judge_unique(judge: Judge, revisions: list[str]) -> dict[str, tuple[Status, str]]:
    unique = list(dict.fromkeys(revisions))
    if not unique:
        return {}
    return dict(zip(unique, judge(unique), strict=True))
