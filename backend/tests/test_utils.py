import numpy as np

from utils import sigmoid


def test_sigmoid_scalar_behavior() -> None:
    row = np.array([0.0, 1.0])
    coefs = np.array([0.0, 0.0])
    assert sigmoid(row, coefs) == 0.5
