import json
import logging
import math
import os
import pickle
import re
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping, cast

import pandas as pd
from mlflow.entities.model_registry import ModelVersion
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from config import load_app_env

load_app_env()

logger = logging.getLogger(__name__)

_BACKEND_DIR = Path(__file__).resolve().parent
MLFLOW_DB_PATH = _BACKEND_DIR / "mlflow.db"
DEFAULT_ARTIFACT_ROOT = _BACKEND_DIR / "mlartifacts"
SEED_MODELS_DIR = _BACKEND_DIR / "models"
DATASETS_DIR = _BACKEND_DIR / "datasets"

EXPERIMENT_NAME = "js-ml-dashboard-models"
ACTIVE_ALIAS = "active"
BUNDLE_ARTIFACT_DIR = "bundle"
DATASET_NAME_TAG = "dataset_name"
BUNDLE_ARTIFACT_PATH_TAG = "bundle_artifact_path"

_INVALID_METRIC_CHARS = re.compile(r"[^A-Za-z0-9_.\-:/]+")


def _env(environ: Mapping[str, str], key: str) -> str:
    return (environ.get(key) or "").strip()


def resolve_tracking_uri(environ: Mapping[str, str] | None = None) -> str:
    """Resolve MLflow tracking URI, defaulting to a local SQLite database."""
    environ = os.environ if environ is None else environ
    explicit = _env(environ, "MLFLOW_TRACKING_URI")
    if explicit:
        return explicit
    return f"sqlite:///{MLFLOW_DB_PATH}"


def resolve_artifact_root(environ: Mapping[str, str] | None = None) -> str:
    """Resolve MLflow artifact root URI, defaulting to backend/mlartifacts."""
    environ = os.environ if environ is None else environ
    explicit = _env(environ, "MLFLOW_ARTIFACT_ROOT")
    if explicit:
        return explicit
    return DEFAULT_ARTIFACT_ROOT.as_uri()


def _should_auto_seed(environ: Mapping[str, str] | None = None) -> bool:
    environ = os.environ if environ is None else environ
    if _env(environ, "MLFLOW_TRACKING_URI"):
        return False
    return SEED_MODELS_DIR.is_dir() and any(SEED_MODELS_DIR.glob("*.pkl"))


def _get_client(tracking_uri: str | None = None) -> MlflowClient:
    uri = tracking_uri or resolve_tracking_uri()
    return MlflowClient(tracking_uri=uri)


def _derive_seed_dataset_name(model_name: str) -> str:
    return f"{model_name.split('_')[0]}_dataset"


