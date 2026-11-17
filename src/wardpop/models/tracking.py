"""Experiment tracking with MLflow: local SQLite store in `mlruns/` (git-ignored).

Every training run logs its settings, the hashes of the data it read, the feature list the
booster was trained on, and its metrics (architecture.md). MLflow sends anonymous usage
telemetry by default; it is switched off here before MLflow is imported.
"""

import os
from collections.abc import Mapping
from pathlib import Path

from wardpop import config

EXPERIMENT = "wardpop"


def disable_telemetry() -> None:
    """Switch MLflow's usage telemetry off. Must run before `import mlflow`."""
    os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"
    os.environ["DO_NOT_TRACK"] = "true"


def tracking_dir() -> Path:
    return config.REPO_ROOT / "mlruns"


def log_run(
    run_name: str,
    params: Mapping[str, object],
    tags: Mapping[str, str],
    metrics: Mapping[str, float],
    documents: Mapping[str, dict[str, object]],
    directory: Path | None = None,
) -> str:
    """Log one run and return its run ID. `documents` are saved as JSON artifacts."""
    disable_telemetry()
    import mlflow

    root = tracking_dir() if directory is None else directory
    root.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{(root / 'mlflow.db').as_posix()}")
    experiment = mlflow.get_experiment_by_name(EXPERIMENT)
    if experiment is None:
        experiment_id = mlflow.create_experiment(
            EXPERIMENT, artifact_location=(root / "artifacts").resolve().as_uri()
        )
    else:
        experiment_id = experiment.experiment_id
    with mlflow.start_run(experiment_id=experiment_id, run_name=run_name) as run:
        mlflow.log_params({k: str(v) for k, v in params.items()})
        mlflow.set_tags(dict(tags))
        mlflow.log_metrics(dict(metrics))
        for name, document in documents.items():
            mlflow.log_dict(document, f"{name}.json")
        run_id: str = run.info.run_id
    return run_id
