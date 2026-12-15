"""Shared Markdown checks and source formatting for reviewed articles."""

import re
from collections.abc import Callable, Iterator

from markdown_it import MarkdownIt
from markdown_it.rules_inline import StateInline, autolink, link
from markdown_it.token import Token

from .models import EvidenceItem


section_parser = MarkdownIt("commonmark")
_MARKDOWN_LABEL_CHARACTERS = re.compile(r"([\\\[\]*_`<>&~])")
_GENERIC_CITATION = re.compile(r"(?:source|reference|citation)(?:\s+\d+)?", re.IGNORECASE)


def _track_link(rule: Callable[[StateInline, bool], bool]) -> Callable[[StateInline, bool], bool]:
    """Keep the inline source span so exports can edit links without reformatting Markdown."""
    def tracked(state: StateInline, silent: bool) -> bool:
        start, token_count = state.pos, len(state.tokens)
        if not rule(state, silent):
            return False
        if not silent:
            opened = next(token for token in state.tokens[token_count:] if token.type == "link_open")
            label = ""
            if rule is link:
                end = state.md.helpers.parseLinkLabel(state, start, True)
                label = state.src[start + 1:end]
            opened.meta["source_span"] = (start, state.pos, label)
        return True

    return tracked


_export_parser = MarkdownIt("commonmark", {"store_labels": True, "inline_definitions": True})
_export_parser.inline.ruler.at("link", _track_link(link))
_export_parser.inline.ruler.at("autolink", _track_link(autolink))


def link_destinations(tokens: list[Token]) -> Iterator[str]:
    """Yield actual links, ignoring URLs in code and images."""
    for token in tokens:
        for child in token.children or []:
            if child.type == "link_open" and (href := child.attrGet("href")):
                yield href


def _line_offsets(markdown: str) -> list[int]:
    return [0, *(match.end() for match in re.finditer("\n", markdown)), len(markdown)]


def _inline_positions(token: Token, markdown: str, lines: list[int]) -> list[int]:
    """Map parser content back to the original lines, including quote and list prefixes."""
    positions = []
    for row, line in enumerate(token.content.split("\n"), start=token.map[0]):
        raw = markdown[lines[row]:lines[row + 1]]
        column = raw.find(line)
        if column < 0:
            return []
        start = lines[row] + column
        positions.extend(range(start, start + len(line) + 1))
    return positions


def _apply_edits(markdown: str, edits: list[tuple[int, int, str]]) -> str:
    for start, end, replacement in sorted(edits, reverse=True):
        markdown = markdown[:start] + replacement + markdown[end:]
    return markdown


def _remove_unused_citation_definitions(markdown: str, cited: dict[str, int]) -> str:
    """Remove consumed reference definitions, keeping any still used by images or links."""
    tokens = _export_parser.parse(markdown)
    used = {child.meta.get("label") for token in tokens for child in token.children or []
            if child.type in {"link_open", "image"}}
    lines = _line_offsets(markdown)
    return _apply_edits(markdown, [
        (lines[token.map[0]], lines[token.map[1]], "")
        for token in tokens if token.type == "definition" and token.map
        and token.meta["url"] in cited and token.meta["id"] not in used
    ])


def append_cited_sources(markdown: str, evidence: list[EvidenceItem]) -> str:
    """Replace approved source links with numbered citations and list linked titles last."""
    approved: dict[str, EvidenceItem] = {}
    for item in evidence:
        if item.url.lower().startswith(("http://", "https://")):
            approved.setdefault(section_parser.normalizeLink(item.url), item)
    if not approved:
        return markdown

    original = markdown
    markdown = markdown.replace("\r\n", "\n").replace("\r", "\n")
    lines = _line_offsets(markdown)
    tokens = _export_parser.parse(markdown)
    cited: dict[str, int] = {}
    edits = []
    for index, token in enumerate(tokens):
        if token.type != "inline" or not token.map:
            continue
        links = [(child.attrGet("href"), child.meta["source_span"]) for child in token.children or []
                 if child.type == "link_open" and child.attrGet("href") in approved]
        if not links or not (positions := _inline_positions(token, markdown, lines)):
            continue

        remaining = token.content
        for _, (start, end, _) in reversed(links):
            remaining = remaining[:start] + remaining[end:]
        standalone = tokens[index - 1].type == "paragraph_open" and not remaining.strip(" \t\n,;()")
        markers = []
        for url, (start, end, label) in links:
            number = cited.setdefault(url, len(cited) + 1)
            marker = rf"\[{number}\]"
            if standalone:
                markers.append(marker)
            else:
                label = " ".join(label.split())
                show_label = label and not label.lower().startswith(("http://", "https://")) and not _GENERIC_CITATION.fullmatch(label)
                text = f"{label} {marker}" if show_label else marker
                edits.append((positions[start], positions[end - 1] + 1, text))
        if standalone:
            start = positions[0]
            text = " ".join(dict.fromkeys(markers))
            if token.level == 1 and index >= 3 and tokens[index - 2].type == "paragraph_close":
                start = len(markdown[:start].rstrip())
                text = " " + text
            edits.append((start, positions[len(token.content) - 1] + 1, text))

    if not cited:
        return original
    markdown = _remove_unused_citation_definitions(_apply_edits(markdown, edits), cited)
    entries = []
    for url, number in cited.items():
        item = approved[url]
        title = " ".join(item.title.split()) or item.url
        label = _MARKDOWN_LABEL_CHARACTERS.sub(r"\\\1", title)
        entries.append(f"{number}. [{label}](<{url}>)")
    return markdown.rstrip() + "\n\n## Sources\n\n" + "\n".join(entries) + "\n"


def has_section_body(tokens: list[Token]) -> bool:
    """Exclude headings, images, and standalone citations from draft content."""
    in_heading = False
    for token in tokens:
        if token.type == "heading_open":
            in_heading = True
        elif token.type == "heading_close":
            in_heading = False
        elif token.type in ("fence", "code_block") and token.content.strip():
            return True
        elif token.type == "inline" and not in_heading:
            in_link = False
            for child in token.children or []:
                if child.type == "link_open":
                    in_link = True
                elif child.type == "link_close":
                    in_link = False
                elif not in_link and (
                    (child.type == "text" and any(char.isalnum() for char in child.content))
                    or (child.type == "code_inline" and child.content.strip())
                ):
                    return True
    return False
