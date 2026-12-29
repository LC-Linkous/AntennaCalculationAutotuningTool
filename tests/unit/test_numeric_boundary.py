##--------------------------------------------------------------------\
#   'tests/unit/test_numeric_boundary.py'
#   Phase 1 boundary layer. The wrapped-cell cases mirror the live
#   failure found by the surrogate pipeline integration test:
#   float(optimizerParams['rbf_epsilon'][0]) with a cell holding [1.0].
##--------------------------------------------------------------------\

import numpy as np
import pandas as pd
import pytest

from helper_func.numeric_boundary import to_scalar, to_int, to_bool, to_str, to_1d


class TestToScalar:
    @pytest.mark.parametrize("value", [
        1.5, np.float64(1.5), np.array(1.5), np.array([1.5]),
        [1.5], (1.5,), [[1.5]],                    # wrapped dataframe cells
        pd.Series([1.5]),
    ], ids=["py", "np64", "0d", "1el-arr", "list", "tuple", "nested", "series"])
    def test_scalar_like_inputs(self, value):
        assert to_scalar(value) == 1.5

    def test_dataframe_cell_live_repro(self):
        """The exact integration-test failure: cell holds a wrapped list."""
        df = pd.DataFrame({"rbf_epsilon": [[1.0]]})
        assert to_scalar(df["rbf_epsilon"]) == 1.0
        df2 = pd.DataFrame({"rbf_epsilon": [1.0]})   # scalar cell also fine
        assert to_scalar(df2["rbf_epsilon"]) == 1.0

    def test_multi_element_raises(self):
        with pytest.raises(ValueError):
            to_scalar([1.0, 2.0])
        with pytest.raises(ValueError):
            to_scalar(np.array([[1.0, 2.0]]))

    def test_int_kind(self):
        assert to_int(np.array([7])) == 7
        assert to_int([7.0]) == 7
        assert isinstance(to_int(np.int64(3)), int)


class TestToBool:
    @pytest.mark.parametrize("value,expected", [
        (True, True), (np.bool_(True), True), ([False], False),
        ("True", True), ("false", False), (1, True), ([0], False),
    ])
    def test_variants(self, value, expected):
        assert to_bool(value) is expected


class TestToStr:
    def test_numpy_scalar_never_leaks_repr(self):
        assert to_str(np.float64(3.5)) == "3.5"
        assert "np.float64" not in to_str(np.float64(3.5))

    def test_wrapped_value_unwraps(self):
        assert to_str(np.array([3.5])) == "3.5"
        assert to_str([[2]]) == "2"

    def test_format_spec(self):
        assert to_str(np.float64(3.14159), fmt=".2f") == "3.14"

    def test_true_sequence_falls_back(self):
        assert to_str([1, 2]) == "[1, 2]"


class TestTo1d:
    def test_shapes(self):
        np.testing.assert_array_equal(to_1d(3.0), [3.0])
        np.testing.assert_array_equal(to_1d([[1.0, 2.0]]), [1.0, 2.0])
        np.testing.assert_array_equal(to_1d(np.array([1, 2]), dtype=int), [1, 2])
