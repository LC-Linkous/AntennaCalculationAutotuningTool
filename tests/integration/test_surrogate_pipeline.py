##--------------------------------------------------------------------\
#   'tests/integration/test_surrogate_pipeline.py'
#   Pre-manual-testing net: drives the REAL runtime surrogate chain,
#   exactly as a GUI-triggered simulation run does, with only the
#   objective function mocked (analytic Himmelblau in place of an EM
#   simulation):
#
#     OptimizerIntegrator.setOptimizer(base)            (real integrator)
#       -> CONTROLLER_*.unpackOptimizerParameters       (real controller)
#            -> parent.setOptimizer(sm name)            (real integrator)
#            -> internal controller.create_internal_optimizer
#            -> parent.check_model_approximator         (real model select)
#            -> add_surrogate_support(swarm)            (mixin, surrogate on)
#     run loop: controller.step / callObjective
#       -> mixin boundary hook -> controller.fit_and_create_surogate
#            -> controller.fit_model (RESTORED — was commented out, bug B4)
#            -> model_predict as internal objective
#            -> real internal swarm optimizes the surrogate
#
#   This is the code path that only fires "when you start simulating" —
#   tested here without HFSS.
##--------------------------------------------------------------------\

import numpy as np
import pandas as pd
import pytest

from optimizers.optimizer_integrator import OptimizerIntegrator


class FakeGuiParent:
    """Stands in for the GUI page above the integrator."""
    def updateStatusText(self, t):
        pass


def _optimizer_params(use_surrogate, sm_model="RADIAL_BASIS_FUNC",
                      sm_optimizer_name="PSO_PYTHON"):
    """A full optimizerParams frame shaped like the GUI's dataframe, with
    both base-optimizer and surrogate (sm_*) sections."""
    return pd.DataFrame({
        # base optimizer (PSO_PYTHON)
        "num_particles": [10],
        "lower_bounds": [[-5.0, -5.0]],
        "upper_bounds": [[5.0, 5.0]],
        "target_values": [[0.0]],
        "target_threshold": [["="]],
        "tolerance": [1e-6],
        "max_iterations": [400],
        "boundary": [1],
        "weights": [[0.7, 1.5, 0.5]],
        "velocity_limit": [0.5],
        "time_modulus": [0.65],
        "numerical_precision": [4],
        "use_surrogate_bool": [use_surrogate],
        "target_metrics": [["F"]],
        # surrogate section (panel_SURROGATE equivalents)
        "sm_optimizer_name": [sm_optimizer_name],
        "sm_model_name": [sm_model],
        "sm_tolerance": [1e-4],
        "sm_max_iterations": [150],
        "sm_num_particles": [8],
        "sm_weights": [[0.7, 1.5, 0.5]],
        "sm_velocity_limit": [0.5],
        "sm_boundary": [1],
        "sm_time_modulus": [0.65],
        "sm_init_samples": [10],
        "rbf_kernel": [["gaussian"]],
        "rbf_epsilon": [[1.0]],
        "gp_length_scale": [[1.1]],
        "gp_noise": [[1e-10]],
    })


def _himmelblau_objfunc(X, NO_OF_OUTS=1):
    try:
        F = (X[0] ** 2 + X[1] - 11) ** 2 + (X[0] + X[1] ** 2 - 7) ** 2
        return [F], True
    except Exception:
        return [np.inf], False


@pytest.fixture
def integrator(repo_root_cwd):
    return OptimizerIntegrator(FakeGuiParent(), DC=None, PC=None, SO=None)


def _run_controller(ctl, max_steps):
    steps = 0
    while not ctl.checkOptimizerComplete() and steps < max_steps:
        ctl.step()
        ctl.callObjective()
        steps += 1
    return steps


@pytest.mark.usefixtures("seeded_optimizers")   # unseeded PSO_PYTHON stalls on ~1 in 4 seeds; the
class TestSurrogatePipeline:                      # deterministic convergence net is tests/contract
    def test_plain_run_through_real_controller(self, integrator, repo_root_cwd):
        ctl = integrator.setOptimizer("PSO_PYTHON")
        ctl.unpackOptimizerParameters(_optimizer_params(use_surrogate=False),
                                      _himmelblau_objfunc)
        _run_controller(ctl, 5000)
        best = float(np.ravel(ctl.get_optimized_outs())[0])
        assert best < 5.0, f"plain GUI-path run failed to converge: {best}"  # plumbing check; bounds as in tests/contract

    @pytest.mark.parametrize("sm_model,model_attr", [
        ("RADIAL_BASIS_FUNC", "RBFNetwork"),
        ("GAUSSIAN_PROCESS", "GaussianProcess"),
    ])
    def test_surrogate_run_fits_and_converges(self, integrator, repo_root_cwd,
                                              sm_model, model_attr):
        ctl = integrator.setOptimizer("PSO_PYTHON")
        ctl.unpackOptimizerParameters(_optimizer_params(use_surrogate=True,
                                                        sm_model=sm_model),
                                      _himmelblau_objfunc)
        # surrogate config must have resolved to a real model + internal class
        assert ctl.sm_approx is not None, "model approximator not configured"
        assert type(ctl.sm_approx).__name__ == model_attr
        assert ctl.sm_opt is not None, "internal optimizer class not configured"

        # instrument fit_model to prove the restored path actually runs
        fits = []
        orig_fit = ctl.fit_model
        ctl.fit_model = lambda x, y: (fits.append(np.shape(x)), orig_fit(x, y))[1]

        _run_controller(ctl, 5000)
        best = float(np.ravel(ctl.get_optimized_outs())[0])
        assert fits, ("surrogate never fit — the mixin boundary hook or the "
                      "restored fit_model path is broken")
        assert best < 5.0, f"surrogate-assisted run failed to converge: {best}"

    def test_surrogate_state_roundtrip_through_controller(self, integrator, repo_root_cwd):
        """get_export_configuration / set_import_configuration — the hooks the
        GUI save path uses — through a surrogate-enabled controller."""
        ctl = integrator.setOptimizer("PSO_PYTHON")
        ctl.unpackOptimizerParameters(_optimizer_params(use_surrogate=True),
                                      _himmelblau_objfunc)
        for _ in range(25):
            if ctl.checkOptimizerComplete():
                break
            ctl.step(); ctl.callObjective()
        export = ctl.get_export_configuration()
        # core swarm state present (key spelling differs between the vendored
        # Nov-2025 class, 'init_deviation', and the June-2026 standalone repo,
        # 'InitDeviation' -- accept either until the repos are re-vendored)
        for k in ("M", "iter", "lbound", "ubound", "Gb", "F_Gb"):
            assert k in export, f"missing swarm state key {k!r}"
        assert "init_deviation" in export or "InitDeviation" in export
        # runtime objects (surrogate model / internal optimizer) never leak
        assert not any("surrogate" in k.lower() for k in export)

        # import into a fresh controller and keep stepping: the state must
        # be consumable (this is what project Resume relies on)
        ctl2 = integrator.setOptimizer("PSO_PYTHON")
        ctl2.unpackOptimizerParameters(_optimizer_params(use_surrogate=True),
                                       _himmelblau_objfunc)
        ctl2.set_import_configuration(export)
        for _ in range(5):
            if ctl2.checkOptimizerComplete():
                break
            ctl2.step(); ctl2.callObjective()
        assert np.ravel(ctl2.get_optimized_outs()).size >= 1
