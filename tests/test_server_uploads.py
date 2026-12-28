"""Tests for server/routers/uploads.py — new-recipe upload/parse jobs.

Both the Anthropic-in-process path and the Docker/Ollama subprocess path are
mocked; no test makes a real LLM call or shells out to Docker.
"""

import subprocess as sp

from fastapi.testclient import TestClient

from server.main import app
from processing.parse_recipe import Ingredient, ParsedRecipe

client = TestClient(app)


class TestUploadValidation:
    def test_requires_file_or_url(self, web_data_dir):
        resp = client.post("/api/recipes/upload", data={})
        assert resp.status_code == 400

    def test_unknown_job_404s(self, web_data_dir):
        resp = client.get("/api/recipes/upload/does-not-exist")
        assert resp.status_code == 404


class TestUploadAnthropicPath:
    def test_url_upload_runs_in_process(self, web_data_dir, monkeypatch):
        monkeypatch.setenv("USE_ANTHROPIC", "true")
        fake_parsed = ParsedRecipe(
            slug="url-soup",
            title="URL Soup",
            ingredients=[Ingredient(name="Water", quantity="1 cup")],
            steps="1. Boil.",
        )
        monkeypatch.setattr(
            "server.routers.uploads.load_recipe_source",
            lambda source: {"images": [], "text": "some extracted text"},
        )
        monkeypatch.setattr("server.routers.uploads.parse_with_llm", lambda **kwargs: fake_parsed)

        resp = client.post("/api/recipes/upload", data={"url": "https://example.com/recipe"})
        assert resp.status_code == 202
        job_id = resp.json()["job_id"]

        status = client.get(f"/api/recipes/upload/{job_id}").json()
        assert status["status"] == "done"
        assert status["slug"] == "url-soup"
        assert (web_data_dir / "url-soup" / "ingredients.json").exists()

    def test_file_upload_writes_to_uploads_dir_and_parses(self, web_data_dir, monkeypatch):
        monkeypatch.setenv("USE_ANTHROPIC", "true")
        fake_parsed = ParsedRecipe(
            slug="my-file-recipe",
            ingredients=[Ingredient(name="Egg")],
            steps="1. Cook.",
        )
        monkeypatch.setattr(
            "server.routers.uploads.load_recipe_source",
            lambda source: {"images": [b"fake-image-bytes"], "text": None},
        )
        monkeypatch.setattr("server.routers.uploads.parse_with_llm", lambda **kwargs: fake_parsed)

        resp = client.post(
            "/api/recipes/upload",
            files={"file": ("recipe.pdf", b"%PDF-fake", "application/pdf")},
        )
        assert resp.status_code == 202
        job_id = resp.json()["job_id"]

        status = client.get(f"/api/recipes/upload/{job_id}").json()
        assert status["status"] == "done"
        assert status["slug"] == "my-file-recipe"

    def test_explicit_name_overrides_llm_slug(self, web_data_dir, monkeypatch):
        monkeypatch.setenv("USE_ANTHROPIC", "true")
        fake_parsed = ParsedRecipe(slug="llm-guessed-slug", ingredients=[Ingredient(name="Egg")], steps="1. Cook.")
        monkeypatch.setattr(
            "server.routers.uploads.load_recipe_source", lambda source: {"images": [], "text": "text"}
        )
        monkeypatch.setattr("server.routers.uploads.parse_with_llm", lambda **kwargs: fake_parsed)

        resp = client.post(
            "/api/recipes/upload",
            data={"url": "https://example.com/recipe", "name": "my-chosen-name"},
        )
        job_id = resp.json()["job_id"]
        status = client.get(f"/api/recipes/upload/{job_id}").json()
        assert status["slug"] == "my-chosen-name"

    def test_slug_collision_gets_suffixed(self, web_data_dir, monkeypatch):
        monkeypatch.setenv("USE_ANTHROPIC", "true")
        fake_parsed = ParsedRecipe(slug="tuscan-chicken", ingredients=[Ingredient(name="Egg")], steps="1. Cook.")
        monkeypatch.setattr(
            "server.routers.uploads.load_recipe_source", lambda source: {"images": [], "text": "text"}
        )
        monkeypatch.setattr("server.routers.uploads.parse_with_llm", lambda **kwargs: fake_parsed)

        resp = client.post("/api/recipes/upload", data={"url": "https://example.com/recipe"})
        job_id = resp.json()["job_id"]
        status = client.get(f"/api/recipes/upload/{job_id}").json()
        assert status["slug"] == "tuscan-chicken-2"

    def test_empty_parse_result_marks_job_error(self, web_data_dir, monkeypatch):
        monkeypatch.setenv("USE_ANTHROPIC", "true")
        empty_parsed = ParsedRecipe(slug="")
        monkeypatch.setattr(
            "server.routers.uploads.load_recipe_source", lambda source: {"images": [], "text": "text"}
        )
        monkeypatch.setattr("server.routers.uploads.parse_with_llm", lambda **kwargs: empty_parsed)

        resp = client.post("/api/recipes/upload", data={"url": "https://example.com/recipe"})
        job_id = resp.json()["job_id"]
        status = client.get(f"/api/recipes/upload/{job_id}").json()
        assert status["status"] == "error"

    def test_load_source_failure_marks_job_error(self, web_data_dir, monkeypatch):
        monkeypatch.setenv("USE_ANTHROPIC", "true")

        def _raise(source):
            raise ValueError("bad input")

        monkeypatch.setattr("server.routers.uploads.load_recipe_source", _raise)

        resp = client.post("/api/recipes/upload", data={"url": "https://example.com/recipe"})
        job_id = resp.json()["job_id"]
        status = client.get(f"/api/recipes/upload/{job_id}").json()
        assert status["status"] == "error"
        assert "bad input" in status["error"]


class TestUploadOllamaPath:
    def test_shells_out_to_run_docker(self, web_data_dir, monkeypatch):
        monkeypatch.delenv("USE_ANTHROPIC", raising=False)
        fake_result = sp.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        captured_cmd = {}

        def fake_run(cmd, **kwargs):
            captured_cmd["cmd"] = cmd
            return fake_result

        monkeypatch.setattr("server.routers.uploads.subprocess.run", fake_run)

        resp = client.post(
            "/api/recipes/upload",
            data={"url": "https://example.com/recipe", "name": "docker-soup"},
        )
        job_id = resp.json()["job_id"]
        status = client.get(f"/api/recipes/upload/{job_id}").json()
        assert status["status"] == "done"
        assert status["slug"] == "docker-soup"
        assert "run_docker.sh" in captured_cmd["cmd"][0]
        assert "docker-soup" in captured_cmd["cmd"]

    def test_run_docker_failure_marks_job_error(self, web_data_dir, monkeypatch):
        monkeypatch.delenv("USE_ANTHROPIC", raising=False)
        fake_result = sp.CompletedProcess(args=[], returncode=1, stdout="", stderr="parse failed")
        monkeypatch.setattr("server.routers.uploads.subprocess.run", lambda cmd, **kwargs: fake_result)

        resp = client.post("/api/recipes/upload", data={"url": "https://example.com/recipe"})
        job_id = resp.json()["job_id"]
        status = client.get(f"/api/recipes/upload/{job_id}").json()
        assert status["status"] == "error"
        assert "parse failed" in status["error"]
