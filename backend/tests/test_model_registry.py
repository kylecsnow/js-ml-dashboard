from collections.abc import Iterator
import json
import pickle
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from mlflow.tracking import MlflowClient

import model_registry


class _DummyEstimator:
    pass


def _write_sample_bundle(path: Path) -> dict[str, Any]:
    bundle: dict[str, Any] = {
        "training_data": "demo_dataset",
        "estimators_by_output": {
            "vapor_pressure (mmHg)": {
                "estimator": _DummyEstimator(),
                "inputs_numerical": ["x1", "x2"],
                "metrics": {
                    "train": {"R^2": 0.99, "RMSE": 1.2},
                    "test": {
                        "R^2": 0.85,
                        "Coverage Fraction": None,
                        "R^2_0": float("nan"),
                    },
                },
            }
        },
    }
    with path.open("wb") as f:
        pickle.dump(bundle, f)
    return bundle


def test_resolve_tracking_uri_defaults_to_local_sqlite() -> None:
    assert (
        model_registry.resolve_tracking_uri({})
        == f"sqlite:///{model_registry.MLFLOW_DB_PATH}"
    )


def test_resolve_tracking_uri_prefers_explicit_env_var() -> None:
    uri = model_registry.resolve_tracking_uri(
        {"MLFLOW_TRACKING_URI": "postgresql+psycopg://u:p@db:5432/mlflow"}
    )
    assert uri == "postgresql+psycopg://u:p@db:5432/mlflow"


def test_resolve_artifact_root_defaults_and_override() -> None:
    assert (
        model_registry.resolve_artifact_root({})
        == model_registry.DEFAULT_ARTIFACT_ROOT.as_uri()
    )
    assert (
        model_registry.resolve_artifact_root(
            {"MLFLOW_ARTIFACT_ROOT": "s3://my-bucket/artifacts"}
        )
        == "s3://my-bucket/artifacts"
    )


@pytest.fixture(autouse=True)
def _clear_registry_caches() -> Iterator[None]:
    model_registry.clear_caches()
    try:
        yield
    finally:
        model_registry.clear_caches()


@pytest.fixture
def isolated_mlflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    artifact_root = (tmp_path / "mlartifacts").resolve().as_uri()
    monkeypatch.setenv("MLFLOW_TRACKING_URI", tracking_uri)
    monkeypatch.setenv("MLFLOW_ARTIFACT_ROOT", artifact_root)
    return tracking_uri


def test_seed_registry_registers_models_tags_metrics_and_is_idempotent(
    tmp_path: Path, isolated_mlflow: str
) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    _write_sample_bundle(models_dir / "pharma-tablets_RF.pkl")

    first = model_registry.seed_registry(models_dir=models_dir)
    assert first == ["pharma-tablets_RF"]

    second = model_registry.seed_registry(models_dir=models_dir)
    assert second == []

    assert model_registry.list_models() == ["pharma-tablets_RF"]
    assert (
        model_registry.get_dataset_name("pharma-tablets_RF") == "pharma-tablets_dataset"
    )

    loaded = model_registry.get_model_and_metadata("pharma-tablets_RF")
    assert "vapor_pressure (mmHg)" in loaded["estimators_by_output"]

    # Verify MLflow run recorded tags and sanitized finite metrics.
    client = MlflowClient(tracking_uri=isolated_mlflow)
    mv = client.get_model_version_by_alias(
        "pharma-tablets_RF", model_registry.ACTIVE_ALIAS
    )
    assert mv.tags["dataset_name"] == "pharma-tablets_dataset"
    assert json.loads(mv.tags["outputs"]) == ["vapor_pressure (mmHg)"]
    assert mv.run_id is not None

    run = client.get_run(mv.run_id)
    assert run.data.metrics["train.vapor_pressure_mmHg.R2"] == pytest.approx(0.99)
    assert run.data.metrics["test.vapor_pressure_mmHg.R2"] == pytest.approx(0.85)
    assert all("Coverage" not in key for key in run.data.metrics)
    assert all("R2_0" not in key for key in run.data.metrics)


