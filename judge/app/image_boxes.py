"""
화면에 그릴 박스 모양(여백·합치기·자르기)을 원본 이미지 좌표로 만드는 용도. 그리기는 화면(프론트)에서 함.

박스 모양은 11월 실험(data_test/ocr_render_spike.py)에서 정한 것을 따른다:
글자 높이에 맞춘 여백(좌표가 조금 틀려도 글자를 덮음), 이어진 줄은 박스 하나.
"""

APPROVED = "APPROVED"  # 인정받은 기능성 범위라 정상인 문장의 표시 종류

# 여백: 글자 높이에 비례. 최소·최대는 내용 너비 대비 (실험: 내용 너비 2000px 에서 24~60px)
PADDING_RATIO = 0.35
MIN_PADDING_RATIO = 0.012
MAX_PADDING_RATIO = 0.03
MERGE_GAP_RATIO = 1.0  # 한 결과의 줄 사이 간격이 글자 높이 이하면 박스 하나로 합친다


def merge_boxes(boxes: list[list[int]]) -> list[list[int]]:
    # 한 결과의 여러 줄이 이어져 있으면 박스 하나로 합친다
    merged: list[list[int]] = []
    for box in sorted(boxes, key=lambda b: b[1]):
        if merged:
            last = merged[-1]
            if box[1] - last[3] <= MERGE_GAP_RATIO * (box[3] - box[1]):
                merged[-1] = [min(last[0], box[0]), last[1], max(last[2], box[2]), max(last[3], box[3])]
                continue
        merged.append(list(box))
    return merged


def pad_box(box: list[int], content_width: int, line_height: int, neighbors: list[list[int]] = ()) -> list[int]:
    # 글자가 가려지지 않고 좌표가 조금 틀려도 글자를 덮도록, 한 줄 높이에 맞춰 여백을 준다.
    # 단, 바로 위·아래·옆 글자 줄(neighbors)과의 간격 절반까지만. 큰 제목 박스가 밑의 작은 줄을 가로지르지 않게
    padding = int(min(MAX_PADDING_RATIO * content_width, max(MIN_PADDING_RATIO * content_width, line_height * PADDING_RATIO)))
    x1, y1, x2, y2 = box
    top = bottom = left = right = padding
    for nx1, ny1, nx2, ny2 in neighbors:
        # 가운데가 박스 안에 있는 줄은 이 박스에 든 글자라 건너뛴다
        cx, cy = (nx1 + nx2) / 2, (ny1 + ny2) / 2
        if nx1 < x2 and nx2 > x1:  # 가로로 겹치면 위·아래 이웃
            if cy < y1:
                top = min(top, max(0, (y1 - ny2) // 2))
            elif cy > y2:
                bottom = min(bottom, max(0, (ny1 - y2) // 2))
        if ny1 < y2 and ny2 > y1:  # 세로로 겹치면 왼쪽·오른쪽 이웃
            if cx < x1:
                left = min(left, max(0, (x1 - nx2) // 2))
            elif cx > x2:
                right = min(right, max(0, (nx1 - x2) // 2))
    return [x1 - left, y1 - top, x2 + right, y2 + bottom]


def clip_box(box: list[int], width: int, height: int) -> list[int] | None:
    # 이미지 밖으로 나간 부분을 자른다. 남는 넓이가 없으면 None
    x1, y1, x2, y2 = max(0, box[0]), max(0, box[1]), min(width, box[2]), min(height, box[3])
    if x2 <= x1 or y2 <= y1:
        return None
    return [x1, y1, x2, y2]
