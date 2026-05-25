from tags import normalize_tag, resolve_tags


# normalize_tag
def test_normalize_lowercase():
    assert normalize_tag("ML::Theory") == "ml::theory"


def test_normalize_spaces_to_hyphens():
    assert normalize_tag("causal inference") == "causal-inference"


def test_normalize_preserves_hierarchy():
    assert normalize_tag("ML::Supervised::Regression") == "ml::supervised::regression"


def test_normalize_already_clean():
    assert normalize_tag("ml::theory") == "ml::theory"


# resolve_tags — reuse exact casing from existing collection
def test_resolve_reuses_existing_casing():
    existing = ["ML::Theory", "source::lecture-1"]
    resolved = resolve_tags(["ml::theory"], existing)
    assert resolved == ["ML::Theory"]


def test_resolve_reuses_exact_even_when_candidate_uppercase():
    existing = ["causal-inference::iv"]
    resolved = resolve_tags(["Causal-Inference::IV"], existing)
    assert resolved == ["causal-inference::iv"]


def test_resolve_new_tag_is_normalized():
    resolved = resolve_tags(["New Tag::Sub"], existing_tags=[])
    assert resolved == ["new-tag::sub"]


def test_resolve_mixed_existing_and_new():
    existing = ["ML::Theory"]
    resolved = resolve_tags(["ml::theory", "brand-new"], existing)
    assert resolved == ["ML::Theory", "brand-new"]


def test_resolve_multiple_existing_tags():
    existing = ["ML::Theory", "source::lecture-1", "added::2026-05-24"]
    resolved = resolve_tags(
        ["ML::Theory", "source::lecture-1", "added::2026-05-24"], existing
    )
    assert resolved == ["ML::Theory", "source::lecture-1", "added::2026-05-24"]


def test_resolve_empty_candidates():
    assert resolve_tags([], ["ML::Theory"]) == []


def test_resolve_empty_existing():
    assert resolve_tags(["ML::Theory"], []) == ["ml::theory"]


def test_resolve_dedup_not_performed():
    existing = ["ML::Theory"]
    result = resolve_tags(["ml::theory", "ml::theory"], existing)
    assert result == ["ML::Theory", "ML::Theory"]
