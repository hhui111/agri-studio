from sichuan_g2p import sichuanize_initials_finals


def test_sichuan_phonology_rewrites_mandarin_pinyin():
    initials, finals = sichuanize_initials_finals(
        ["ch", "zh", "sh", "q", ","],
        ["eng2", "ang1", "ao3", "ian4", ","],
    )
    assert initials == ["c", "z", "s", "q", ","]
    assert finals == ["en3", "ang1", "ao4", "ian2", ","]


def test_illegal_syllable_keeps_original_pinyin():
    from sichuan_g2p import keep_legal_syllables

    new_i, new_f = sichuanize_initials_finals(["t"], ["ing1"])
    assert (new_i, new_f) == (["t"], ["in1"])
    kept_i, kept_f = keep_legal_syllables(["t"], ["ing1"], new_i, new_f, lambda i, f: i + f[:-1] != "tin")
    assert kept_i == ["t"]
    assert kept_f == ["ing1"]


def test_neutral_tone_and_punctuation_stay():
    initials, finals = sichuanize_initials_finals(["", "d"], ["a5", "."])
    assert initials == ["", "d"]
    assert finals == ["a5", "."]
