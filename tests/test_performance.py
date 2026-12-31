import shutil

import pytest

from finguard.orchestration.runner import Pipeline
from finguard.performance.optimize import (
    LAYOUTS,
    QUERIES,
    benchmark,
    build_layouts,
    lake_inventory,
    optimize_lake,
    recommendations,
)

from conftest import fingerprint, make_settings


@pytest.fixture
def copy(processed, tmp_path):
    settings = make_settings(tmp_path)
    shutil.copytree(processed.data_dir, settings.data_dir, dirs_exist_ok=True)
    return settings


def test_layouts_return_identical_answers_and_reduce_files(copy, tmp_path):
    layouts = build_layouts(copy, tmp_path / "layouts")
    assert len(layouts["compacted"]) < len(layouts["as_loaded"])
    rows = benchmark(copy, layouts, repeats=1)          # raises if any layout gives a different answer
    assert len(rows) == len(QUERIES) * len(LAYOUTS)
    assert all(r["median_ms"] > 0 and r["bytes_read"] > 0 for r in rows)


def test_optimisation_keeps_data_and_pipeline_still_works(copy):
    before = fingerprint(copy)
    result = optimize_lake(copy)
    assert result["applied_layout"] == min(result["total_ms"], key=result["total_ms"].get)
    assert fingerprint(copy) == before
    pipeline = Pipeline(copy)                           # replaying a batch into the compacted table must still be safe
    batch = pipeline.ops.query("SELECT batch_id FROM files WHERE source='card_gateway' ORDER BY 1 LIMIT 1")[0]["batch_id"]
    pipeline.ops.update_file(batch, state="DISCOVERED")
    pipeline.run_pending()
    assert fingerprint(copy) == before


def test_recommendations_cite_evidence(processed):
    inventory = lake_inventory(processed)
    advice = recommendations(processed, inventory, Pipeline(processed).ops)
    assert any(r["kind"] == "file_compaction" and r["target"] == "silver.transactions" for r in advice)
    assert all(r["evidence"] for r in advice)
