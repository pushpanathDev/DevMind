"""Turn model-specific citation markers into [file:start-end] citations.

gpt-oss cites with its own markers ("【5†L1177-L1185】", "【2†source】") or with
the labels of the RAG context blocks ("Context 7"). The UI only links
[file:start-end], so both are rewritten against the sources the model saw.

`sources` is 1-based by position: sources[n-1] lists the (file, start, end)
locations behind marker n (one per RAG context block). Markers that point at nothing are removed.
"""

from __future__ import annotations

import logging
import re

from ..retrieval.chunk_cut import number_lines

logger = logging.getLogger("devmind.llm.citations")

Source = tuple[str, int, int]

# A real file location: a path with a folder, or a name with a code extension.
# Chunk names like "StateGraph.compile:1177-1236" must not match.
_CODE_EXT = r"(?:py|pyi|js|jsx|ts|tsx|go|rs|java|rb|kt|cs|cpp|cc|c|h|hpp|php|swift|scala|md|toml|json|ya?ml)"
_FILE_PATTERN = rf"((?:[\w.-]+/)+[\w.-]+\.\w+|[\w-]+\.{_CODE_EXT})"
FILE_LOCATION_PATTERN = _FILE_PATTERN + r":(\d+)-(\d+)"

_SYMBOL_CITE_RE = re.compile(r"\[([A-Za-z_][\w.]*):(\d+)-(\d+)\]")
_CONTEXT_RE = re.compile(
    r"(\s*)\(?\b(?:Context|CONTEXT|Source|SOURCE)[\s  ]+(\d+)\)?"
)
# "source 3", "(source 3)" and "source 9/10" in prose, but not "open-source 3" or "source 3.11".
_PROSE_SOURCE_RE = re.compile(
    r"[(\[](source +\d+(?:/\d+)*)[)\]]|(?<![\w-])(source +\d+(?:/\d+)*)(?![\w/]|[.:-]\d)", re.I
)
# `[f:a-b]`, `[f:a]` or `f:a-b`: inline code that holds only one citation.
_CODE_CITE_RE = re.compile(r"`+\s*\[?(" + _FILE_PATTERN + r":\d+(?:\s*[-–]\s*\d+)?)\]?\s*`+")
# Markers the model invents. Seen so far: 【5†L1177-L1185】 【2†source】 【Source 2】
# 【3:1-22】 【1:~600-610】 【[f:a-b]】 【f:a-b】 【[f:a-b]:c-d】 [source 1: f:a-b]
# [source 3:c-d] [[f:a-b]†c-d] [[f:a-b]:c-d] [3:c-d]. Each is resolved by _resolve_marker.
_FULLWIDTH_MARK_RE = re.compile(r"(\s*)【([^】]{1,200})】")
_DOUBLE_MARK_RE = re.compile(r"(\s*)\[(\[[^\[\]]+\][^\[\]]{0,40})\]")
_SOURCE_MARK_RE = re.compile(r"(\s*)\[(\s*source\s*\d+(?![\d/])[^\[\]]{0,80})\]", re.I)
_BARE_SOURCE_RE = re.compile(r"\s*\[source\]", re.I)
# [3:2503-2506]: context block 3, those lines.
_NUMBER_MARK_RE = re.compile(r"(\s*)\[(\d{1,3}\s*:\s*L?\d+(?:\s*[-–]\s*L?\d+)?)\]")
# [`f:a-b`](#source-1): a markdown link whose text is the citation.
_MD_LINK_CITE_RE = re.compile(r"\[`?" + FILE_LOCATION_PATTERN + r"`?\]\([^)\s]*\)")
# [source 1: `f:a-b`]: backticks around the location inside a marker.
_MARK_TICKS_RE = re.compile(r"([\[【][^`\[\]【】]{0,40})`(" + FILE_LOCATION_PATTERN + r")`(?=[^`\[\]【】]{0,40}[\]】])")
_MARK_LOCATION_RE = re.compile(FILE_LOCATION_PATTERN)
_MARK_NUMBER_RE = re.compile(r"\s*(?:source|context)?\s*(\d+)", re.I)
_MARK_LINES_RE = re.compile(r"L?(\d+)(?:\s*[-–]\s*L?(\d+))?")
# Invisible or look-alike characters in model output (zero-width spaces,
# narrow no-break spaces, no-break hyphens) that break the patterns above.
_NORMALIZE = {0x200B: None, 0x200C: None, 0x200D: None, 0xFEFF: None,
              0x202F: " ", 0x00A0: " ", 0x2011: "-"}


