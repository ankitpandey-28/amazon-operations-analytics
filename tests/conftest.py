import pytest

from src.common.config import PROCESSED
from src.data_generation.generator import generate


@pytest.fixture(scope="session")
def raw():
    """Small generated dataset in the same form the validator reads from disk."""
    import io
    import pandas as pd
    data = generate(n_orders=8000)
    return {k: pd.read_csv(io.StringIO(v.to_csv(index=False))) for k, v in data.items()}


@pytest.fixture(scope="session")
def fact():
    """Fact table from the full processed dataset."""
    if not (PROCESSED / "orders.csv").exists():
        pytest.skip("run `python main.py generate` and `clean` first")
    from src.pipeline_data import load_fact
    return load_fact()


@pytest.fixture(scope="session")
def weekly(fact):
    from src.kpi.engine import weekly_kpis
    return weekly_kpis(fact)
