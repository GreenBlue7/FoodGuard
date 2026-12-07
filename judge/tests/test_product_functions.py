"""백엔드가 기능성 원문을 나누다 생긴 조각 정리."""

from app.schemas import Product, ProductType


def test_영문_번역과_국문영문_표시는_빼고_잘린_괄호는_붙인다():
    product = Product(type=ProductType.HEALTH_FUNCTIONAL, approved_functions=[
        "피부보습",
        "모발상태(윤기",
        "탄력) 개선에 도움을 줄 수 있음 (영문)",
        "May help to maintain skin moisturizing",
        "elasticity)",
        "정상적인 면역기능에 필요",
    ])
    assert product.approved_functions == ["피부보습", "모발상태(윤기·탄력) 개선에 도움을 줄 수 있음", "정상적인 면역기능에 필요"]


def test_제대로_나뉜_목록은_그대로():
    functions = ["체지방 감소에 도움을 줄 수 있음", "혈중 콜레스테롤 개선(HDL)에 도움을 줄 수 있음"]
    assert Product(type=ProductType.HEALTH_FUNCTIONAL, approved_functions=functions).approved_functions == functions