def _sanitize_metric_name(name: str) -> str:
    cleaned = name.replace("^", "")
    cleaned = _INVALID_METRIC_CHARS.sub("_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned)
    cleaned = re.sub(r"_\.", ".", cleaned)
    cleaned = re.sub(r"\._", ".", cleaned)
    cleaned = cleaned.strip("_.")
    return cleaned or "metric"


def _extract_bundle_metadata(
    bundle_path: Path,
) -> tuple[dict[str, str], dict[str, float]]:
    """Extract display tags and numeric metrics from a pickled model bundle."""
    try:
        with bundle_path.open("rb") as f:
            bundle = pickle.load(f)
    except Exception as exc:
        logger.warning(
            "Could not unpickle %s while seeding MLflow metadata (%s); "
            "registering artifact without extracted metrics.",
            bundle_path.name,
            exc,
        )
        return {}, {}

    if not isinstance(bundle, dict):
        return {}, {}

    estimators_by_output = bundle.get("estimators_by_output")
    if not isinstance(estimators_by_output, dict):
        return {}, {}

    outputs: list[str] = []
    estimator_types: dict[str, str] = {}
    metrics: dict[str, float] = {}

    for output, data in estimators_by_output.items():
        output_name = str(output)
        outputs.append(output_name)
        if not isinstance(data, dict):
            continue

        estimator = data.get("estimator")
        if estimator is not None:
            estimator_types[output_name] = (
                f"{type(estimator).__module__}.{type(estimator).__name__}"
            )

        raw_metrics = data.get("metrics")
        if not isinstance(raw_metrics, dict):
            continue
        for split_name, split_metrics in raw_metrics.items():
            if not isinstance(split_metrics, dict):
                continue
            for metric_name, value in split_metrics.items():
                if (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and math.isfinite(float(value))
                ):
                    key = _sanitize_metric_name(
                        f"{split_name}.{output_name}.{metric_name}"
                    )
                    metrics[key] = float(value)

    tags: dict[str, str] = {}
    if outputs:
        tags["outputs"] = json.dumps(outputs)
    if estimator_types:
        tags["estimator_types"] = json.dumps(estimator_types)
    return tags, metrics


def _get_or_create_experiment(
    client: MlflowClient, experiment_name: str, artifact_root: str
) -> str:
    existing = client.get_experiment_by_name(experiment_name)
    if existing is not None:
        return str(existing.experiment_id)
    return str(
        client.create_experiment(experiment_name, artifact_location=artifact_root)
    )


def _has_alias(client: MlflowClient, model_name: str, alias: str) -> bool:
    try:
        client.get_model_version_by_alias(model_name, alias)
        return True
    except MlflowException as exc:
        if exc.error_code == "RESOURCE_DOES_NOT_EXIST":
            return False
        raise


def _list_active_models(client: MlflowClient) -> list[str]:
    names: list[str] = []
    page_token: str | None = None
    while True:
        page = client.search_registered_models(page_token=page_token)
        for registered_model in page:
            if ACTIVE_ALIAS in registered_model.aliases:
                names.append(str(registered_model.name))
        page_token = page.token
        if not page_token:
            break
    return sorted(names)


def _publish_bundle(
    client: MlflowClient,
    experiment_id: str,
    model_name: str,
    bundle_path: Path,
    dataset_name: str,
) -> None:
    """Log a bundle pickle as an MLflow run and point the active alias at it."""
    bundle_artifact_path = f"{BUNDLE_ARTIFACT_DIR}/{bundle_path.name}"
    extra_tags, metrics = _extract_bundle_metadata(bundle_path)
    tags = {
        DATASET_NAME_TAG: dataset_name,
        BUNDLE_ARTIFACT_PATH_TAG: bundle_artifact_path,
        **extra_tags,
    }

    run = client.create_run(experiment_id=experiment_id, run_name=model_name)
    run_id = run.info.run_id
    try:
        client.log_artifact(run_id, str(bundle_path), artifact_path=BUNDLE_ARTIFACT_DIR)
        for tag_key, tag_value in tags.items():
            client.set_tag(run_id, tag_key, tag_value)
        for metric_key, metric_value in metrics.items():
            client.log_metric(run_id, metric_key, metric_value)
        client.set_terminated(run_id, status="FINISHED")
    except Exception:
        client.set_terminated(run_id, status="FAILED")
        raise

    try:
        client.create_registered_model(model_name)
    except MlflowException as exc:
        if exc.error_code != "RESOURCE_ALREADY_EXISTS":
            raise

    version = client.create_model_version(
        name=model_name,
        source=f"runs:/{run_id}/{BUNDLE_ARTIFACT_DIR}",
        run_id=run_id,
        tags=tags,
    )
    client.set_registered_model_alias(model_name, ACTIVE_ALIAS, version.version)


def seed_registry(
    models_dir: Path = SEED_MODELS_DIR,
    tracking_uri: str | None = None,
    artifact_root: str | None = None,
) -> list[str]:
    """Idempotently register all ``*.pkl`` bundles from ``models_dir`` into MLflow."""
    client = _get_client(tracking_uri)
    resolved_artifact_root = artifact_root or resolve_artifact_root()
    bundle_paths = sorted(models_dir.glob("*.pkl"))
    if not bundle_paths:
        return []

    experiment_id = _get_or_create_experiment(
        client, EXPERIMENT_NAME, resolved_artifact_root
    )
    seeded: list[str] = []

    for bundle_path in bundle_paths:
        model_name = bundle_path.stem
        if _has_alias(client, model_name, ACTIVE_ALIAS):
            continue
        dataset_name = _derive_seed_dataset_name(model_name)
        _publish_bundle(
            client, experiment_id, model_name, bundle_path, dataset_name
        )
        seeded.append(model_name)

    if seeded:
        clear_caches()
    return seeded


def register_bundle(
    model_name: str,
    bundle: dict[str, Any],
    dataset: pd.DataFrame,
    dataset_name: str | None = None,
    tracking_uri: str | None = None,
    artifact_root: str | None = None,
) -> str:
    """Register an in-memory dashboard bundle and persist its dataset pickle.

    Always creates a new model version and moves the ``active`` alias to it, so
    re-running a trainer replaces what the app serves. The dataset is written to
    ``DATASETS_DIR / {dataset_name}.pkl`` because ``get_dataset`` still loads
    from that directory.
    """
    resolved_dataset_name = dataset_name or _derive_seed_dataset_name(model_name)
    DATASETS_DIR.mkdir(parents=True, exist_ok=True)
    dataset_path = DATASETS_DIR / f"{resolved_dataset_name}.pkl"
    with dataset_path.open("wb") as handle:
        pickle.dump(dataset, handle)

    client = _get_client(tracking_uri)
    resolved_artifact_root = artifact_root or resolve_artifact_root()
    experiment_id = _get_or_create_experiment(
        client, EXPERIMENT_NAME, resolved_artifact_root
    )

    with tempfile.TemporaryDirectory() as tmp:
        bundle_path = Path(tmp) / f"{model_name}.pkl"
        with bundle_path.open("wb") as handle:
            pickle.dump(bundle, handle)
        _publish_bundle(
            client, experiment_id, model_name, bundle_path, resolved_dataset_name
        )

    clear_caches()
    logger.info(
        "Registered model '%s' (dataset '%s')", model_name, resolved_dataset_name
    )
    return model_name


def _get_active_model_version(model_name: str) -> ModelVersion:
    client = _get_client()
    try:
        return client.get_model_version_by_alias(model_name, ACTIVE_ALIAS)
    except MlflowException as exc:
        if exc.error_code == "RESOURCE_DOES_NOT_EXIST" and _should_auto_seed():
            if not _list_active_models(client):
                seed_registry()
                try:
                    return client.get_model_version_by_alias(model_name, ACTIVE_ALIAS)
                except MlflowException as retry_exc:
                    if retry_exc.error_code == "RESOURCE_DOES_NOT_EXIST":
                        raise KeyError(
                            f"Model '{model_name}' with alias '{ACTIVE_ALIAS}' "
                            "not found in registry."
                        ) from retry_exc
                    raise
        if exc.error_code == "RESOURCE_DOES_NOT_EXIST":
            raise KeyError(
                f"Model '{model_name}' with alias '{ACTIVE_ALIAS}' "
                "not found in registry."
            ) from exc
        raise


def list_models() -> list[str]:
    """Return sorted names of registered models that have an active alias."""
    client = _get_client()
    names = _list_active_models(client)
    if not names and _should_auto_seed():
        seed_registry()
        names = _list_active_models(client)
    return names


@lru_cache(maxsize=64)
def get_dataset_name(model_name: str) -> str:
    """Return the dataset name tag recorded on the active model version."""
    version = _get_active_model_version(model_name)
    dataset_name = version.tags.get(DATASET_NAME_TAG)
    if not dataset_name:
        raise KeyError(
            f"Model '{model_name}' is missing required tag '{DATASET_NAME_TAG}'."
        )
    return str(dataset_name)


@lru_cache(maxsize=16)
def get_model_and_metadata(model_name: str) -> dict[str, Any]:
    """Download and unpickle the active bundle artifact for ``model_name``."""
    version = _get_active_model_version(model_name)
    if not version.run_id:
        raise ValueError(f"Model '{model_name}' version has no associated run_id.")

    artifact_path = version.tags.get(
        BUNDLE_ARTIFACT_PATH_TAG, f"{BUNDLE_ARTIFACT_DIR}/{model_name}.pkl"
    )
    local_path = _get_client().download_artifacts(version.run_id, artifact_path)
    with Path(local_path).open("rb") as f:
        return cast(dict[str, Any], pickle.load(f))


@lru_cache(maxsize=16)
def get_dataset(dataset_name: str) -> pd.DataFrame:
    """Load a pickled dataset DataFrame from ``backend/datasets``."""
    dataset_path = DATASETS_DIR / f"{dataset_name}.pkl"
    with dataset_path.open("rb") as f:
        return cast(pd.DataFrame, pickle.load(f))


def clear_caches() -> None:
    """Clear in-memory caches for model bundles, dataset names, and datasets."""
    get_dataset_name.cache_clear()
    get_model_and_metadata.cache_clear()
    get_dataset.cache_clear()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    newly_registered = seed_registry()
    logger.info(
        "Seeded %d model(s) into MLflow registry: %s",
        len(newly_registered),
        newly_registered,
    )
