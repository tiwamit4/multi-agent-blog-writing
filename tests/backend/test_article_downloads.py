"""The browser preview and bundle can only read a completed blog's images."""

from io import BytesIO
from zipfile import ZipFile

from fastapi.testclient import TestClient

from api import main
from blog_writer.persistence import RunStore


def test_article_image_and_bundle_are_scoped_to_the_saved_blog(tmp_path, monkeypatch, sample_state):
    store = RunStore(tmp_path / "runs.sqlite3")
    state = dict(sample_state)
    state.update(
        blog_id="blog123",
        final="# Reliable Agents\n\n![Diagram](output/images/reliable_agents/blog123/diagram.png)",
    )
    store.create_run(
        run_id="final-run", checkpoint_thread_id="thread-final", phase="finalizing", state=state,
    )
    store.update_run(
        run_id="final-run", status="completed", state=state, metrics={},
        node_counts={}, logs=[], elapsed_seconds=1, error=None,
    )
    images_root = tmp_path / "output" / "images"
    image = images_root / "reliable_agents" / "blog123" / "diagram.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"image bytes")
    other = images_root / "reliable_agents" / "other456" / "secret.png"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"secret")
    monkeypatch.setattr(main, "run_store", store)
    monkeypatch.setattr(main, "IMAGES_ROOT", images_root)
    client = TestClient(main.app)

    url = "/runs/final-run/image"
    allowed = client.get(url, params={"path": "output/images/reliable_agents/blog123/diagram.png"})
    assert allowed.status_code == 200
    assert allowed.content == b"image bytes"
    assert allowed.headers["content-type"] == "image/png"
    assert client.get(url, params={"path": "output/images/reliable_agents/other456/secret.png"}).status_code == 404
    assert client.get(url, params={"path": "output/images/reliable_agents/blog123/../other456/secret.png"}).status_code == 404
    assert client.get("/runs/missing/bundle").status_code == 404

    bundle = client.get("/runs/final-run/bundle")
    assert bundle.status_code == 200
    assert bundle.headers["content-type"] == "application/zip"
    with ZipFile(BytesIO(bundle.content)) as archive:
        assert sorted(archive.namelist()) == [
            "output/images/reliable_agents/blog123/diagram.png",
            "reliable_agents.md",
        ]
        assert archive.read("reliable_agents.md").decode() == state["final"]
        assert archive.read("output/images/reliable_agents/blog123/diagram.png") == b"image bytes"


def test_each_finalization_uses_separate_artifacts_and_downloads(tmp_path, monkeypatch, sample_state):
    from blog_writer import images
    from blog_writer.models import EvidenceItem, ImageSpec

    store = RunStore(tmp_path / "runs.sqlite3")
    root = tmp_path / "output" / "images"
    monkeypatch.setattr(main, "run_store", store)
    monkeypatch.setattr(main, "IMAGES_ROOT", root)
    monkeypatch.setattr(images, "blog_run_dir", lambda blog_id: tmp_path / "output" / "runs" / blog_id)
    monkeypatch.setattr(images, "blog_images_dir", lambda title, blog_id: root / "reliable_agents" / blog_id)
    monkeypatch.setattr(images, "project_relative", lambda file: file.relative_to(tmp_path).as_posix())
    monkeypatch.setattr(images, "_gemini_generate_image_bytes", lambda prompt, *_: prompt.encode())
    client = TestClient(main.app)
    source = EvidenceItem(title="Evidence report", url="https://example.org/report")
    source_footer = f"## Sources\n\n1. [Evidence report](<{source.url}>)\n"
    for version in ("first", "second"):
        spec = ImageSpec(placeholder="[[IMAGE_1]]", filename="diagram.png", alt="Diagram", caption="Diagram",
                         prompt=version, size="1024x1024", quality="high")
        state = dict(sample_state, blog_id="blog123", article_version_id=version,
                     evidence=[source], md_with_placeholders=f"# {version}\n\n[Report]({source.url})\n\n[[IMAGE_1]]",
                     image_specs=[spec.model_dump()])
        state.update(images.generate_and_place_images(state))
        store.create_run(run_id=version, checkpoint_thread_id=version, phase="finalizing", state=state)
        store.update_run(run_id=version, status="completed", state=state, metrics={},
                         node_counts={}, logs=[], elapsed_seconds=0, error=None)
    for version, other in (("first", "second"), ("second", "first")):
        prefix = "output/images/reliable_agents/blog123"
        path = f"{prefix}/{version}/diagram.png"
        assert client.get(f"/runs/{version}/image", params={"path": path}).content == version.encode()
        assert client.get(f"/runs/{version}/image", params={"path": f"{prefix}/{other}/diagram.png"}).status_code == 404
        with ZipFile(BytesIO(client.get(f"/runs/{version}/bundle").content)) as archive:
            assert set(archive.namelist()) == {path, "reliable_agents.md"}
            assert archive.read(path) == version.encode()
            markdown = archive.read("reliable_agents.md").decode()
        file = tmp_path / "output" / "runs" / "blog123" / version / "article.md"
        assert markdown.startswith(f"# {version}")
        assert markdown.endswith(source_footer)
        assert source.url not in markdown.removesuffix(source_footer)
        assert file.read_text(encoding="utf-8") == markdown
        assert client.get(f"/runs/{version}").json()["current_state"]["final"] == markdown


def test_text_only_article_also_includes_sources_last(tmp_path, monkeypatch, sample_state):
    from blog_writer import images
    from blog_writer.models import EvidenceItem

    monkeypatch.setattr(images, "blog_run_dir", lambda _: tmp_path)
    monkeypatch.setattr(images, "project_relative", lambda file: file.name)
    source = EvidenceItem(title="Official report", url="https://example.org/official")
    state = dict(sample_state, evidence=[source], merged_md=f"# Article\n\nSee [the report]({source.url}).")
    article = images.generate_and_place_images(state)
    assert article["final"].endswith(f"## Sources\n\n1. [Official report](<{source.url}>)\n")
    assert (tmp_path / "article.md").read_text(encoding="utf-8") == article["final"]
