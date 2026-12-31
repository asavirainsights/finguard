"""Failure recovery: after any injected fault the final state must equal an undisturbed run."""
import os
import shutil
import subprocess
import sys

import pytest

from finguard.config import PROJECT_ROOT
from finguard.orchestration.faults import POINTS, FaultInjector, SimulatedCrash, TransientError
from finguard.orchestration.runner import Pipeline

from conftest import fingerprint, make_settings

DROPS = 3   # enough for late records, cross-batch duplicates and the customer snapshot change


def first_drops(landed, root):
    settings = make_settings(root)
    for folder in sorted(landed.landing_dir.iterdir())[:DROPS]:
        shutil.copytree(folder, settings.landing_dir / folder.name)
    return settings


@pytest.fixture
def workspace(landed, tmp_path):
    return first_drops(landed, tmp_path)


@pytest.fixture(scope="module")
def expected(landed, tmp_path_factory):
    settings = first_drops(landed, tmp_path_factory.mktemp("undisturbed"))
    Pipeline(settings).run_pending()
    return fingerprint(settings)


def test_second_run_changes_nothing(workspace, expected):
    pipeline = Pipeline(workspace)
    pipeline.run_pending()
    assert fingerprint(workspace) == expected
    assert pipeline.run_pending() == []
    for r in pipeline.ops.query("SELECT batch_id FROM files WHERE source<>'customers' ORDER BY 1 LIMIT 3"):
        pipeline.ops.update_file(r["batch_id"], state="DISCOVERED")        # force a replay of finished batches
    pipeline.run_pending()
    assert fingerprint(workspace) == expected


@pytest.mark.parametrize("point", ["bronze.after_write", "silver.after_write", "gold.mid_transaction", "gold.after_commit"])
def test_transient_errors_are_retried(workspace, expected, point):
    faults = FaultInjector(point, "transient", times=2)
    pipeline = Pipeline(workspace, faults)
    pipeline.run_pending()
    assert faults.fired == 2
    assert len(pipeline.ops.query("SELECT * FROM task_runs WHERE status='RETRY'")) == 2
    assert fingerprint(workspace) == expected


@pytest.mark.parametrize("point", [p for p in POINTS if p != "score.before_write"])
def test_crash_then_restart(workspace, expected, point):
    with pytest.raises(SimulatedCrash):
        Pipeline(workspace, FaultInjector(point, "crash", skip=1)).run_pending()
    pipeline = Pipeline(workspace)
    pipeline.run_pending()
    assert fingerprint(workspace) == expected
    assert pipeline.ops.query("SELECT count(*) n FROM pipeline_runs WHERE status='ABANDONED'")[0]["n"] == 1


def test_permanent_error_fails_the_run_and_is_logged(workspace):
    pipeline = Pipeline(workspace, FaultInjector("silver.before_write", "transient", times=99))
    with pytest.raises(TransientError):
        pipeline.run_pending()
    assert pipeline.ops.query("SELECT status FROM pipeline_runs")[0]["status"] == "FAILED"
    assert len(pipeline.ops.query("SELECT * FROM task_runs WHERE task='silver'")) == 3


def test_killed_process_recovers(workspace, expected):
    """A real operating-system process is ended with os._exit in the middle of the Gold transaction."""
    code = f"""
import sys; sys.path.insert(0, {str(PROJECT_ROOT / 'tests')!r})
from conftest import make_settings
from finguard.orchestration.runner import Pipeline
from finguard.orchestration.faults import FaultInjector
Pipeline(make_settings({str(workspace.data_dir)!r}), FaultInjector('gold.mid_transaction', 'kill', skip=1)).run_pending()
"""
    env = {**os.environ, "PYTHONPATH": str(PROJECT_ROOT / "src")}
    child = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert child.returncode == 137, child.stderr[-1500:]
    Pipeline(workspace).run_pending()
    assert fingerprint(workspace) == expected
