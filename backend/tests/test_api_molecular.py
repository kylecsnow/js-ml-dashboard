from typing import Any

import pandas as pd
import plotly.graph_objects as go
import pytest
from fastapi.testclient import TestClient


def test_molecular_design_returns_filtered_records(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw_df = pd.DataFrame(
        {
            "Smiles": ["CCO", "CCC"],
            "vapor_pressure(mmHg)": [50.0, 1500.0],
        }
    )

    def _fake_process(df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        out["UMAP1"] = [0.5] * len(out)
        out["UMAP2"] = [1.5] * len(out)
        return out

    monkeypatch.setattr("routers.molecular.pd.read_excel", lambda _path: raw_df)
    monkeypatch.setattr(
        "routers.molecular.process_molecular_space_map_data", _fake_process
    )

    response = client.post("/api/molecular-design")

    assert response.status_code == 200
    records = response.json()["molgen_results"]
    assert len(records) == 1
    assert records[0]["SMILES"] == "CCO"
    assert records[0]["Group"] == "Candidates"
    assert records[0]["UMAP1"] == 0.5
    assert records[0]["UMAP2"] == 1.5


def test_molecular_design_returns_500_on_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _raise(_path: str) -> pd.DataFrame:
        raise RuntimeError("missing workbook")

    monkeypatch.setattr("routers.molecular.pd.read_excel", _raise)

    response = client.post("/api/molecular-design")

    assert response.status_code == 500
    assert response.json()["detail"] == "missing workbook"


def test_display_molecule_image_returns_base64_uri(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "routers.molecular.smiles_to_base64",
        lambda smiles: f"data:image/png;base64,fake-{smiles}",
    )

    response = client.post("/api/display-molecule-image", json={"smiles": "CCO"})

    assert response.status_code == 200
    assert response.json()["molecule_image"] == "data:image/png;base64,fake-CCO"


def test_display_molecule_image_returns_500_on_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _raise(_smiles: Any) -> str:
        raise ValueError("invalid smiles")

    monkeypatch.setattr("routers.molecular.smiles_to_base64", _raise)

    response = client.post("/api/display-molecule-image", json={"smiles": "bad"})

    assert response.status_code == 500
    assert response.json()["detail"] == "invalid smiles"


def test_molecular_space_map_returns_plot_json(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "routers.molecular.create_plotly_molecular_space_map",
        lambda df, color_property=None: go.Figure(
            data=[go.Scatter(x=[0.1], y=[0.2], name="Candidates")]
        ),
    )

    payload = {
        "molgen_results": [
            {
                "SMILES": "CCO",
                "Group": "Candidates",
                "UMAP1": 0.1,
                "UMAP2": 0.2,
                "vapor_pressure (mmHg)": 42.0,
            }
        ]
    }
    response = client.post("/api/molecular-space-map", json=payload)

    assert response.status_code == 200
    plot_data = response.json()["plot_data"]
    assert plot_data["data"]


def test_molecular_space_map_returns_500_on_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _raise(*args: object, **kwargs: Any) -> go.Figure:
        raise RuntimeError("plot failed")

    monkeypatch.setattr("routers.molecular.create_plotly_molecular_space_map", _raise)

    response = client.post(
        "/api/molecular-space-map",
        json={"molgen_results": [{"SMILES": "CCO"}]},
    )

    assert response.status_code == 500
    assert "plot failed" in response.json()["detail"]
