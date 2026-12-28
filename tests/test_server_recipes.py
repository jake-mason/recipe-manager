"""Tests for server/routers/recipes.py — catalog, detail, and scaling."""

import json

from fastapi.testclient import TestClient

from server.main import app

client = TestClient(app)


def test_list_recipes(web_data_dir):
    resp = client.get("/api/recipes")
    assert resp.status_code == 200
    slugs = [r["slug"] for r in resp.json()]
    assert slugs == ["tuscan-chicken"]


def test_search_recipes_matches_query(web_data_dir):
    resp = client.get("/api/recipes", params={"q": "chicken"})
    assert resp.status_code == 200
    assert len(resp.json()) == 1


def test_search_recipes_no_match(web_data_dir):
    resp = client.get("/api/recipes", params={"q": "nonexistent-ingredient"})
    assert resp.status_code == 200
    assert resp.json() == []


def test_get_recipe_detail(web_data_dir):
    resp = client.get("/api/recipes/tuscan-chicken")
    assert resp.status_code == 200
    body = resp.json()
    assert body["title"] == "Tuscan Chicken"
    assert body["servings"] == "4"
    assert len(body["ingredients"]) == 2
    assert body["steps"] == "1. Cook chicken.\n"
    assert not body["steps"].startswith("# Steps")


def test_get_recipe_404_for_unknown_slug(web_data_dir):
    resp = client.get("/api/recipes/does-not-exist")
    assert resp.status_code == 404


def test_scale_recipe_by_factor(web_data_dir):
    resp = client.get("/api/recipes/tuscan-chicken/scale", params={"factor": 2})
    assert resp.status_code == 200
    body = resp.json()
    assert body["factor"] == 2.0
    quantities = {i["name"]: i["quantity"] for i in body["ingredients"]}
    assert quantities["Garlic"] == "6 cloves"


def test_scale_recipe_by_servings(web_data_dir):
    resp = client.get("/api/recipes/tuscan-chicken/scale", params={"servings": 8})
    assert resp.status_code == 200
    body = resp.json()
    assert body["factor"] == 2.0


def test_scale_recipe_404_for_unknown_slug(web_data_dir):
    resp = client.get("/api/recipes/does-not-exist/scale", params={"factor": 2})
    assert resp.status_code == 404


def test_reindex_rebuilds_catalog(web_data_dir):
    resp = client.post("/api/recipes/reindex")
    assert resp.status_code == 200
    slugs = [r["slug"] for r in resp.json()]
    assert slugs == ["tuscan-chicken"]


class TestUpdateRecipe:
    def _payload(self, **overrides):
        payload = {
            "title": "Tuscan Chicken, Updated",
            "servings": "6",
            "prep_time": "10 minutes",
            "cook_time": "20 minutes",
            "cuisine": "Italian",
            "tags": ["dinner", "creamy"],
            "ingredients": [
                {"name": "Chicken thigh", "quantity": "2 lb", "prep_note": "", "section": "", "optional": False},
                {"name": "Basil", "quantity": "", "prep_note": "chopped", "section": "", "optional": True},
            ],
            "steps": "1. Sear chicken.\n2. Add basil.",
        }
        payload.update(overrides)
        return payload

    def test_update_overwrites_all_fields(self, web_data_dir):
        resp = client.put("/api/recipes/tuscan-chicken", json=self._payload())
        assert resp.status_code == 200
        body = resp.json()
        assert body["title"] == "Tuscan Chicken, Updated"
        assert body["servings"] == "6"
        assert body["tags"] == ["dinner", "creamy"]
        assert [i["name"] for i in body["ingredients"]] == ["Chicken thigh", "Basil"]
        assert "Sear chicken" in body["steps"]

    def test_update_persists_to_disk(self, web_data_dir):
        client.put("/api/recipes/tuscan-chicken", json=self._payload())
        on_disk = json.loads((web_data_dir / "tuscan-chicken" / "ingredients.json").read_text())
        assert [i["name"] for i in on_disk] == ["Chicken thigh", "Basil"]
        metadata = json.loads((web_data_dir / "tuscan-chicken" / "metadata.json").read_text())
        assert metadata["title"] == "Tuscan Chicken, Updated"

    def test_update_preserves_existing_source(self, web_data_dir):
        metadata_path = web_data_dir / "tuscan-chicken" / "metadata.json"
        metadata = json.loads(metadata_path.read_text())
        metadata["source"] = "/input/tuscan-chicken.pdf"
        metadata_path.write_text(json.dumps(metadata))

        client.put("/api/recipes/tuscan-chicken", json=self._payload())

        updated = json.loads(metadata_path.read_text())
        assert updated["source"] == "/input/tuscan-chicken.pdf"

    def test_update_refreshes_catalog_index(self, web_data_dir):
        client.put("/api/recipes/tuscan-chicken", json=self._payload(title="Renamed Title"))
        listing = client.get("/api/recipes").json()
        assert listing[0]["title"] == "Renamed Title"

    def test_update_unknown_slug_404s(self, web_data_dir):
        resp = client.put("/api/recipes/does-not-exist", json=self._payload())
        assert resp.status_code == 404

    def test_update_can_remove_ingredients(self, web_data_dir):
        resp = client.put(
            "/api/recipes/tuscan-chicken",
            json=self._payload(ingredients=[{"name": "Just one thing"}]),
        )
        assert resp.status_code == 200
        assert len(resp.json()["ingredients"]) == 1

    def test_update_does_not_double_up_steps_header(self, web_data_dir):
        # get_recipe() strips the "# Steps" header before returning it, so a
        # round-trip edit-and-save must not end up with it duplicated on disk.
        client.put("/api/recipes/tuscan-chicken", json=self._payload(steps="1. Sear.\n2. Rest."))
        raw = (web_data_dir / "tuscan-chicken" / "steps.md").read_text()
        assert raw.count("# Steps") == 1
        assert raw == "# Steps\n\n1. Sear.\n2. Rest."
