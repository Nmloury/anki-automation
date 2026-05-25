def normalize_tag(tag: str) -> str:
    """Lowercase, preserve :: hierarchy, replace spaces with hyphens."""
    return tag.lower().replace(" ", "-")


def resolve_tags(candidate_tags: list[str], existing_tags: list[str]) -> list[str]:
    """
    Match each candidate case-insensitively against existing_tags.
    On match: adopt the existing tag's exact casing.
    On no match: normalize and use as new.
    """
    existing_lower: dict[str, str] = {t.lower(): t for t in existing_tags}
    return [
        existing_lower.get(tag.lower(), normalize_tag(tag))
        for tag in candidate_tags
    ]
