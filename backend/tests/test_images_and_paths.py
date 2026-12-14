from __future__ import annotations

from io import BytesIO
from unittest.mock import Mock
from PIL import Image

import pytest

from blog_writer import images as image_module
from blog_writer.images import decide_images, validate_image_plan
from blog_writer.models import GlobalImagePlan, ImageSpec


def image_spec(**overrides) -> ImageSpec:
    values = {
        "placeholder": "[[IMAGE_1]]",
        "filename": "architecture.png",
        "alt": "Architecture diagram",
        "caption": "Request flow",
        "prompt": "Draw a technical request-flow diagram",
        "size": "1536x1024",
        "quality": "high",
    }
    values.update(overrides)
    return ImageSpec(**values)


def test_image_plan_accepts_only_placeholder_insertions() -> None:
    original = "# Article\n\n## Architecture\n\nExplanation."
    valid = GlobalImagePlan(
        md_with_placeholders=(
            "# Article\n\n## Architecture\n\n[[IMAGE_1]]\n\nExplanation."
        ),
        images=[image_spec()],
    )
    validate_image_plan(original, valid)

    changed = valid.model_copy(
        update={
            "md_with_placeholders": "# Different article\n\n[[IMAGE_1]]",
        }
    )
    with pytest.raises(ValueError, match="changed article content"):
        validate_image_plan(original, changed)


def test_image_response_is_checked_and_encoded_as_png(monkeypatch):
    from google import genai

    client = Mock()
    monkeypatch.setattr(genai, "Client", lambda **kwargs: client)
    jpeg = BytesIO()
    Image.new("RGB", (2, 2)).save(jpeg, format="JPEG")
    part = Mock()
    client.models.generate_content.return_value.parts = [part]
    part.inline_data.data = jpeg.getvalue()
    generate = lambda: image_module._gemini_generate_image_bytes("blue square", "1024x1024", "high")
    with Image.open(BytesIO(generate())) as returned:
        assert returned.format == "PNG"
    assert client.models.generate_content.call_args.kwargs["config"].image_config is None
    part.inline_data.data = b"not an image"
    with pytest.raises(OSError):
        generate()


def test_quota_failure_keeps_article_clean_and_stops_image_requests(tmp_path, monkeypatch, sample_state):
    class QuotaError(Exception):
        code = 429

    generate = Mock(side_effect=QuotaError("provider detail"))
    monkeypatch.setattr(image_module, "_gemini_generate_image_bytes", generate)
    monkeypatch.setattr(image_module, "blog_run_dir", lambda _: tmp_path)
    monkeypatch.setattr(image_module, "blog_images_dir", lambda *_: tmp_path / "images")
    monkeypatch.setattr(image_module, "project_relative", str)
    specs = [image_spec(), image_spec(placeholder="[[IMAGE_2]]", filename="second.png")]
    state = dict(sample_state, md_with_placeholders="Approved text\n[[IMAGE_1]]\n[[IMAGE_2]]",
                 image_specs=[s.model_dump() for s in specs])
    assert image_module.generate_and_place_images(state)["final"].strip() == "Approved text"
    generate.assert_called_once()


def test_image_plan_rejects_duplicate_filenames() -> None:
    original = "# Article"
    plan = GlobalImagePlan(
        md_with_placeholders="# Article\n\n[[IMAGE_1]]\n\n[[IMAGE_2]]",
        images=[
            image_spec(),
            image_spec(
                placeholder="[[IMAGE_2]]",
                filename="ARCHITECTURE.png",
            ),
        ],
    )
    with pytest.raises(ValueError, match="duplicate filenames"):
        validate_image_plan(original, plan)


def test_disabled_images_skip_planner(sample_state, monkeypatch) -> None:
    planner = Mock()
    monkeypatch.setattr(image_module, "ENABLE_ARTICLE_IMAGES", False)
    monkeypatch.setattr(image_module, "invoke_structured", planner)
    sample_state["merged_md"] = "# Article\n\nBody."

    assert decide_images(sample_state) == {"md_with_placeholders": sample_state["merged_md"], "image_specs": []}
    planner.assert_not_called()


def test_decide_images_skips_invalid_image_plan(sample_state, monkeypatch) -> None:
    monkeypatch.setattr(image_module, "ENABLE_ARTICLE_IMAGES", True)
    class FakePlanner:
        def invoke(self, messages):
            return GlobalImagePlan(
                md_with_placeholders="# Different article\n\n[[IMAGE_1]]",
                images=[image_spec()],
            )

    class FakeLLM:
        def with_structured_output(self, schema, *, method, strict):
            assert method == "json_schema"
            assert strict is True
            return FakePlanner()

    sample_state["merged_md"] = "# Article\n\nBody."
    sample_state["research_errors"] = []
    original_llm = image_module.llm
    image_module.llm = FakeLLM()
    try:
        result = decide_images(sample_state)
    finally:
        image_module.llm = original_llm

    assert result["md_with_placeholders"] == "# Article\n\nBody."
    assert result["image_specs"] == []
    assert "Image planning skipped" in result["research_errors"][0]


def test_articles_with_the_same_title_are_stored_per_run(
    tmp_path, monkeypatch, sample_state
) -> None:
    monkeypatch.setattr(
        image_module,
        "blog_run_dir",
        lambda blog_id: tmp_path / "runs" / blog_id,
    )
    monkeypatch.setattr(image_module, "project_relative", lambda path: str(path))
    first_state = dict(sample_state, blog_id="run-one", merged_md="# Same title\n")
    second_state = dict(sample_state, blog_id="run-two", merged_md="# Same title\n")

    first = image_module.generate_and_place_images(first_state)
    second = image_module.generate_and_place_images(second_state)

    assert first["artifact_path"] != second["artifact_path"]
    assert (tmp_path / "runs" / "run-one" / "article.md").is_file()
    assert (tmp_path / "runs" / "run-two" / "article.md").is_file()


def test_image_size_and_quality_reach_the_generator(
    tmp_path, monkeypatch, sample_state
) -> None:
    captured = {}

    def fake_generate(prompt: str, size: str, quality: str) -> bytes:
        captured.update(prompt=prompt, size=size, quality=quality)
        return b"png"

    monkeypatch.setattr(image_module, "_gemini_generate_image_bytes", fake_generate)
    monkeypatch.setattr(
        image_module,
        "blog_images_dir",
        lambda title, blog_id: tmp_path / "images" / blog_id,
    )
    monkeypatch.setattr(
        image_module,
        "blog_run_dir",
        lambda blog_id: tmp_path / "runs" / blog_id,
    )
    monkeypatch.setattr(image_module, "project_relative", lambda path: str(path))
    state = dict(
        sample_state,
        md_with_placeholders="# Blog\n\n[[IMAGE_1]]",
        image_specs=[image_spec().model_dump()],
    )

    image_module.generate_and_place_images(state)

    assert captured["size"] == "1536x1024"
    assert captured["quality"] == "high"
