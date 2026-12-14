"""Display-only subtitle typography; narration/source punctuation stays intact."""

import re
import unicodedata

# Percent signs and decimals carry meaning and remain intact. An opening
# bracket/quote travels with the following word, never alone at a line end.
LINE_END_PUNCTUATION = "，。！？；：、,.!?;:…—"


def tokens(text):
    result = []
    prefix = ""
    for token in re.findall(r"[+-]?\d+(?:[.,:/~–—-]\d+)*(?:[%％])?|.", text, re.S):
        if token in "（(【[《〈「『“‘":
            prefix += token
        else:
            result.append(prefix + token)
            prefix = ""
    if prefix:
        result.append(prefix)
    return result


def _trim_one_line(line):
    while line and (
        line[-1].isspace()
        or (unicodedata.category(line[-1]).startswith("P") and line[-1] not in "%％")
    ):
        line = line[:-1]
    return line


def trim_line_end(text):
    if not text:
        return text
    return "\n".join(_trim_one_line(l) for l in text.splitlines())


def punctuation_clauses(text):
    """Keep pause marks in raw chunks so their timing weight is not lost."""
    clauses = []
    clause = ""
    boundary = False
    stops = "，。！？；：、,.!?;:\n…"
    closers = "）)】]》〉」』”’"
    for token in tokens(text):
        if boundary and token not in stops + closers and not token.isspace():
            clauses.append(clause)
            clause = ""
            boundary = False
        clause += token
        if token in stops:
            boundary = True
    if clause:
        clauses.append(clause)
    return clauses


def wrap_line(text, measure=len, width=17):
    """Width fallback within one punctuation-delimited phrase."""
    chunks = []
    line = ""
    for token in tokens(text):
        closing = (
            len(token) == 1
            and unicodedata.category(token).startswith("P")
            and token not in "%％（(【[《〈「『“‘"
        )
        if line and measure(line + token) > width and not closing:
            chunks.append(line)
            line = ""
        line += token
    if line:
        chunks.append(line)
    return chunks


def wrap_subtitle(text, measure=len, width=32):
    """Punctuation first; width is only a ceiling for unusually long phrases.
    Packs up to 2 lines per chunk for simultaneous display."""
    line_limit = width // 2 + 2
    raw_lines = []
    for clause in punctuation_clauses(text):
        raw_lines.extend(wrap_line(clause, measure, line_limit))

    chunks = []
    current_lines = []
    current_len = 0
    for line in raw_lines:
        L = measure(line)
        if current_lines and (len(current_lines) >= 2 or current_len + L > width):
            chunks.append("\n".join(current_lines))
            current_lines = []
            current_len = 0
        current_lines.append(line)
        current_len += L
    if current_lines:
        chunks.append("\n".join(current_lines))
    return chunks


def timed_subtitles(text, start, end, width=32):
    """短视频字幕按标点断句算法（严格保护词语不被腰斩拆散）：
    1. 纯粹按自然标点符号（逗号、句号、感叹号、问号、分号）进行完整断句；
    2. 绝不在词语内部机械对半折行或拆字，彻底保障词意连贯与专业名词完整；
    3. 逐句按字数比例在整段音频区间内自然分布时间戳。
    """
    import re
    # 按照标点符号完整拆分为独立自然句（保留标点）
    raw_clauses = [p.strip() for p in re.split(r"([，,；;！!？?。\n])", text) if p.strip()]
    merged = []
    i = 0
    while i < len(raw_clauses):
        cl = raw_clauses[i]
        if i + 1 < len(raw_clauses) and raw_clauses[i + 1] in "，,；;！!？?。\n":
            cl += raw_clauses[i + 1]
            i += 1
        # 去掉首尾多余空白，但保留有意义的字
        if cl:
            merged.append(cl)
        i += 1

    if not merged:
        merged = [text]

    fine_units = merged

    total_chars = sum(max(1, len(u)) for u in fine_units)
    dur = end - start
    cursor = start
    result = []
    for i, u in enumerate(fine_units):
        if i == len(fine_units) - 1:
            stop = end
        else:
            stop = cursor + dur * (max(1, len(u)) / max(1, total_chars))
        result.append((cursor, stop, u))
        cursor = stop
    return result

