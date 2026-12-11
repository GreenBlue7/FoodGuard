"""어떤 모드로 판정할지 + 응답 형식을 4가지(VIOLATION/REVIEW/OK/HOLD)로 나눔. -> 그냥 형식 설정파일"""

import re
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

# API 명세

# 요청·응답 칸 이름을 camelCase로 바꿈 (백엔드와 맞춤)
class ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

# 판정 방식 (서비스는 C, A·B는 평가 비교용)
class Mode(str, Enum):
    A = "A" # 문구만 입력
    B = "B" # 문구 + 사례
    C = "C" # 문구 + 사례 + 제품 정보

# 제품 종류
class ProductType(str, Enum):
    HEALTH_FUNCTIONAL = "HEALTH_FUNCTIONAL"
    FUNCTIONAL_LABELED_FOOD = "FUNCTIONAL_LABELED_FOOD"
    GENERAL_FOOD = "GENERAL_FOOD"
    UNKNOWN = "UNKNOWN"

# 판정 결과 4가지 (위반 / 검토 필요 / 정상 / 판단 보류)
class Status(str, Enum):
    VIOLATION = "VIOLATION"
    REVIEW = "REVIEW"
    OK = "OK"
    HOLD = "HOLD"

# 판매자가 고른 제품 정보 (백엔드가 식약처 등록 정보로 채워 보냄)
class Product(ApiModel):
    type: ProductType
    names: list[str] = []
    approved_functions: list[str] = []
    # 아래는 식약처 I0030 에서 그대로 가져오는 값 (없으면 비워 둔다)
    ingredients: list[str] = []  # 기능성 원료 (RAWMTRL_NM)
    function_source: str = ""  # 원료별로 적힌 기능성 원문 (PRIMARY_FNCLTY)
    cautions: list[str] = []  # 섭취 시 주의사항 (IFTKN_ATNT_MATR_CN)
    intake: str = ""  # 섭취 방법 (NTK_MTHD)
    other_ingredients: list[str] = []  # 기능성 원료 외 원재료 (INDIV·ETC·CAP_RAWMTRL_NM)
    standards: str = ""  # 기준규격, 성분별 표시량 (STDR_STND)

    @field_validator("approved_functions")
    @classmethod
    def _clean_functions(cls, functions: list[str]) -> list[str]:
        return clean_functions(functions)


_LANGUAGE_MARK = re.compile(r"\s*\((?:국문|영문)\)\s*")


def clean_functions(functions: list[str]) -> list[str]:
    """백엔드가 원문을 나누다 생긴 조각을 정리한다.
    개별인정 원료는 원문이 "(국문) (1) … (3) 모발상태(윤기·탄력) 개선… (영문) (1) May help…"처럼 한 줄이라,
    영문 문장이 기능성으로 들어가고 가운뎃점에서 괄호 안이 잘린다 ("모발상태(윤기" / "탄력) 개선…")."""
    cleaned: list[str] = []
    for function in functions:
        text = _LANGUAGE_MARK.sub(" ", function).strip()
        if not re.search(r"[가-힣]", text):
            continue  # 영문 번역
        if cleaned and cleaned[-1].count("(") > cleaned[-1].count(")") and text.count(")") > text.count("("):
            cleaned[-1] = f"{cleaned[-1]}·{text}"  # 가운뎃점에서 잘린 괄호를 다시 붙인다
            continue
        if text not in cleaned:
            cleaned.append(text)
    return cleaned

# /judge 요청
class JudgeRequest(ApiModel):
    request_id: str
    mode: Mode
    product: Product | None = None
    ad_text: str = Field(min_length=1)

# 나눈 문장 하나 (start·end는 원문 글자 위치)
class Sentence(ApiModel):
    id: str
    text: str
    start: int
    end: int

# 문제 구간 (원문 글자 위치)
class Span(ApiModel):
    start: int
    end: int

# 근거로 든 적발 사례
class Evidence(ApiModel):
    id: str
    title: str
    url: str | None = None

# 문장 하나의 판정 결과
class JudgeResult(ApiModel):
    sentence_ids: list[str]
    text: str
    status: Status
    violation_type: str | None = None
    reason: str
    evidence: list[Evidence] = []
    span: Span
    revision: str | None = None

# /judge 응답 전체
class JudgeResponse(ApiModel):
    sentences: list[Sentence]
    results: list[JudgeResult]
    model: str
    kb_version: str
    elapsed_ms: int