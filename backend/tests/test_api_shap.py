from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.ensemble import RandomForestRegressor


class _UnsupportedEstimator:
    pass


def _fitted_dataset_and_metadata() -> tuple[pd.DataFrame, dict[str, Any]]:
    dataset = pd.DataFrame(
        {
            "x1": [1.0, 2.0, 3.0, 4.0, 5.0],
            "x2": [5.0, 4.0, 3.0, 2.0, 1.0],
            "y1": [2.0, 4.0, 6.0, 8.0, 10.0],
        }
    )
    estimator = RandomForestRegressor(n_estimators=2, random_state=0)
    estimator.fit(dataset[["x1", "x2"]], dataset["y1"])
    metadata = {
        "estimators_by_output": {
            "y1": {
                "estimator": estimator,
                "inputs_numerical": ["x1", "x2"],
            }
        }
    }
    return dataset, metadata


def test_sample_options_returns_string_indices(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    dataset = pd.DataFrame({"x1": [1.0, 2.0, 3.0]}, index=[10, 20, 30])
    monkeypatch.setattr("routers.shap.get_dataset_name", lambda _m: "demo")
    monkeypatch.setattr("routers.shap.get_dataset", lambda _d: dataset)

    response = client.get("/api/sample-options/demo_model")

    assert response.status_code == 200
    assert response.json() == {"sample_options": ["10", "20", "30"]}


def test_sample_options_returns_500_on_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _raise(_m: str) -> str:
        raise RuntimeError("dataset lookup failed")

    monkeypatch.setattr("routers.shap.get_dataset_name", _raise)

    response = client.get("/api/sample-options/demo_model")

    assert response.status_code == 500
    assert response.json()["detail"] == "dataset lookup failed"


def test_shap_summary_plot_returns_plot_json(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    dataset, metadata = _fitted_dataset_and_metadata()
    monkeypatch.setattr("routers.shap.get_model_and_metadata", lambda _m: metadata)
    monkeypatch.setattr("routers.shap.get_dataset_name", lambda _m: "demo")
    monkeypatch.setattr("routers.shap.get_dataset", lambda _d: dataset)
    monkeypatch.setattr("routers.shap.MAX_SHAP_SUMMARY_SAMPLES", 3)

    response = client.post(
        "/api/shap-summary-plots/demo_model",
        json={"selected_output": "y1"},
    )

    assert response.status_code == 200
    plot_data = response.json()["plot_data"]
    assert plot_data["data"]


def test_shap_summary_plot_rejects_unsupported_estimator(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    dataset, _ = _fitted_dataset_and_metadata()
    metadata = {
        "estimators_by_output": {
            "y1": {
                "estimator": _UnsupportedEstimator(),
                "inputs_numerical": ["x1", "x2"],
            }
        }
    }
    monkeypatch.setattr("routers.shap.get_model_and_metadata", lambda _m: metadata)
    monkeypatch.setattr("routers.shap.get_dataset_name", lambda _m: "demo")
    monkeypatch.setattr("routers.shap.get_dataset", lambda _d: dataset)

    response = client.post(
        "/api/shap-summary-plots/demo_model",
        json={"selected_output": "y1"},
    )

    assert response.status_code == 500
    assert "Unsupported model type" in response.json()["detail"]


def test_shap_waterfall_plot_returns_plot_json(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    dataset, metadata = _fitted_dataset_and_metadata()
    monkeypatch.setattr("routers.shap.get_model_and_metadata", lambda _m: metadata)
    monkeypatch.setattr("routers.shap.get_dataset_name", lambda _m: "demo")
    monkeypatch.setattr("routers.shap.get_dataset", lambda _d: dataset)

    response = client.post(
        "/api/shap-waterfall-plots/demo_model",
        json={"selected_output": "y1", "selected_sample": ["0"]},
    )

    assert response.status_code == 200
    plot_data = response.json()["plot_data"]
    assert plot_data["data"]


def test_shap_waterfall_plot_rejects_unsupported_estimator(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    dataset, _ = _fitted_dataset_and_metadata()
    metadata = {
        "estimators_by_output": {
            "y1": {
                "estimator": _UnsupportedEstimator(),
                "inputs_numerical": ["x1", "x2"],
            }
        }
    }
    monkeypatch.setattr("routers.shap.get_model_and_metadata", lambda _m: metadata)
    monkeypatch.setattr("routers.shap.get_dataset_name", lambda _m: "demo")
    monkeypatch.setattr("routers.shap.get_dataset", lambda _d: dataset)

    response = client.post(
        "/api/shap-waterfall-plots/demo_model",
        json={"selected_output": "y1", "selected_sample": ["0"]},
    )

    assert response.status_code == 500
    assert "Unsupported model type" in response.json()["detail"]
