import base64

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import pytest

import molecule_viz
from molecule_viz import (
    create_plotly_molecular_space_map,
    process_molecular_space_map_data,
    smiles_to_base64,
)


class _DummyUMAP:
    def __init__(self, **kwargs: object) -> None:
        self.kwargs = kwargs

    def fit_transform(self, features: np.ndarray) -> np.ndarray:
        n = features.shape[0]
        return np.column_stack(
            [np.arange(n, dtype=float), np.arange(n, dtype=float) * 2.0]
        )


def test_smiles_to_base64_returns_valid_png_data_uri() -> None:
    uri = smiles_to_base64("CCO", size=(100, 100))
    prefix = "data:image/png;base64,"
    assert uri.startswith(prefix)
    raw = base64.b64decode(uri[len(prefix) :])
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"


def test_process_molecular_space_map_data_morgan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(molecule_viz, "UMAP", _DummyUMAP)
    df = pd.DataFrame({"SMILES": ["CCO", "CCC", "c1ccccc1"]})

    result = process_molecular_space_map_data(df, featurization_method="morgan")

    assert list(result["UMAP1"]) == [0.0, 1.0, 2.0]
    assert list(result["UMAP2"]) == [0.0, 2.0, 4.0]


def test_process_molecular_space_map_data_invalid_method_raises() -> None:
    df = pd.DataFrame({"SMILES": ["CCO", "CCC"]})
    with pytest.raises(ValueError, match="Invalid featurization method"):
        process_molecular_space_map_data(df, featurization_method="unknown")


def test_create_plotly_molecular_space_map_without_color_property() -> None:
    df = pd.DataFrame(
        {
            "SMILES": ["CCO", "CCC"],
            "Group": ["Candidates", "Candidates"],
            "UMAP1": [0.1, 0.2],
            "UMAP2": [1.1, 1.2],
        }
    )

    fig = create_plotly_molecular_space_map(df)

    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 1
    assert fig.data[0].name == "Candidates"
    assert fig.data[0].marker.symbol == "circle"
    assert fig.data[0].marker.color == "#60a5fa"
    assert fig.layout.title.text == "Molecular Space Map"


def test_create_plotly_molecular_space_map_with_color_property_and_reference() -> None:
    df = pd.DataFrame(
        {
            "SMILES": ["CCO", "CCC"],
            "Group": ["Reference", "Reference"],
            "UMAP1": [0.1, 0.2],
            "UMAP2": [1.1, 1.2],
            "vapor_pressure (mmHg)": [10.0, 50.0],
        }
    )

    fig = create_plotly_molecular_space_map(df, color_property="vapor_pressure (mmHg)")

    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 2
    assert fig.data[0].marker.showscale is True
    assert fig.data[1].name == "Reference"
    assert fig.data[1].marker.symbol == "triangle-up"
    assert fig.data[1].marker.size == 9
    assert "vapor_pressure (mmHg)" in fig.layout.title.text
