"""Shared Markdown checks for generated and human-reviewed sections."""

from markdown_it import MarkdownIt
from markdown_it.token import Token


section_parser = MarkdownIt("commonmark")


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
