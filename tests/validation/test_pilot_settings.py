"""The pilot model settings (decision M13) must be usable as written before T3.0 uses them."""

import lightgbm as lgb
import numpy as np
import pytest

from wardpop import config


def _data(rows: int = 189, features: int = 44) -> tuple[np.ndarray, np.ndarray]:
    # 189 rows: T4.0's smallest inner training set. Synthetic, no population involved.
    rng = np.random.default_rng(0)
    x = rng.normal(size=(rows, features))
    y = 2.0 * x[:, 0] - x[:, 1] + rng.normal(scale=0.3, size=rows)
    return x, y


def _fit(params: dict[str, object]) -> np.ndarray:
    x, y = _data()
    booster = lgb.train(params, lgb.Dataset(x, y), num_boost_round=config.PILOT_LGBM_ROUNDS)
    return np.asarray(booster.predict(x))


def test_every_setting_name_is_known_to_lightgbm(capfd: pytest.CaptureFixture[str]) -> None:
    params = dict(config.PILOT_LGBM_PARAMS) | {"verbosity": 0}  # 0 shows warnings
    _fit(params)
    out = capfd.readouterr()
    assert "Unknown parameter" not in out.out + out.err


def test_settings_fit_the_smallest_training_set_and_are_deterministic() -> None:
    a = _fit(dict(config.PILOT_LGBM_PARAMS))
    b = _fit(dict(config.PILOT_LGBM_PARAMS))
    assert np.all(np.isfinite(a))
    assert np.array_equal(a, b)


def test_settings_are_frozen() -> None:
    with pytest.raises(TypeError):
        config.PILOT_LGBM_PARAMS["num_leaves"] = 31  # type: ignore[index]
