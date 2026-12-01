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


def test_seed_registry_registers_models_tags_metrics_and_is_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    _write_sample_bundle(models_dir / "pharma-tablets_RF.pkl")

    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    artifact_root = (tmp_path / "mlartifacts").resolve().as_uri()
    monkeypatch.setenv("MLFLOW_TRACKING_URI", tracking_uri)
    monkeypatch.setenv("MLFLOW_ARTIFACT_ROOT", artifact_root)
    model_registry.clear_caches()

    try:
        first = model_registry.seed_registry(models_dir=models_dir)
        assert first == ["pharma-tablets_RF"]

        second = model_registry.seed_registry(models_dir=models_dir)
        assert second == []

        assert model_registry.list_models() == ["pharma-tablets_RF"]
        assert (
            model_registry.get_dataset_name("pharma-tablets_RF")
            == "pharma-tablets_dataset"
        )

        loaded = model_registry.get_model_and_metadata("pharma-tablets_RF")
        assert "vapor_pressure (mmHg)" in loaded["estimators_by_output"]

        # Verify MLflow run recorded tags and sanitized finite metrics.
        client = MlflowClient(tracking_uri=tracking_uri)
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
    finally:
        model_registry.clear_caches()


def test_seed_registry_handles_unpicklable_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    (models_dir / "vapor-pressure_BNN.pkl").write_bytes(b"not-a-valid-pickle")

    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    artifact_root = (tmp_path / "mlartifacts").resolve().as_uri()
    monkeypatch.setenv("MLFLOW_TRACKING_URI", tracking_uri)
    monkeypatch.setenv("MLFLOW_ARTIFACT_ROOT", artifact_root)
    model_registry.clear_caches()

    try:
        seeded = model_registry.seed_registry(models_dir=models_dir)
        assert seeded == ["vapor-pressure_BNN"]
        assert model_registry.list_models() == ["vapor-pressure_BNN"]
        assert (
            model_registry.get_dataset_name("vapor-pressure_BNN")
            == "vapor-pressure_dataset"
        )
    finally:
        model_registry.clear_caches()


def test_missing_model_raises_key_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    monkeypatch.setenv("MLFLOW_TRACKING_URI", tracking_uri)
    model_registry.clear_caches()

    try:
        assert model_registry.list_models() == []
        with pytest.raises(KeyError, match="not found in registry"):
            model_registry.get_dataset_name("does_not_exist")
        with pytest.raises(KeyError, match="not found in registry"):
            model_registry.get_model_and_metadata("does_not_exist")
    finally:
        model_registry.clear_caches()


def test_get_dataset_loads_and_caches_dataframe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    datasets_dir = tmp_path / "datasets"
    datasets_dir.mkdir()
    expected = pd.DataFrame({"x": [1.0, 2.0], "y": [3.0, 4.0]})
    with (datasets_dir / "demo_dataset.pkl").open("wb") as f:
        pickle.dump(expected, f)

    monkeypatch.setattr(model_registry, "DATASETS_DIR", datasets_dir)
    model_registry.clear_caches()

    try:
        loaded = model_registry.get_dataset("demo_dataset")
        pd.testing.assert_frame_equal(loaded, expected)
        assert model_registry.get_dataset("demo_dataset") is loaded
    finally:
        model_registry.clear_caches()