def _cite(candidates: list[Source], first: int | None = None, last: int | None = None) -> str:
    """[file:start-end] for the lines first to last of a source, or for the whole source."""
    if first is None:
        path, start, end = candidates[0]
        return f"[{path}:{start}-{end}]"
    last = last or first
    for path, start, end in candidates:
        if start <= first <= end:  # line numbers of the file
            if last < first:
                last = first
            last = min(last, end)
            return f"[{path}:{first}-{last}]"
    path, start, end = candidates[0]  # otherwise: line numbers counted from the start of the block
    first = start + first - 1
    last = start + last - 1
    if first > end:
        return f"[{path}:{start}-{end}]"
    return f"[{path}:{first}-{min(last, end)}]"


def _source(number: str, sources: list[list[Source]]) -> list[Source]:
    """The locations of source `number` (the first is 1), or [] if there is no such source."""
    index = int(number) - 1
    if 0 <= index < len(sources):
        return sources[index]
    return []


def _resolve_marker(marker: str, sources: list[list[Source]]) -> str:
    """The text inside a marker -> [file:start-end], or "" when it points at nothing."""
    location = _MARK_LOCATION_RE.search(marker)
    if location:
        path = location.group(1)
        start = int(location.group(2))
        end = int(location.group(3))
        lines = _MARK_LINES_RE.search(marker[location.end():])
        if lines and start <= int(lines.group(1)) <= end:      # [f:a-b]:c-d: the lines c-d
            first = int(lines.group(1))
            last = max(int(lines.group(2) or first), first)
            return f"[{path}:{first}-{min(last, end)}]"
        return f"[{path}:{start}-{end}]"

    number = _MARK_NUMBER_RE.match(marker)
    if not number:
        return ""
    candidates = _source(number.group(1), sources)
    if not candidates:
        return ""
    lines = _MARK_LINES_RE.search(marker[number.end():])
    if lines:
        return _cite(candidates, int(lines.group(1)), int(lines.group(2) or lines.group(1)))
    return _cite(candidates)


def _file_with_lines(first: int, last: int, sources: list[list[Source]]) -> str:
    """The file of the source with exactly these lines, else of one that holds the first line, else ""."""
    holds_first = ""
    for candidates in sources:
        for path, start, end in candidates:
            if (start, end) == (first, last):
                return path
            if not holds_first and start <= first <= end:
                holds_first = path
    return holds_first


def fix_citations(text: str, sources: list[list[Source]]) -> str:
    """Rewrite every marker outside code as [file:start-end]."""
    text = text.translate(_NORMALIZE)

    # The functions that re.sub calls: each gets a match and returns its new text.
    def marker(match: re.Match) -> str:
        cite = _resolve_marker(match.group(2), sources)
        return f"{match.group(1)}{cite}" if cite else ""

    def context(match: re.Match) -> str:
        candidates = _source(match.group(2), sources)
        return f"{match.group(1)}{_cite(candidates)}" if candidates else ""

    def prose_source(match: re.Match) -> str:
        cites = []
        for number in re.findall(r"\d+", match.group(0)):
            candidates = _source(number, sources)
            if not candidates:
                return match.group(0)
            cites.append(_cite(candidates))
        return " ".join(cites)

    def symbol_cite(match: re.Match) -> str:
        """[StateGraph.compile:1177-1236] -> the source file with those lines."""
        if re.fullmatch(FILE_LOCATION_PATTERN, match.group(0)[1:-1]):
            return match.group(0)
        first = int(match.group(2))
        last = int(match.group(3))
        path = _file_with_lines(first, last, sources)
        return f"[{path}:{first}-{last}]" if path else match.group(0)

    def fix_marks(part: str) -> str:
        # The order matters: whole markers first. A later pattern would match only
        # a piece of them, like "source 3" in "[source 3: f:a-b]".
        part = _FULLWIDTH_MARK_RE.sub(marker, part)
        for _ in range(3):            # [[[f:a-b]]] loses one bracket pair per pass
            part = _DOUBLE_MARK_RE.sub(marker, part)
        part = _SOURCE_MARK_RE.sub(marker, part)
        part = _PROSE_SOURCE_RE.sub(prose_source, part)
        part = _NUMBER_MARK_RE.sub(marker, part)
        part = _BARE_SOURCE_RE.sub("", part)
        part = _CONTEXT_RE.sub(context, part)
        return _SYMBOL_CITE_RE.sub(symbol_cite, part)

    def fix_line(line: str) -> str:
        line = _MD_LINK_CITE_RE.sub(r"[\1:\2-\3]", line)
        line = _MARK_TICKS_RE.sub(r"\1\2", line)
        parts = _INLINE_CODE_RE.split(line)
        for i in range(0, len(parts), 2):      # the odd parts are inline code
            parts[i] = fix_marks(parts[i])
        for i in range(1, len(parts), 2):
            match = _CODE_CITE_RE.fullmatch(parts[i])
            if match:                          # only a citation: no code
                parts[i] = f"[{match.group(1)}]"
        return "".join(parts)

    return _change_prose(text, fix_line)


