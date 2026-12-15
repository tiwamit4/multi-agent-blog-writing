from blog_writer.models import EvidenceItem
from blog_writer.section_markdown import append_cited_sources, link_destinations, section_parser


def test_sources_use_linked_titles_in_first_citation_order():
    first = EvidenceItem(title="Policy *brief* [2026]\nupdate", url="https://example.org/brief_(2026)")
    second = EvidenceItem(title="Trade statistics", url="https://example.org/statistics")
    unused = EvidenceItem(title="Unused", url="https://example.org/unused")
    body = (
        f"The [first brief][first] and [statistics]({second.url}) cover the change.\n\n"
        f"See [the brief again](<{first.url}>) and [an unapproved link](https://elsewhere.example/).\n\n"
        f"[first]: <{first.url}>\n"
    )

    result = append_cited_sources(body, [second, unused, first, first])
    article, sources = result.split("\n\n## Sources\n\n")
    assert article == (
        r"The first brief \[1\] and statistics \[2\] cover the change." "\n\n"
        r"See the brief again \[1\] and [an unapproved link](https://elsewhere.example/)."
    )
    assert sources.splitlines() == [
        rf"1. [Policy \*brief\* \[2026\] update](<{first.url}>)",
        f"2. [Trade statistics](<{second.url}>)",
    ]
    assert list(link_destinations(section_parser.parse(sources))) == [first.url, second.url]


def test_sources_are_omitted_when_approved_urls_only_appear_in_code_or_images():
    item = EvidenceItem(title="Example source", url="https://example.org/source")
    markdown = f"# Article\n\n`[Example]({item.url})`\n\n![Illustration]({item.url})\n"
    assert append_cited_sources(markdown, [item]) == markdown


def test_standalone_source_links_fold_into_the_preceding_paragraph():
    first = EvidenceItem(title="Official report", url="https://example.org/report")
    second = EvidenceItem(title="Trade data", url="https://example.org/data")
    markdown = (
        "## Section\n\nThe policy changes next year.\n\n"
        f"[Official report](<{first.url}>) [Trade data](<{second.url}>)\n\n"
        f"> The report agrees ([Source]({first.url})).\n\n"
        f"- Confirm with <{second.url}>.\n"
    )
    article, sources = append_cited_sources(markdown, [first, second]).split("\n\n## Sources\n\n")
    assert article == (
        "## Section\n\n" r"The policy changes next year. \[1\] \[2\]" "\n\n"
        r"> The report agrees (\[1\])." "\n\n"
        r"- Confirm with \[2\]."
    )
    assert sources.count(first.url) == sources.count(second.url) == 1


def test_citation_rewrite_leaves_code_and_image_references_unchanged():
    item = EvidenceItem(title="Official report", url="https://example.org/report")
    code = f"\n\n`[Source]({item.url})`\n\n```md\n[Source]({item.url})\n```\n"
    image = f"\n![Diagram][shared]\n\n[shared]: <{item.url}>\n"
    markdown = "This is documented in [Source][shared]." + code + image
    article, _ = append_cited_sources(markdown, [item]).split("\n\n## Sources\n\n")
    assert article == (r"This is documented in \[1\]." + code + image).rstrip()
