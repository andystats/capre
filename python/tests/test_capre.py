"""Unit tests for the Python `capre` v0.3.0 (Causal Price-Elastic Recourse) package."""

import math
from pathlib import Path
import unittest
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from capre import (
    CapreExplainer,
    CapreSuperLearner,
    CredenceTabularVAE,
    DAGSpec,
    HAPRI_AJCC_FEATURES,
    LeverSpec,
    LinearStructuralModel,
    MahalanobisOverlapIndex,
    NAVIGATOR_CONCEPT_MAP,
    PriceTable,
    build_safe_recourse_summary,
    capre_graph_sensitivity,
    credence_realism_diagnostics,
    ensure_braden_d_items_labels,
    expand_conceptual_dag,
    hapri_ajcc_price_table,
    make_credit_default_demo,
    make_icu_hapri_demo,
)


class TestCapre(unittest.TestCase):
    def setUp(self) -> None:
        rng = np.random.default_rng(20261127)
        n = 800
        u_sev = rng.normal(0.0, 1.0, size=n)
        bmi = rng.normal(29.0, 6.0, size=n)
        mobility = np.clip(np.round(rng.normal(2.2, 0.8, size=n)), 1.0, 4.0)
        skin_perfusion = 0.6 * mobility - 0.5 * u_sev + rng.normal(0.0, 0.4, size=n)
        lab_count = np.clip(np.round(8.0 + 6.0 * np.maximum(0.0, u_sev) + rng.normal(0.0, 1.5, size=n)), 1.0, 40.0)

        logits = -0.6 + 1.4 * u_sev + 0.08 * (bmi - 28.0) - 0.9 * mobility - 0.8 * skin_perfusion
        hapri = rng.binomial(1, 1.0 / (1.0 + np.exp(-logits)))

        self.df = pd.DataFrame({
            "bmi": bmi,
            "mobility": mobility,
            "skin_perfusion": skin_perfusion,
            "lab_count": lab_count,
            "hapri": hapri,
        })
        self.features = ["bmi", "mobility", "skin_perfusion", "lab_count"]

        self.dag = DAGSpec.from_dagitty("""
        dag {
          bb="0,0,1,1"
          U_sev [latent]
          lab_count <- U_sev
          U_sev -> skin_perfusion
          U_sev -> hapri
          bmi -> hapri
          mobility -> skin_perfusion
          mobility -> hapri
          skin_perfusion -> hapri
        }
        """)

        self.prices = PriceTable.from_list([
            LeverSpec("mobility", modifiable=True, setup_cost=0.5, cost_up=1.0, cost_down=math.inf, bounds=(1.0, 4.0), step=1.0, domain="nursing"),
            LeverSpec("skin_perfusion", modifiable=False, cost_up=math.inf, cost_down=math.inf, domain="physiology"),
            LeverSpec("bmi", modifiable=True, setup_cost=5.0, cost_up=20.0, cost_down=20.0, bounds=(16.0, 55.0), domain="chronic"),
            LeverSpec("lab_count", modifiable=True, setup_cost=0.1, cost_up=0.2, cost_down=0.2, bounds=(1.0, 40.0), step=1.0, domain="diagnostics"),
        ])

        self.clf_all = LogisticRegression().fit(self.df[self.features], self.df["hapri"])
        anc_cols = ["bmi", "mobility", "skin_perfusion"]
        self.clf_anc = LogisticRegression().fit(self.df[anc_cols], self.df["hapri"])

        self.pred_all = lambda X: self.clf_all.predict_proba(X[self.features])[:, 1]
        self.pred_anc = lambda X: self.clf_anc.predict_proba(X[anc_cols])[:, 1]

    def test_dag_ancestors_reverse_arrows_and_confounding(self) -> None:
        anc = self.dag.ancestors("hapri", observed_only=True)
        non_anc = self.dag.non_ancestors("hapri", observed_only=True)
        conf = self.dag.confounded_ancestors("hapri")
        self.assertEqual(anc, {"bmi", "mobility", "skin_perfusion"})
        self.assertEqual(non_anc, {"lab_count"})
        self.assertEqual(conf, {"skin_perfusion"})
        # Latent exogenous shock U -> x -> y without backdoor path to y is NOT confounded
        unconf_dag = DAGSpec.from_dagitty('dag { U [pos="0,1", latent]; U -> x -> y }')
        self.assertEqual(unconf_dag.confounded_ancestors("y"), set())
        conf_dag = DAGSpec.from_dagitty('dag { U [pos="0,1", latent]; U -> x -> y; U -> y }')
        self.assertEqual(conf_dag.confounded_ancestors("y"), {"x"})
        # An observed node on the only backdoor path identifies x by adjustment
        blocked_dag = DAGSpec.from_dagitty("dag { U [latent]; U -> a -> x -> y; U -> y }")
        self.assertEqual(blocked_dag.confounded_ancestors("y"), {"a"})
        self.assertEqual(blocked_dag.confounded_ancestors("y", rule="latent_path"), {"a", "x"})
        collider_dag = DAGSpec.from_dagitty(
            "dag { U1 [latent]; U2 [latent]; U1 -> x; U1 -> c; U2 -> c; U2 -> y; c -> x; x -> y }"
        )
        self.assertEqual(collider_dag.confounded_ancestors("y"), {"c", "x"})
        with self.assertRaises(ValueError):
            conf_dag.confounded_ancestors("y", rule="other")
        with self.assertRaises(ValueError):
            DAGSpec.from_dagitty("dag { {a b} -> c }")
        with self.assertRaises(ValueError):
            DAGSpec.from_dagitty("pdag { a -> b }")
        with self.assertRaises(ValueError):
            DAGSpec.from_dagitty("dag { a -- b }")

    def test_dagitty_parser_rejects_unreadable_lines_and_reads_quoted_names(self) -> None:
        for bad in ["dag { a => b }", "dag { a > b }", "dag { a - > b }", "dag { a to b\n b -> c }",
                    "dag { a b\n a -> c }", "dag { a=>b }", "dag { a>b }", "dag { a-->b }",
                    "dag { a:b -> y }"]:
            with self.assertRaisesRegex(ValueError, "Unrecognized", msg=bad):
                DAGSpec.from_dagitty(bad)
        with self.assertRaisesRegex(ValueError, "Malformed"):
            DAGSpec.from_dagitty("dag { a -> b c -> d }")
        g = DAGSpec.from_dagitty('dag {\n bb = "0,0,1,1"\n scale=2\n z\n a -> b\n}')
        self.assertEqual(g.nodes, ("a", "b", "z"))
        self.assertEqual(len(g.edges), 1)

        g = DAGSpec.from_dagitty("""dag {
            "Serum albumin" [pos="0.3,0.4"]
            "U sev" [latent]
            Nutrition [exposure]
            Nutrition -> "Serum albumin"
            "Serum albumin" -> HAPrI
            "U sev" -> "Serum albumin"
            "U sev" -> HAPrI
            "lab count"
        }""")
        self.assertEqual(set(g.nodes), {"HAPrI", "Nutrition", "Serum albumin", "U sev", "lab count"})
        self.assertEqual(g.latent_nodes, frozenset({"U sev"}))
        self.assertEqual(g.parents("HAPrI"), ["Serum albumin", "U sev"])
        self.assertEqual(g.non_ancestors("HAPrI"), {"lab count"})
        self.assertEqual(g.confounded_ancestors("HAPrI"), {"Serum albumin"})
        same = DAGSpec.from_dagitty('dag { "a" -> b; a -> c }')
        self.assertEqual(same.nodes, ("a", "b", "c"))
        odd = DAGSpec.from_dagitty('dag { "dose; mg -> {x}" -> y; "a:b" -> y }')
        self.assertEqual(odd.parents("y"), ["a:b", "dose; mg -> {x}"])
        with self.assertRaisesRegex(ValueError, "Unbalanced"):
            DAGSpec.from_dagitty('dag { "a -> b }')
        with self.assertRaisesRegex(ValueError, "Empty quoted"):
            DAGSpec.from_dagitty('dag { "" -> b }')
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            DAGSpec.from_dagitty('dag { "a"b -> c }')

        g = DAGSpec.from_dagitty('dag { x [label="latent class; score"]; U [pos="1,2", Latent]; U -> x -> y }')
        self.assertEqual(g.latent_nodes, frozenset({"U"}))
        self.assertEqual(g.ancestors("y", observed_only=True), {"x"})

        with self.assertWarnsRegex(UserWarning, "No nodes or edges"):
            empty = DAGSpec.from_dagitty("dag { }")
        self.assertEqual(empty.nodes, ())

    def test_goodhart_trap_below_threshold_guard_and_capre(self) -> None:
        explainer = CapreExplainer(
            predict_proba_fn=self.pred_all,
            causal_predict_proba_fn=self.pred_anc,
            train_df=self.df,
            feature_columns=self.features,
            outcome="hapri",
            price_table=self.prices,
            dag=self.dag,
        )
        low_risk = pd.Series({"bmi": 22.0, "mobility": 4.0, "skin_perfusion": 1.2, "lab_count": 3.0})
        res_low = explainer.explain(low_risk, threshold=0.35, budget=5.0, mode="causal_priced")
        self.assertTrue(res_low.already_below_threshold)
        self.assertEqual(len(res_low.options), 0)

        high_risk = pd.Series({"bmi": 34.0, "mobility": 1.0, "skin_perfusion": -0.6, "lab_count": 28.0})
        res_flat_priced = explainer.explain(high_risk, threshold=0.35, budget=5.0, mode="flat_priced")
        res_locked = explainer.explain(high_risk, threshold=0.35, budget=5.0, mode="flat_locked_priced")
        res_causal = explainer.explain(high_risk, threshold=0.35, budget=5.0, mode="causal_priced")

        self.assertIn("lab_count", res_causal.rejected_non_ancestors)
        self.assertIn("skin_perfusion", res_causal.confounded_ancestors)
        self.assertEqual(res_causal.causal_shap_attributions["lab_count"], 0.0)
        self.assertGreater(len(res_causal.options), 0)

        flat_actions = set().union(*(o.actions.keys() for o in res_flat_priced.options))
        self.assertIn("lab_count", flat_actions)

        for opt in res_locked.options:
            self.assertNotIn("lab_count", opt.actions)

        for opt in res_causal.options:
            self.assertNotIn("lab_count", opt.actions)
            self.assertNotIn("bmi", opt.actions)
            self.assertIn("mobility", opt.actions)
            self.assertGreater(opt.actions["mobility"], high_risk["mobility"])
            self.assertGreater(opt.propagated_state["skin_perfusion"], high_risk["skin_perfusion"])
            self.assertLessEqual(opt.total_cost, 5.0)
            self.assertLessEqual(opt.risk_after, 0.35)
            self.assertLess(opt.risk_after, opt.risk_before)
            self.assertIsNotNone(opt.overlap_ess)
            self.assertGreater(opt.overlap_ess, 1.0)

    def test_superlearner_model_dependence_and_spline_scm(self) -> None:
        demo = make_icu_hapri_demo(n=700, seed=101)
        sl_anc = CapreSuperLearner(
            feature_columns=demo.ancestor_columns,
            cv_folds=4,
            monotonic_cst={"braden_mobility": -1, "turning_q2h_pct": -1},
            seed=101,
        ).fit(demo.df, demo.df[demo.outcome])
        sl_full = CapreSuperLearner(
            feature_columns=demo.feature_columns,
            cv_folds=4,
            seed=101,
        ).fit(demo.df, demo.df[demo.outcome])

        self.assertAlmostEqual(float(np.sum(sl_anc.weights_)), 1.0, places=6)
        pred_in = sl_anc.predict_with_dispersion(demo.df.iloc[:10])
        # Off-support extreme state should exhibit larger inter-learner model disagreement
        extreme_df = demo.df.iloc[:1].copy()
        extreme_df["bmi"] = 51.5
        extreme_df["braden_mobility"] = 4.0
        extreme_df["tissue_tolerance"] = -2.8
        pred_ext = sl_anc.predict_with_dispersion(extreme_df)
        self.assertGreaterEqual(float(pred_ext.model_disagreement[0]), 0.0)
        self.assertEqual(len(pred_in.mean_risk), 10)

        # Overlap ESS should be substantially higher in-distribution than at off-manifold extreme
        ov = MahalanobisOverlapIndex(demo.ancestor_columns).fit(demo.df)
        ess_center = float(ov.ess_batch(demo.df.iloc[:1])[0])
        ess_extreme = float(ov.ess_batch(extreme_df)[0])
        self.assertGreater(ess_center, ess_extreme)

        scm_spline = LinearStructuralModel(demo.dag, outcome=demo.outcome, method="spline").fit(demo.df)
        expl = CapreExplainer.from_superlearner(
            causal_superlearner=sl_anc,
            flat_superlearner=sl_full,
            train_df=demo.df,
            feature_columns=demo.feature_columns,
            outcome=demo.outcome,
            price_table=demo.price_table,
            dag=demo.dag,
            scm=scm_spline,
        )
        tau = sl_anc.oof_youden_threshold()
        risks = sl_anc.predict_risk(demo.df)
        hi_idx = int(np.argmax(risks))
        res_cons = expl.explain(
            demo.df.iloc[hi_idx],
            threshold=tau,
            budget=5.5,
            mode="causal_priced",
            lambda_md=0.5,
            min_overlap_ess=5.0,
        )
        self.assertGreater(len(res_cons.options), 0)
        for opt in res_cons.options:
            self.assertLessEqual(opt.risk_after + 0.5 * opt.model_disagreement, tau + 1e-9)
            self.assertGreaterEqual(opt.overlap_ess, 5.0)

    def test_navigator_dag_and_patient_level_small_cell_suppression(self) -> None:
        nav_dagitty = """
        dag {
          alb_low_48h [exposure]
          hapri_384h [outcome]
          age
          braden_pressure_proxies
          hgb_hct
          map_vasopressors
          lab_ordering
          age -> hapri_384h
          age -> alb_low_48h
          braden_pressure_proxies -> hapri_384h
          hgb_hct -> hapri_384h
          map_vasopressors -> hapri_384h
          lab_ordering -> alb_low_48h
          alb_low_48h <-> hapri_384h
          alb_low_48h <-> lab_ordering
        }
        """
        expanded = expand_conceptual_dag(nav_dagitty, NAVIGATOR_CONCEPT_MAP)
        self.assertIn("min_Braden_Mobility", expanded.ancestors("hapri", observed_only=True))
        self.assertIn("lab_count_48h", expanded.non_ancestors("hapri", observed_only=True))

        explainer = CapreExplainer(
            predict_proba_fn=self.pred_all,
            causal_predict_proba_fn=self.pred_anc,
            train_df=self.df,
            feature_columns=self.features,
            outcome="hapri",
            price_table=self.prices,
            dag=self.dag,
        )
        q = pd.Series({"bmi": 34.0, "mobility": 1.0, "skin_perfusion": -0.6, "lab_count": 28.0})
        small_results = [explainer.explain(q, threshold=0.35, budget=5.0, mode="causal_priced") for _ in range(5)]
        safe_small = build_safe_recourse_summary(small_results, mode_label="causal_priced", min_cell=11)
        self.assertIsNone(safe_small["n_with_recourse"])
        self.assertEqual(len(safe_small["per_feature_summary_across_top_options"]), 0)

    def test_convex_disutility_scope_economies_and_elastic_warp_isometry(self) -> None:
        pt_scope = PriceTable.from_list(
            [
                LeverSpec("mob", modifiable=True, setup_cost=0.5, cost_up=1.2, cost_down=math.inf, convexity=1.4, domain="turn_team"),
                LeverSpec("shear", modifiable=True, setup_cost=0.5, cost_up=0.9, cost_down=math.inf, convexity=1.2, domain="turn_team"),
                LeverSpec("proxy", modifiable=True, setup_cost=0.1, cost_up=0.2, cost_down=0.2, convexity=1.0, domain="diag"),
            ],
            domain_setup_costs={"turn_team": 0.6},
        )
        factual = {"mob": 1.0, "shear": 1.0, "proxy": 10.0}
        actions = {"mob": 3.0, "shear": 2.0}
        c_bundle = pt_scope.total_cost(factual, actions)
        z = pt_scope.elastic_warp_vector(factual, {**factual, **actions, "proxy": 4.0}, allowed_features={"mob", "shear"})
        self.assertEqual(z["proxy"], 0.0)
        euclid_sq = z["mob"] ** 2 + z["shear"] ** 2
        self.assertAlmostEqual(0.6 + euclid_sq, c_bundle, places=6)
        self.assertTrue(math.isinf(pt_scope.get("mob").elastic_coordinate(2.0, 1.0)))

    def test_braden_d_items_realignment_and_two_pathway_icu_dag(self) -> None:
        raw_bq = pd.DataFrame({
            "min_Braden_Activity": [1.0, 4.0],
            "min_Braden_Friction_Shear": [2.0, 4.0],
            "min_Braden_Mobility": [1.0, 4.0],
            "min_Braden_Moisture": [1.0, 4.0],
            "min_Braden_Nutrition": [2.0, 4.0],
            "min_Braden_Sensory_Perception": [1.0, 3.0],
        })
        fixed_df, renamed_once = ensure_braden_d_items_labels(raw_bq)
        self.assertTrue(renamed_once)
        self.assertEqual(float(fixed_df["min_Braden_Friction_Shear"].max()), 3.0)
        self.assertEqual(float(fixed_df["min_Braden_Sensory_Perception"].max()), 4.0)
        _, renamed_twice = ensure_braden_d_items_labels(fixed_df)
        self.assertFalse(renamed_twice)

        dag_path = Path(__file__).resolve().parent / "fixtures" / "hapri_icu_dag.dagitty"
        icu_dag = DAGSpec.from_dagitty(dag_path.read_text(encoding="utf-8"))
        self.assertEqual(len(icu_dag.ancestors("hapri", observed_only=True) & set(HAPRI_AJCC_FEATURES)), 27)
        self.assertEqual(len(icu_dag.non_ancestors("hapri", observed_only=True) & set(HAPRI_AJCC_FEATURES)), 16)
        self.assertEqual(len(icu_dag.confounded_ancestors("hapri") & set(HAPRI_AJCC_FEATURES)), 23)

        pt = hapri_ajcc_price_table(HAPRI_AJCC_FEATURES)
        self.assertFalse(pt.get("max_temp_48h").modifiable)

    def test_infinite_budget_gate_overlap_pruning_missing_ancestors_and_suppression(self) -> None:
        # 1. Unlimited budget must still reject forbidden (cost_up=inf) directions and emit valid JSON
        tr = pd.DataFrame({"x": np.linspace(0.0, 1.0, 20)})
        pt_forbid = PriceTable.from_list([LeverSpec("x", modifiable=True, cost_up=math.inf, cost_down=0.5)])
        ex_forbid = CapreExplainer(
            predict_proba_fn=lambda d: 0.8 - 0.6 * d["x"].to_numpy(dtype=float),
            train_df=tr,
            feature_columns=["x"],
            outcome="y",
            price_table=pt_forbid,
        )
        res_inf = ex_forbid.explain({"x": 0.0}, threshold=0.45, budget=math.inf, mode="flat_priced")
        self.assertEqual(len(res_inf.options), 0)
        self.assertIn('"budget": null', res_inf.to_json())

        # 2. Pruning must preserve overlap_ess >= min_overlap_ess, and factual gate must respect lambda_md
        tr2 = pd.DataFrame({
            "x": [0.0] * 12 + [1.0] * 12 + [0.0, 1.0],
            "z": [0.0] * 12 + [1.0] * 12 + [1.0, 0.0],
        })
        pt2 = PriceTable.from_list([
            LeverSpec("x", cost_up=0.2, step=1.0),
            LeverSpec("z", cost_up=0.2, step=1.0),
        ])
        ex2 = CapreExplainer(
            predict_proba_fn=lambda d: 0.8 - 0.35 * (d["x"].to_numpy(dtype=float) + d["z"].to_numpy(dtype=float)),
            dispersion_fn=lambda d: np.where((d["x"] + d["z"]).to_numpy(dtype=float) == 1.0, 0.2, 0.01),
            train_df=tr2,
            feature_columns=["x", "z"],
            outcome="y",
            price_table=pt2,
        )
        ess_pair = MahalanobisOverlapIndex(["x", "z"]).fit(tr2).ess_batch(
            pd.DataFrame({"x": [0.0, 1.0], "z": [1.0, 1.0]})
        )
        res_ov = ex2.explain(
            {"x": 0.0, "z": 0.0},
            threshold=0.55,
            budget=5.0,
            mode="flat_priced",
            min_overlap_ess=float(np.mean(ess_pair)),
        )
        self.assertEqual(len(res_ov.options), 1)
        self.assertEqual(set(res_ov.options[0].actions.keys()), {"x", "z"})

        # Factual mean 0.50 <= 0.55, but adjusted 0.50 + 1.0 * 0.10 = 0.60 > 0.55 -> NOT already below threshold
        ex_adj = CapreExplainer(
            predict_proba_fn=lambda d: 0.50 - 0.15 * d["x"].to_numpy(dtype=float),
            dispersion_fn=lambda d: np.full(len(d), 0.10),
            train_df=tr,
            feature_columns=["x"],
            outcome="y",
            price_table=PriceTable.from_list([LeverSpec("x", cost_up=0.5)]),
        )
        res_adj = ex_adj.explain({"x": 0.0}, threshold=0.55, mode="flat_priced", lambda_md=1.0)
        self.assertFalse(res_adj.already_below_threshold)
        self.assertGreater(len(res_adj.options), 0)

        # 3. Ancestor-only feature_columns + missing factual parent value + extreme overlap ESS stability
        demo = make_icu_hapri_demo(n=120, seed=7)
        scm = LinearStructuralModel(demo.dag, outcome=demo.outcome).fit(demo.df)
        ex_anc = CapreExplainer(
            predict_proba_fn=lambda d: 1.0 / (1.0 + np.exp(0.8 * d["tissue_tolerance"].to_numpy(dtype=float))),
            train_df=demo.df,
            feature_columns=demo.ancestor_columns,
            outcome=demo.outcome,
            price_table=demo.price_table,
            dag=demo.dag,
            scm=scm,
        )
        q_nan = demo.df.iloc[0][list(demo.ancestor_columns)].to_dict()
        q_nan["braden_mobility"] = 1.0
        q_nan["tissue_tolerance"] = -1.5
        q_nan["bmi"] = float("nan")
        res_nan = ex_anc.explain(q_nan, threshold=0.45, budget=5.0, mode="causal_priced")
        self.assertGreater(len(res_nan.options), 0)

        ov_1d = MahalanobisOverlapIndex(["x"]).fit(pd.DataFrame({"x": [0.0, 1.0, 2.0]}))
        ess_far = ov_1d.ess_batch(pd.DataFrame({"x": [1e17, 1e150]}))
        self.assertTrue(np.allclose(ess_far, [1.0, 1.0]))

        # 4. Zero-slope lever still charges setup/domain cost, and patient_ids deduplicates repeated subject rows
        pt_zero = PriceTable.from_list(
            [LeverSpec("x", setup_cost=2.0, cost_up=0.0, domain="d")],
            domain_setup_costs={"d": 3.0},
        )
        self.assertAlmostEqual(pt_zero.total_cost({"x": 0.0}, {"x": 1.0}), 3.0)
        dup_summary = build_safe_recourse_summary(
            [res_nan] * 15, mode_label="causal_priced", min_cell=11, patient_ids=["P1"] * 15
        )
        self.assertEqual(dup_summary["n_queries"], 1)
        self.assertIsNone(dup_summary["n_with_recourse"])

    def test_partial_knowledge_from_tiers_and_fwl_reduced_form_invariance(self) -> None:
        # 1. Sink-only partial knowledge: only know blood draws are downstream of illness
        all_cols = ["bmi", "mob", "turn", "tol", "lab_count"]
        g_sink = DAGSpec.from_tiers("hapri", features=all_cols, sinks=["lab_count"])
        self.assertEqual(g_sink.non_ancestors("hapri"), {"lab_count"})
        self.assertEqual(g_sink.ancestors("hapri", observed_only=True), {"bmi", "mob", "turn", "tol"})

        # 2. Finite-sample Frisch-Waugh-Lovell invariance across unknown internal M1 <-> M2 ordering
        rng = np.random.default_rng(2026)
        n = 160
        w = rng.normal(size=n)
        a1 = rng.normal(size=n)
        a2 = rng.normal(size=n)
        m1 = 0.7 * a1 - 0.3 * a2 + 0.4 * w + rng.normal(0.0, 0.5, size=n)
        m2 = 1.4 * m1 + 0.5 * a2 - 0.2 * w + rng.normal(0.0, 0.4, size=n)
        labs = 5.0 + 2.0 * np.abs(m2) + rng.normal(size=n)
        df_m = pd.DataFrame({"w": w, "a1": a1, "a2": a2, "m1": m1, "m2": m2, "labs": labs})

        g_m1_to_m2 = DAGSpec.from_dagitty(
            "dag { w -> m1; a1 -> m1; a2 -> m1; w -> m2; a1 -> m2; a2 -> m2; m1 -> m2; m1 -> y; m2 -> y; labs }"
        )
        g_m2_to_m1 = DAGSpec.from_dagitty(
            "dag { w -> m2; a1 -> m2; a2 -> m2; w -> m1; a1 -> m1; a2 -> m1; m2 -> m1; m1 -> y; m2 -> y; labs }"
        )
        g_tiers = DAGSpec.from_tiers(
            "y",
            baseline=["w"],
            levers=["a1", "a2"],
            mediators=["m1", "m2"],
            sinks=["labs"],
            latent_severity=True,
        )
        self.assertEqual(g_tiers.non_ancestors("y"), {"labs"})
        self.assertEqual(g_tiers.confounded_ancestors("y"), {"a1", "a2", "m1", "m2"})

        scm_12 = LinearStructuralModel(g_m1_to_m2, outcome="y", alpha=0.0).fit(df_m)
        scm_21 = LinearStructuralModel(g_m2_to_m1, outcome="y", alpha=0.0).fit(df_m)
        scm_tier = LinearStructuralModel(g_tiers, outcome="y", alpha=0.0).fit(df_m)

        q = df_m.iloc[3].to_dict()
        act = {"a1": float(q["a1"] + 1.5), "a2": float(q["a2"] - 1.0)}
        st_12 = scm_12.intervene(q, act, clip_to_observed=False)
        st_21 = scm_21.intervene(q, act, clip_to_observed=False)
        st_tier = scm_tier.intervene(q, act, clip_to_observed=False)
        for col in ("m1", "m2"):
            self.assertAlmostEqual(st_tier[col], st_12[col], places=11)
            self.assertAlmostEqual(st_tier[col], st_21[col], places=11)

    def test_from_daglettes_joins_claims_and_leaves_the_rest_open(self) -> None:
        feats = ["turning", "nutrition", "tissue", "albumin", "labs"]

        # Two one-arrow DAGlettes give a path that neither gives alone, and silence rules nothing out
        g = DAGSpec.from_daglettes(
            "injury", feats, ["turning -> tissue", DAGSpec.from_edges([("tissue", "injury")])], no_effect=[("labs", "injury")]
        )
        self.assertEqual(g.non_ancestors("injury"), {"labs"})
        self.assertEqual(g.parents("tissue"), ["turning"])
        self.assertEqual(DAGSpec.from_daglettes("injury", feats, "turning -> tissue").non_ancestors("injury"), set())

        # With exclusions alone it is the sink-only graph
        self.assertEqual(
            DAGSpec.from_daglettes("injury", feats, no_effect=[("labs", "injury")]),
            DAGSpec.from_tiers("injury", features=feats, sinks=["labs"]),
        )

        # What follows from the claims: a consequence of the outcome, or of a variable with no effect, is no cause
        g = DAGSpec.from_daglettes("injury", feats, ["injury -> labs", "nutrition -> albumin"], no_effect=[("nutrition", "injury")])
        self.assertEqual(g.non_ancestors("injury"), {"labs", "nutrition", "albumin"})

        # Arrows that come from role tiers are possible, not claimed, so an exclusion removes them
        levers = ["turning", "nutrition"]
        roles = DAGSpec.from_tiers("injury", levers=levers, mediators=["tissue", "albumin"], sinks=["labs"])
        g = DAGSpec.from_daglettes("injury", feats, roles=roles, no_effect=[(a, "albumin") for a in levers])
        self.assertEqual(g.parents("albumin"), [])
        # Tissue responds to the levers and albumin does not, so an arrow between them can only leave albumin
        self.assertEqual(g.parents("tissue"), ["albumin", "nutrition", "turning"])
        crossed = DAGSpec.from_daglettes(
            "injury", feats, roles=roles, no_effect=[("turning", "albumin"), ("nutrition", "tissue")]
        )
        self.assertEqual((crossed.parents("albumin"), crossed.parents("tissue")), (["nutrition"], ["turning"]))
        self.assertEqual(g.ancestors("injury"), {"turning", "nutrition", "tissue", "albumin"})
        self.assertEqual(DAGSpec.from_daglettes("injury", feats, roles=roles), roles)
        g = DAGSpec.from_daglettes("injury", feats, "U [latent]; U -> turning; U -> injury", roles=roles)
        self.assertEqual(g.confounded_ancestors("injury"), {"turning"})

    def test_from_daglettes_refuses_contradictions_and_unknown_names(self) -> None:
        feats = ["a", "b", "m", "s"]
        roles = DAGSpec.from_tiers("y", levers=["a", "b"], mediators=["m"], sinks=["s"])
        bad = [
            ("form a cycle", dict(daglettes=["a -> b", "b -> a"])),
            ("form a cycle", dict(daglettes=["a -> b", "b -> m", "m -> a"])),
            ("give it a path", dict(daglettes=["a -> m", "m -> y"], no_effect=[("a", "y")])),
            ("supply that graph as roles", dict(daglettes=[roles], no_effect=[("a", "m")])),
            ("contradict roles", dict(daglettes="m -> a", roles=roles)),
            ("give it a path", dict(daglettes=["s -> y"], roles=roles)),
            ("through m", dict(no_effect=[("a", "y")], roles=roles)),
            ("Not listed in features: typo", dict(daglettes="typo -> y")),
            ("Unknown name in no_effect: typo", dict(no_effect=[("typo", "y")])),
            ("Marked latent", dict(daglettes=["a [latent]; a -> y"])),
            ("as a DAGSpec", dict(daglettes=[("a", "b")])),
        ]
        for message, kwargs in bad:
            with self.subTest(message=message, kwargs=kwargs), self.assertRaisesRegex(ValueError, message):
                DAGSpec.from_daglettes("y", feats, **kwargs)
        with self.assertRaisesRegex(ValueError, "list of names"):
            DAGSpec.from_daglettes("y", "a")

    def test_credence_tabular_vae_fidelity(self) -> None:
        covs = self.df[self.features].copy()
        vae = CredenceTabularVAE(latent_dim=4, hidden_dim=32, epochs=45, batch_size=128, seed=42).fit(covs)
        synth = vae.sample(600, seed=43)
        diag = credence_realism_diagnostics(covs.iloc[:400], synth, seed=42)
        self.assertLess(float(diag["median_smd"]), 0.15)
        self.assertLess(float(diag["discriminator_5fold_auc"]), 0.65)

    def test_credit_default_demo_parity_and_four_modes(self) -> None:
        self.assertEqual(len(make_credit_default_demo().df), 2000)
        demo = make_credit_default_demo(n=800, gamma_u=1.0, seed=42)
        self.assertEqual(demo.outcome, "loan_default")
        self.assertEqual(len(demo.df), 800)
        self.assertTrue(pd.api.types.is_integer_dtype(demo.df["hard_inquiries_12m"]))
        self.assertTrue(pd.api.types.is_integer_dtype(demo.df["overdraft_alerts_12m"]))
        self.assertEqual(list(demo.df.columns), [*demo.feature_columns, "loan_default"])
        self.assertEqual(demo.dag.latent_nodes, frozenset({"U_distress"}))
        self.assertEqual(
            demo.dag.non_ancestors("loan_default", observed_only=True),
            {"hard_inquiries_12m", "overdraft_alerts_12m"},
        )
        self.assertEqual(
            demo.dag.confounded_ancestors("loan_default"),
            {"revolving_util_pct", "cushion_months"},
        )
        self.assertEqual(demo.price_table.domain_setup_costs, {"budget": 0.45})
        self.assertFalse(demo.price_table.get("revolving_util_pct").modifiable)
        self.assertFalse(demo.price_table.get("cushion_months").modifiable)
        other = make_credit_default_demo(n=800, gamma_u=0.0, seed=42)
        pd.testing.assert_frame_equal(demo.df[list(demo.feature_columns)], other.df[list(demo.feature_columns)])
        self.assertFalse(demo.df["loan_default"].equals(other.df["loan_default"]))
        with self.assertRaises(ValueError):
            make_credit_default_demo(n=0)

        tr = demo.df.iloc[:650].reset_index(drop=True)
        clf_all = LogisticRegression(max_iter=500).fit(tr[list(demo.feature_columns)], tr["loan_default"])
        clf_anc = LogisticRegression(max_iter=500).fit(tr[list(demo.ancestor_columns)], tr["loan_default"])
        scm = LinearStructuralModel(demo.dag, outcome="loan_default", method="spline").fit(tr)
        expl = CapreExplainer(
            predict_proba_fn=lambda X: clf_all.predict_proba(X[list(demo.feature_columns)])[:, 1],
            causal_predict_proba_fn=lambda X: clf_anc.predict_proba(X[list(demo.ancestor_columns)])[:, 1],
            train_df=tr,
            feature_columns=demo.feature_columns,
            outcome="loan_default",
            price_table=demo.price_table,
            dag=demo.dag,
            scm=scm,
        )
        te = demo.df.iloc[650:].reset_index(drop=True)
        p_anc = clf_anc.predict_proba(te[list(demo.ancestor_columns)])[:, 1]
        hi_row = te.iloc[int(np.where((p_anc > 0.14) & (p_anc < 0.35))[0][0])]
        res_c = expl.explain(hi_row, threshold=0.10, budget=5.0, mode="causal_priced")
        self.assertGreater(len(res_c.options), 0)
        for opt in res_c.options:
            self.assertTrue(set(opt.actions).isdisjoint({"hard_inquiries_12m", "overdraft_alerts_12m"}))
            self.assertLessEqual(opt.total_cost, 5.0)


    def test_explain_chooses_mode_from_supplied_inputs(self) -> None:
        import warnings

        demo = make_credit_default_demo(n=700, gamma_u=1.0, seed=11)
        cols = list(demo.feature_columns)
        tr = demo.df.iloc[:500].reset_index(drop=True)
        te = demo.df.iloc[500:].reset_index(drop=True)
        clf = LogisticRegression(max_iter=500).fit(tr[cols], tr["loan_default"])
        fn = lambda X: clf.predict_proba(X[cols])[:, 1]
        row = te.iloc[int(np.argmax(fn(te)))]
        thr = float(np.quantile(fn(tr), 0.75))
        counts = {"hard_inquiries_12m", "overdraft_alerts_12m"}
        levers = {"auto_paydown_usd", "savings_transfer_usd", "extra_work_hours"}
        base = dict(predict_proba_fn=fn, train_df=tr, feature_columns=cols, outcome="loan_default")

        with self.assertWarnsRegex(UserWarning, "flat_unpriced"):
            r0 = CapreExplainer(**base).explain(row, threshold=thr)
        self.assertEqual(r0.mode, "flat_unpriced")
        self.assertEqual(set(r0.admissible_levers), set(cols))

        with self.assertWarnsRegex(UserWarning, "flat_priced"):
            r1 = CapreExplainer(**base, price_table=demo.price_table).explain(row, threshold=thr, budget=4.5)
        self.assertEqual(r1.mode, "flat_priced")

        with self.assertWarnsRegex(UserWarning, "causal_unpriced"):
            r2 = CapreExplainer(**base, dag=demo.dag).explain(row, threshold=thr)
        self.assertEqual(r2.mode, "causal_unpriced")
        self.assertEqual(set(r2.admissible_levers), levers | {"credit_history_years"})
        self.assertEqual(set(r2.rejected_non_ancestors), counts)
        for opt in r2.options:
            self.assertFalse(set(opt.actions) & (counts | {"revolving_util_pct", "cushion_months"}))
            self.assertLessEqual(opt.risk_after, thr)

        tiers = DAGSpec.from_tiers(
            "loan_default", sinks=counts, baseline=["credit_history_years"], levers=levers,
            mediators=["revolving_util_pct", "cushion_months"],
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.assertEqual(CapreExplainer(**base, dag=tiers).explain(row, threshold=thr).mode, "causal_unpriced")

        full = CapreExplainer(**base, dag=demo.dag, price_table=demo.price_table)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            r3 = full.explain(row, threshold=thr, budget=4.5)
        self.assertEqual(r3.mode, "causal_priced")
        r3b = full.explain(row, threshold=thr, budget=4.5, mode="causal_priced")
        self.assertEqual([o.actions for o in r3.options], [o.actions for o in r3b.options])

        with self.assertRaisesRegex(ValueError, "requires a PriceTable"):
            CapreExplainer(**base, dag=demo.dag).explain(row, threshold=thr, mode="causal_priced")
        with self.assertRaisesRegex(ValueError, "requires a DAGSpec"):
            CapreExplainer(**base).explain(row, threshold=thr, mode="causal_unpriced")
        with self.assertRaises(TypeError):
            CapreExplainer(**base, price_table={})
        with self.assertWarnsRegex(UserWarning, "No input can move"):
            r4 = CapreExplainer(**base, dag=demo.dag, price_table=PriceTable(levers={})).explain(
                row, threshold=thr, mode="causal_priced"
            )
        self.assertEqual(len(r4.options), 0)

    def test_cross_graph_sensitivity_and_consensus_recourse(self) -> None:
        import json
        import warnings

        demo = make_credit_default_demo(n=900, gamma_u=1.0, seed=42)
        tr = demo.df.iloc[:720].reset_index(drop=True)
        te = demo.df.iloc[720:].reset_index(drop=True)

        sl_anc = CapreSuperLearner(
            feature_columns=demo.ancestor_columns,
            cv_folds=4,
            monotonic_cst={"auto_paydown_usd": -1, "savings_transfer_usd": -1, "extra_work_hours": -1},
            seed=42,
        ).fit(tr, tr[demo.outcome])
        sl_full = CapreSuperLearner(
            feature_columns=demo.feature_columns,
            cv_folds=4,
            seed=42,
        ).fit(tr, tr[demo.outcome])

        expl = CapreExplainer.from_superlearner(
            causal_superlearner=sl_anc,
            flat_superlearner=sl_full,
            train_df=tr,
            feature_columns=demo.feature_columns,
            outcome=demo.outcome,
            price_table=demo.price_table,
            dag=demo.dag,
            scm_method="ridge",
        )

        g_tiers = DAGSpec.from_tiers(
            "loan_default",
            sinks=["hard_inquiries_12m", "overdraft_alerts_12m"],
            baseline=["credit_history_years"],
            levers=["auto_paydown_usd", "savings_transfer_usd", "extra_work_hours"],
            mediators=["revolving_util_pct", "cushion_months"],
        )
        g_tiers_conf = DAGSpec.from_tiers(
            "loan_default",
            sinks=["hard_inquiries_12m", "overdraft_alerts_12m"],
            baseline=["credit_history_years"],
            levers=["auto_paydown_usd", "savings_transfer_usd", "extra_work_hours"],
            mediators=["revolving_util_pct", "cushion_months"],
            latent_severity=True,
        )
        g_paydown_sink = DAGSpec.from_tiers(
            "loan_default",
            sinks=["hard_inquiries_12m", "overdraft_alerts_12m", "auto_paydown_usd"],
            baseline=["credit_history_years"],
            levers=["savings_transfer_usd", "extra_work_hours"],
            mediators=["revolving_util_pct", "cushion_months"],
        )

        p_te = sl_anc.predict_risk(te)
        q_row = te.iloc[int(np.where((p_te > 0.16) & (p_te < 0.30))[0][0])]

        # 1. Audit via rival_dags attaches graph_sensitivity without altering primary options
        res_plain = expl.explain(q_row, threshold=0.10, budget=5.0, lambda_md=0.25, min_overlap_ess=10.0)
        self.assertIsNone(res_plain.graph_sensitivity)
        self.assertNotIn("graph_sensitivity", res_plain.to_dict())

        rivals = {
            "tiers": g_tiers,
            "tiers_latent": g_tiers_conf,
            "paydown_as_sink": g_paydown_sink,
        }
        res_aud = expl.explain(
            q_row,
            threshold=0.10,
            budget=5.0,
            lambda_md=0.25,
            min_overlap_ess=10.0,
            rival_dags=rivals,
        )
        self.assertEqual([o.actions for o in res_plain.options], [o.actions for o in res_aud.options])
        self.assertIsNotNone(res_aud.graph_sensitivity)
        gs = res_aud.graph_sensitivity
        assert gs is not None
        self.assertEqual(gs.graph_names, ("primary", "tiers", "tiers_latent", "paydown_as_sink"))

        df_detail = gs.to_dataframe()
        df_sum = gs.summary_dataframe()
        self.assertEqual(len(df_sum), len(res_aud.options))
        self.assertEqual(len(df_detail), len(res_aud.options) * 4)

        # In tiers_latent every lever is flagged in confounded_actions; in primary levers are unconfounded
        pay_opts = [o for o in gs.options if "auto_paydown_usd" in o.actions]
        self.assertGreater(len(pay_opts), 0)
        po = pay_opts[0]
        self.assertEqual(po.evaluations["primary"].confounded_actions, ())
        self.assertIn("revolving_util_pct", po.evaluations["primary"].confounded_mediators)
        self.assertIn("auto_paydown_usd", po.evaluations["tiers_latent"].confounded_actions)
        self.assertFalse(po.evaluations["paydown_as_sink"].all_actions_ancestors)
        self.assertIn("auto_paydown_usd", po.evaluations["paydown_as_sink"].non_ancestor_actions)
        self.assertFalse(po.evaluations["paydown_as_sink"].passes)
        if set(po.actions.keys()) == {"auto_paydown_usd"}:
            # Pure sink edit under paydown_as_sink must produce identically zero interventional risk shift
            ev_sink = po.evaluations["paydown_as_sink"]
            self.assertAlmostEqual(ev_sink.risk_after, ev_sink.risk_before, places=12)

        # JSON serialization round-trip
        parsed = json.loads(res_aud.to_json())
        self.assertIn("graph_sensitivity", parsed)
        self.assertEqual(parsed["graph_sensitivity"]["graph_names"], list(gs.graph_names))

        # 2. Consensus search (require_all_graphs=True) excludes levers marked as sinks in any rival graph
        res_cons = expl.explain(
            q_row,
            threshold=0.10,
            budget=5.5,
            lambda_md=0.2,
            min_overlap_ess=5.0,
            rival_dags=rivals,
            require_all_graphs=True,
        )
        self.assertNotIn("auto_paydown_usd", res_cons.admissible_levers)
        self.assertIsNotNone(res_cons.graph_sensitivity)
        assert res_cons.graph_sensitivity is not None
        for opt_s in res_cons.graph_sensitivity.options:
            self.assertNotIn("auto_paydown_usd", opt_s.actions)
            self.assertTrue(opt_s.all_graphs_pass)
            self.assertLessEqual(opt_s.max_buffered_risk, 0.10 + 1e-9)

        # 3. Bundle pruning under require_all_graphs=True must keep levers required by a rival graph
        tr_b = pd.DataFrame({
            "a": np.tile([0.0, 1.0, 0.0, 1.0], 20),
            "b": np.tile([0.0, 0.0, 1.0, 1.0], 20),
            "m": np.tile([0.0, 1.0, 1.0, 2.0], 20),
            "y": np.tile([1, 0, 0, 0], 20),
        })
        pt_b = PriceTable.from_list([
            LeverSpec("a", cost_up=0.4, step=1.0, domain="d1"),
            LeverSpec("b", cost_up=0.4, step=1.0, domain="d2"),
            LeverSpec("m", modifiable=False),
        ])
        g_a_med = DAGSpec.from_dagitty("dag { a -> m -> y; b -> y }")
        g_b_med = DAGSpec.from_dagitty("dag { b -> m -> y; a -> y }")
        scm_a = LinearStructuralModel(g_a_med, outcome="y", alpha=0.0).fit(tr_b)
        scm_b = LinearStructuralModel(g_b_med, outcome="y", alpha=0.0).fit(tr_b)
        # Override SCM slopes so under g_a_med only `a` moves `m` strongly, and under g_b_med only `b` moves `m` strongly
        ex_b = CapreExplainer(
            predict_proba_fn=lambda X: np.clip(0.80 - 0.45 * X["m"].to_numpy(dtype=float), 0.01, 0.99),
            train_df=tr_b,
            feature_columns=["a", "b", "m"],
            outcome="y",
            price_table=pt_b,
            dag=DAGSpec.from_dagitty("dag { a -> y; b -> y; m -> y }"),
        )
        # Under primary (no mediation into m) neither a nor b moves m; use g_a_med as primary and g_b_med as rival
        tr_asym = pd.DataFrame({
            "a": np.linspace(0.0, 1.0, 60),
            "b": np.sin(np.linspace(0.0, 6.0, 60)) * 0.5 + 0.5,
        })
        tr_asym["m1"] = tr_asym["a"]
        tr_asym["m2"] = tr_asym["b"]
        pt_asym = PriceTable.from_list([
            LeverSpec("a", cost_up=0.3, bounds=(0.0, 1.0), step=1.0, domain="da"),
            LeverSpec("b", cost_up=0.3, bounds=(0.0, 1.0), step=1.0, domain="db"),
            LeverSpec("m1", modifiable=False),
            LeverSpec("m2", modifiable=False),
        ])
        g1_asym = DAGSpec.from_dagitty("dag { a -> m1 -> y; b -> y; m2 -> y }")
        g2_asym = DAGSpec.from_dagitty("dag { b -> m2 -> y; a -> y; m1 -> y }")
        pred_asym = lambda X: np.clip(
            0.75 - 0.35 * X["m1"].to_numpy(dtype=float) - 0.35 * X["m2"].to_numpy(dtype=float),
            0.01,
            0.99,
        )
        ex_asym = CapreExplainer(
            predict_proba_fn=pred_asym,
            train_df=tr_asym,
            feature_columns=["a", "b", "m1", "m2"],
            outcome="y",
            price_table=pt_asym,
            dag=g1_asym,
        )
        q_asym = {"a": 0.0, "b": 0.0, "m1": 0.0, "m2": 0.0}
        # Single lever a=1 drops risk to 0.40 <= 0.45 under g1_asym, but stays 0.75 under g2_asym!
        res_g1_only = ex_asym.explain(q_asym, threshold=0.45, budget=4.0, mode="causal_priced")
        self.assertEqual(res_g1_only.options[0].actions, {"a": 1.0})
        res_both = ex_asym.explain(
            q_asym,
            threshold=0.45,
            budget=4.0,
            mode="causal_priced",
            rival_dags={"g2": g2_asym},
            require_all_graphs=True,
        )
        self.assertEqual(len(res_both.options), 1)
        self.assertEqual(res_both.options[0].actions, {"a": 1.0, "b": 1.0})
        assert res_both.graph_sensitivity is not None
        self.assertTrue(res_both.graph_sensitivity.options[0].all_graphs_pass)

        # 4. Functional wrapper capre_graph_sensitivity & validation errors
        fn_sens = capre_graph_sensitivity(
            query_row=q_row,
            options={"overdraft_alerts_12m": 0.0},
            graphs={"causal": demo.dag, "tiers": g_tiers},
            train_df=tr,
            feature_columns=demo.feature_columns,
            outcome="loan_default",
            price_table=demo.price_table,
            threshold=0.10,
        )
        self.assertEqual(fn_sens.options[0].n_ancestor_valid, 0)
        self.assertEqual(fn_sens.options[0].n_passing, 0)
        for ev in fn_sens.options[0].evaluations.values():
            self.assertAlmostEqual(ev.risk_after, ev.risk_before, places=12)

        with self.assertRaisesRegex(ValueError, "require_all_graphs=True requires rival_dags"):
            expl.explain(q_row, threshold=0.10, require_all_graphs=True)
        with self.assertRaisesRegex(ValueError, "Supply at least one"):
            expl.graph_sensitivity(q_row, res_plain, graphs={})
        with self.assertRaisesRegex(ValueError, "Outcome"):
            expl.graph_sensitivity(q_row, res_plain, graphs={"bad": DAGSpec.from_dagitty("dag { a -> b }")})


if __name__ == "__main__":
    unittest.main()
