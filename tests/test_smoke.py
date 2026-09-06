# tests/test_smoke.py
def test_пакет_импортируется():
    import pult

    assert pult.__name__ == "pult"
