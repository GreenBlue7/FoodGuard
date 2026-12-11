"""
이미지 검사(/judge/image) 요청·응답 형식. 판정 부분은 /judge와 같고 이미지·위치 칸만 더함.

위치는 모두 올린 원본 이미지의 픽셀 좌표다 (휴대폰 사진의 회전 정보를 반영한 방향).
박스는 화면에서 그린다. 화면 크기에 맞추려면 좌표에 (화면 너비 / ImageInfo.width) 를 곱한다.
"""

from app.schemas import ApiModel, JudgeResult, Mode, Product, Sentence


class ImageJudgeRequest(ApiModel):
    # /judge 요청에서 adText 만 빠진 것. 글자는 이미지에서 읽는다
    request_id: str
    mode: Mode
    product: Product | None = None


# 올린 이미지 한 장의 정보
class ImageInfo(ApiModel):
    index: int  # 올린 순서 (0부터, 위→아래)
    width: int  # 원본 픽셀 크기
    height: int


# 판정 결과의 위치 (몇 번째 이미지의 어느 박스)
class Location(ApiModel):
    image: int  # ImageInfo.index
    box: list[int]  # [왼쪽 x, 위 y, 오른쪽 x, 아래 y]


class ImageJudgeResult(JudgeResult):
    # 화면에 표시할 종류: VIOLATION(위반), REVIEW(검토 필요), APPROVED(인정 기능성 범위라 정상). 그 밖의 OK 는 None
    mark: str | None = None
    # 박스에 붙일 번호. 같은 표시·같은 문제 문구면 같은 번호 (위치는 여러 개). mark 가 None 이면 None
    number: int | None = None
    # 이 판정의 위치. mark 가 있으면 여백을 넣어 바로 그릴 수 있는 박스, 없으면 해당 줄 위치. 여러 줄·여러 이미지면 여러 개
    locations: list[Location] = []


class ExcludedLine(ApiModel):
    """판정에서 뺀 줄. reason: NOTICE(영양정보·판매원 같은 안내 문구), SMALL(포장 사진 속 작은 글자)."""

    text: str
    reason: str
    image: int
    box: list[int]


class UnreadRegion(ApiModel):
    """끝내 글자를 읽지 못한 세로 구간. 이 구간의 문구는 판정에 들어가지 않았다."""

    image: int
    top: int
    bottom: int


# /judge/image 응답 전체
class ImageJudgeResponse(ApiModel):
    images: list[ImageInfo]
    ad_text: str  # 이미지에서 읽어 판정에 넣은 전체 글자. sentences·span 위치는 이 글자 기준
    sentences: list[Sentence]
    results: list[ImageJudgeResult]
    excluded_lines: list[ExcludedLine]
    unread_regions: list[UnreadRegion]
    model: str
    ocr_model: str
    kb_version: str
    elapsed_ms: int
