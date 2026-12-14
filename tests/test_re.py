import re

import pytest


def strip_think(text):
    return re.sub(r"<think>.*?(?:</think>|$)", "", text, flags=re.DOTALL | re.IGNORECASE)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("<think>abcd</think>hello", "hello"),
        ("<think>abcd efg", ""),
        ("hello", "hello"),
    ],
)
def test_strip_think(source, expected):
    assert strip_think(source) == expected
