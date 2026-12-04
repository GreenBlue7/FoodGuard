from app.laws import article


def test_조항_뒤에_그_호의_내용을_붙인다():
    assert article(1) == "제8조 제1항 제1호 (질병의 예방·치료에 효능이 있는 것으로 인식할 우려)"


def test_현행법의_모든_호가_있다():
    assert all(article(item).startswith(f"제8조 제1항 제{item}호 (") for item in range(1, 12))