def test_seed_registry_handles_unpicklable_bundle(
    tmp_path: Path, isolated_mlflow: str
) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    (models_dir / "vapor-pressure_BNN.pkl").write_bytes(b"not-a-valid-pickle")

    seeded = model_registry.seed_registry(models_dir=models_dir)
    assert seeded == ["vapor-pressure_BNN"]
    assert model_registry.list_models() == ["vapor-pressure_BNN"]
    assert (
        model_registry.get_dataset_name("vapor-pressure_BNN")
        == "vapor-pressure_dataset"
    )


def test_missing_model_raises_key_error(isolated_mlflow: str) -> None:
    assert model_registry.list_models() == []
    with pytest.raises(KeyError, match="not found in registry"):
        model_registry.get_dataset_name("does_not_exist")
    with pytest.raises(KeyError, match="not found in registry"):
        model_registry.get_model_and_metadata("does_not_exist")


def test_register_bundle_writes_dataset_and_replaces_active_alias(
    tmp_path: Path, isolated_mlflow: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    datasets_dir = tmp_path / "datasets"
    datasets_dir.mkdir()
    monkeypatch.setattr(model_registry, "DATASETS_DIR", datasets_dir)

    dataset = pd.DataFrame({"x1": [1.0, 2.0], "target": [3.0, 4.0]})
    bundle_v1: dict[str, Any] = {
        "training_data": "demo-eval_dataset",
        "estimators_by_output": {
            "target": {
                "estimator": _DummyEstimator(),
                "inputs_numerical": ["x1"],
                "y_test": [3.0, 4.0],
                "y_pred_test": [3.1, 3.9],
                "y_pred_test_uncertainty": None,
                "metrics": {
                    "train": {"R^2": 0.9, "RMSE": 0.1, "MAE": 0.1},
                    "test": {
                        "R^2": 0.8,
                        "RMSE": 0.2,
                        "MAE": 0.2,
                        "Coverage Fraction": None,
                        "R^2_0": 0.79,
                        "k": 1.01,
                    },
                },
            }
        },
    }

    model_registry.register_bundle(
        "demo-eval_RF", bundle_v1, dataset, dataset_name="demo-eval_dataset"
    )
    assert model_registry.list_models() == ["demo-eval_RF"]
    assert model_registry.get_dataset_name("demo-eval_RF") == "demo-eval_dataset"
    pd.testing.assert_frame_equal(
        model_registry.get_dataset("demo-eval_dataset"), dataset
    )
    loaded = model_registry.get_model_and_metadata("demo-eval_RF")
    assert loaded["estimators_by_output"]["target"]["metrics"]["test"]["R^2"] == 0.8

    bundle_v2 = pickle.loads(pickle.dumps(bundle_v1))
    bundle_v2["estimators_by_output"]["target"]["metrics"]["test"]["R^2"] = 0.5
    model_registry.register_bundle(
        "demo-eval_RF", bundle_v2, dataset, dataset_name="demo-eval_dataset"
    )
    client = MlflowClient(tracking_uri=isolated_mlflow)
    active = client.get_model_version_by_alias(
        "demo-eval_RF", model_registry.ACTIVE_ALIAS
    )
    assert int(active.version) == 2
    loaded = model_registry.get_model_and_metadata("demo-eval_RF")
    assert loaded["estimators_by_output"]["target"]["metrics"]["test"]["R^2"] == 0.5


def test_get_dataset_loads_and_caches_dataframe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    datasets_dir = tmp_path / "datasets"
    datasets_dir.mkdir()
    expected = pd.DataFrame({"x": [1.0, 2.0], "y": [3.0, 4.0]})
    with (datasets_dir / "demo_dataset.pkl").open("wb") as f:
        pickle.dump(expected, f)

    monkeypatch.setattr(model_registry, "DATASETS_DIR", datasets_dir)

    loaded = model_registry.get_dataset("demo_dataset")
    pd.testing.assert_frame_equal(loaded, expected)
    assert model_registry.get_dataset("demo_dataset") is loaded
