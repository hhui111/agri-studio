"""把普通话拼音改成成渝四川话能读出来的声母、韵母和声调。

GPT-SoVITS v3 只有普通话音素。参考音频只能换嗓子，不能换字音。
这里在进模型之前改拼音：平翘舌合并、前后鼻音合并，再把四声换成四川话的高低走向。
模型里没有「低降」「低升」两个独立声调，所以用它已有的调来近似：

- 阴平 55 高平，仍用 1
- 阳平 21 低降，用 3（语流里的低降）
- 上声 53 高降，用 4
- 去声 13 低升，用 2
- 轻声仍用 5
"""

_RETROFLEX = {"zh": "z", "ch": "c", "sh": "s"}
_NASAL = {"ing": "in", "eng": "en"}
_TONE = {"1": "1", "2": "3", "3": "4", "4": "2", "5": "5"}


def sichuanize_initials_finals(initials, finals):
    """initials/finals 与 chinese2 的 pypinyin 结果同形，例如 ch + eng2。"""
    out_initials = []
    out_finals = []
    for initial, final in zip(initials, finals):
        if not final or not final[-1].isdigit():
            out_initials.append(initial)
            out_finals.append(final)
            continue
        base, tone = final[:-1], final[-1]
        out_initials.append(_RETROFLEX.get(initial, initial))
        out_finals.append(_NASAL.get(base, base) + _TONE.get(tone, tone))
    return out_initials, out_finals


def keep_legal_syllables(orig_initials, orig_finals, new_initials, new_finals, legal):
    """改完后模型词表里没有的音节退回原拼音，避免整句合成中断。"""
    kept_initials = []
    kept_finals = []
    for orig_i, orig_f, new_i, new_f in zip(orig_initials, orig_finals, new_initials, new_finals):
        if legal(new_i, new_f):
            kept_initials.append(new_i)
            kept_finals.append(new_f)
        else:
            kept_initials.append(orig_i)
            kept_finals.append(orig_f)
    return kept_initials, kept_finals