# ─── Unknown file paths ───────────────────────────────────────────────────────
# The model sometimes names a plausible file that does not exist (run 7:
# "libs/langgraph/langgraph/pregel.py" instead of pregel/main.py).

_ANSWER_PATH_RE = re.compile(
    r"(?:[\w.-]+/)+[\w-]+\.(?:py|pyi|js|jsx|ts|tsx|go|rs|java|rb|kt|cs|cpp|cc|c|h|hpp|php|swift|scala)\b"
)


def flag_unknown_files(text: str, known_files: set[str]) -> str:
    """Mark file paths that are not in the repo (each path flagged once)."""
    if not known_files:
        return text

    def is_known(path: str) -> bool:
        """True for a path of the repo, also when its first folders are left out."""
        for known in known_files:
            if known == path or known.endswith("/" + path):
                return True
        return False

    # A path with a dropped folder is replaced by the real path when its file name is unique.
    by_name: dict[str, list[str]] = {}
    for known in known_files:
        by_name.setdefault(known.rsplit("/", 1)[-1], []).append(known)
    for path in set(_ANSWER_PATH_RE.findall(text)):
        if is_known(path):
            continue
        same_name = by_name.get(path.rsplit("/", 1)[-1], [])
        if len(same_name) == 1:
            text = re.sub(r"(?<![\w./-])" + re.escape(path) + r"(?![\w/-])", same_name[0], text)
    flagged: set[str] = set()
    pieces = []
    done = 0          # the text up to here is in pieces
    for match in _ANSWER_PATH_RE.finditer(text):
        path = match.group(0)
        if path in flagged or is_known(path):
            continue
        end = match.end()
        if text[end:end + 1] == "`":
            end += 1
        pieces.append(text[done:end] + " (not found in this repo)")
        done = end
        flagged.add(path)
    if flagged:
        logger.info("Flagged %d file path(s) not in the repo: %s", len(flagged), sorted(flagged))
    return "".join(pieces) + text[done:]


# ─── Final text: code blocks are left alone ───────────────────────────────────

_FENCE_RE = re.compile(r"^\s*(?:(?:[-*+>]|\d+\.)\s+)*(`{3,}|~{3,})[^`]*$")
_INLINE_CODE_RE = re.compile(r"(`+[^`]*`+)")
_BR_RE = re.compile(r"\s*<br\s*/?>\s*", re.I)
_RANGE_RE = re.compile(r"(?<![\w./@+-])([\w.@+-][\w./@+-]*):(\d+)(?:\s*[-–]\s*(\d+))?(?![\w:.]*\d)")


def _change_prose(text: str, change) -> str:
    """Apply change(line) to every line outside fenced code blocks."""
    out = []
    fence = ""
    for line in text.split("\n"):
        match = _FENCE_RE.match(line)
        if fence:
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
        elif match:
            fence = match.group(1)
        else:
            line = change(line)
        out.append(line)
    return "\n".join(out)


