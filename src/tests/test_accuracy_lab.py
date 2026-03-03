import unittest

import pandas as pd

from src.revamp_analytics import AccuracyMethodConfig, compute_accuracy_metrics


def _sample_df() -> pd.DataFrame:
    # alarmid 1: TP
    # alarmid 2: TN (invalidated, predicted negative)
    # alarmid 3: FP (manual delete, predicted positive)
    # alarmid 4: FN (validated true, predicted negative)
    # alarmid 5: reviewed validated false, predicted positive (FP)
    # alarmid 6: unreviewed predicted positive
    return pd.DataFrame(
        [
            {"alarmid": "1", "is_status_true": 1, "is_validated_true": 1, "is_validated_false": 0, "is_manual_false": 0, "is_reason59": 0, "is_reviewed_universe": 1},
            {"alarmid": "2", "is_status_true": 0, "is_validated_true": 0, "is_validated_false": 0, "is_manual_false": 0, "is_reason59": 1, "is_reviewed_universe": 1},
            {"alarmid": "3", "is_status_true": 1, "is_validated_true": 0, "is_validated_false": 0, "is_manual_false": 1, "is_reason59": 0, "is_reviewed_universe": 1},
            {"alarmid": "4", "is_status_true": 0, "is_validated_true": 1, "is_validated_false": 0, "is_manual_false": 0, "is_reason59": 0, "is_reviewed_universe": 1},
            {"alarmid": "5", "is_status_true": 1, "is_validated_true": 0, "is_validated_false": 1, "is_manual_false": 0, "is_reason59": 0, "is_reviewed_universe": 1},
            {"alarmid": "6", "is_status_true": 1, "is_validated_true": 0, "is_validated_false": 0, "is_manual_false": 0, "is_reason59": 0, "is_reviewed_universe": 0},
        ]
    )


class AccuracyLabTests(unittest.TestCase):
    def test_method_a_reviewed_universe(self) -> None:
        df = _sample_df()
        cfg = AccuracyMethodConfig(method="A")
        out = compute_accuracy_metrics(df, cfg)
        self.assertEqual(out["evaluated_alerts"], 5.0)
        self.assertEqual(out["tp"], 1.0)
        self.assertEqual(out["fn"], 1.0)
        self.assertEqual(out["tn"], 1.0)
        self.assertEqual(out["fp"], 2.0)

    def test_method_b_excludes_manual(self) -> None:
        df = _sample_df()
        cfg = AccuracyMethodConfig(method="B")
        out = compute_accuracy_metrics(df, cfg)
        # Row 3 manual false is excluded from B universe.
        self.assertEqual(out["evaluated_alerts"], 4.0)
        self.assertEqual(out["tp"], 1.0)
        self.assertEqual(out["fn"], 1.0)
        self.assertEqual(out["tn"], 1.0)
        self.assertEqual(out["fp"], 1.0)

    def test_method_c_baseline_only(self) -> None:
        df = _sample_df()
        cfg = AccuracyMethodConfig(method="C")
        out = compute_accuracy_metrics(df, cfg)
        self.assertTrue(pd.notna(out["predicted_positive_rate"]))
        self.assertTrue(pd.notna(out["validated_positive_rate"]))
        self.assertTrue(pd.notna(out["coverage"]))
        self.assertTrue(pd.isna(out["accuracy"]))

    def test_method_e_unrestricted_unknown_as_negative(self) -> None:
        df = _sample_df()
        cfg = AccuracyMethodConfig(
            method="E",
            restrict_to_reviewed_universe=False,
            include_manual_deletes_in_fp=True,
            treat_invalidated_as_tn=True,
            unknown_as_negative_when_unrestricted=True,
        )
        out = compute_accuracy_metrics(df, cfg)
        self.assertEqual(out["total_alerts"], 6.0)
        # Unreviewed row is treated as negative; since predicted positive it contributes to FP.
        self.assertGreaterEqual(out["fp"], 3.0)


if __name__ == "__main__":
    unittest.main()

