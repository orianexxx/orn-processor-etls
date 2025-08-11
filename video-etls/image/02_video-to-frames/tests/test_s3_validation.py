import pytest

from src.main import validate_platform_code, parse_platform_code_from_input_key


def test_validate_platform_code_valid():
    p, c = validate_platform_code("instagram", "C_2tlNVJHjo")
    assert p == "instagram"
    assert c == "C_2tlNVJHjo"


def test_validate_platform_code_invalid_platform():
    with pytest.raises(ValueError):
        validate_platform_code("invalid_platform", "code")


def test_parse_input_key_valid():
    p, c = parse_platform_code_from_input_key("instagram/C_2tlNVJHjo/video.mp4")
    assert p == "instagram"
    assert c == "C_2tlNVJHjo"


def test_parse_input_key_invalid():
    with pytest.raises(ValueError):
        parse_platform_code_from_input_key("badformat.mp4")