def remove_br(text: str) -> str:
    """<br> becomes a space in a table row and a new line elsewhere; code is left alone."""
    def change(line: str) -> str:
        new = " " if line.lstrip().startswith("|") else "\n"
        parts = _INLINE_CODE_RE.split(line)
        for i in range(0, len(parts), 2):      # the odd parts are inline code
            parts[i] = _BR_RE.sub(new, parts[i])
        return "".join(parts)

    return _change_prose(text, change)


def _fit_range(shown: list[tuple[int, int]], first: int, last: int) -> tuple[int, int]:
    """The cited lines cut to the lines shown, or the nearest shown range when none was shown."""
    joined: list[tuple[int, int]] = []         # chunks that overlap or touch count as one range
    for start, end in sorted(shown):
        if joined and start <= joined[-1][1] + 1:
            joined[-1] = (joined[-1][0], max(joined[-1][1], end))
        else:
            joined.append((start, end))
    best = None
    for start, end in joined:
        cut_first = max(first, start)
        cut_last = min(last, end)
        if cut_first <= cut_last and (best is None or cut_last - cut_first > best[1] - best[0]):
            best = (cut_first, cut_last)
    if best:
        return best

    def distance(shown_range: tuple[int, int]) -> int:
        """Lines between the citation and a shown range."""
        start, end = shown_range
        return max(start - last, first - end)

    return min(shown, key=distance)


def _signature_end(lines: list[tuple[int | None, str]]) -> int | None:
    """Index of the line that ends the signature, or None if lines were left out before it."""
    depth = 0      # open brackets
    for i, (number, text) in enumerate(lines):
        if number is None:
            return None
        depth += text.count("(") + text.count("[") - text.count(")") - text.count("]")
        if depth <= 0 and text.rstrip().endswith((":", "{")):
            return i
    return len(lines) - 1


def _docstring_end(lines: list[tuple[int | None, str]], start: int) -> int | None:
    """Number of the last line of the docstring at index start, or None without one or if its end is not shown."""
    if start >= len(lines) or lines[start][0] is None:
        return None
    number, text = lines[start]
    opener = text.strip()[:3]
    if opener == "/**":
        closer = "*/"
    elif opener in ('"""', "'''"):
        closer = opener
    else:
        return None
    if closer in text.strip()[3:]:
        return number
    for number, text in lines[start + 1:]:
        if number is None:
            return None
        if closer in text:
            return number
    return None


def _head_end(part) -> int:
    """The last line of the signature and docstring of a code part; its first line if they are not shown."""
    lines = number_lines(part.code, part.start_line, part.end_line)
    signature_end = _signature_end(lines)
    if signature_end is None:
        return part.start_line
    docstring_end = _docstring_end(lines, signature_end + 1)
    if docstring_end is not None:
        return docstring_end
    return lines[signature_end][0]


def widen_part_citations(text: str, parts: list) -> str:
    """A citation inside the signature or docstring of a main code part gets the whole function."""
    heads = []
    for part in parts:
        heads.append((part, _head_end(part)))

    def widen(match: re.Match) -> str:
        first = int(match.group(2))
        last = max(first, int(match.group(3) or first))
        for part, head_end in heads:
            if match.group(1) == part.file_path and part.start_line <= first and last <= head_end:
                return f"{part.file_path}:{part.start_line}-{part.end_line}"
        return match.group(0)

    return _change_prose(text, lambda line: _RANGE_RE.sub(widen, line))


def fit_citations(text: str, sources: list[list[Source]]) -> str:
    """Move cited lines that the model was not shown to the lines it was shown of that file."""
    by_file: dict[str, list[tuple[int, int]]] = {}
    for group in sources:
        for path, start, end in group:
            by_file.setdefault(path, []).append((start, end))

    def fit(match: re.Match) -> str:
        path = match.group(1)
        files = []
        for shown in by_file:
            # The model may drop the first folders of a path or put one in front.
            if shown == path or shown.endswith("/" + path) or path.endswith("/" + shown):
                files.append(shown)
        if path in by_file:
            files = [path]
        if len(files) != 1:       # not shown, or a short name that fits several files
            return match.group(0)
        first = int(match.group(2))
        last = max(first, int(match.group(3) or first))
        first, last = _fit_range(by_file[files[0]], first, last)
        if len(path) > len(files[0]):
            path = files[0]
        return f"{path}:{first}-{last}"

    return _change_prose(text, lambda line: _RANGE_RE.sub(fit, line))
