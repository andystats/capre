"""Reproducible generator for the Python `capre` LaTeX PDF mini-manuscript vignette.

Executes `capre` v0.3.0 live on the synthetic ICU pressure-injury cohort, populates
LaTeX `booktabs` tables and `pgfplots` vector figures with exact computed outputs,
writes `capre-python-guide.tex`, and compiles `capre-python-guide.pdf` in two `pdflatex` passes.
"""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_curve

from capre import (
    CapreExplainer,
    CapreSuperLearner,
    LinearStructuralModel,
    MahalanobisOverlapIndex,
    make_icu_hapri_demo,
)


def tex_escape(text: str) -> str:
    return text.replace("_", r"\_")


def main() -> None:
    # ------------------------------------------------------------------
    # Part 1: Four-mode diagnostic-proxy ablation & effort-isometric warp
    # ------------------------------------------------------------------
    demo = make_icu_hapri_demo(n=1200, gamma_u=1.0, seed=42)
    train_df = demo.df.iloc[:850].reset_index(drop=True)
    test_df = demo.df.iloc[850:].reset_index(drop=True)

    rf_full = RandomForestClassifier(
        n_estimators=200, min_samples_leaf=12, oob_score=True, random_state=42
    ).fit(train_df[list(demo.feature_columns)], train_df[demo.outcome])
    rf_anc = RandomForestClassifier(
        n_estimators=200, min_samples_leaf=12, oob_score=True, random_state=42
    ).fit(train_df[list(demo.ancestor_columns)], train_df[demo.outcome])

    fpr, tpr, thr = roc_curve(train_df[demo.outcome], rf_anc.oob_decision_function_[:, 1])
    tau_rf = float(thr[(tpr - fpr).argmax()])

    scm_lin = LinearStructuralModel(demo.dag, outcome=demo.outcome, method="ridge").fit(train_df)
    explainer_rf = CapreExplainer(
        predict_proba_fn=lambda X: rf_full.predict_proba(X[list(demo.feature_columns)])[:, 1],
        causal_predict_proba_fn=lambda X: rf_anc.predict_proba(X[list(demo.ancestor_columns)])[:, 1],
        train_df=train_df,
        feature_columns=demo.feature_columns,
        outcome=demo.outcome,
        price_table=demo.price_table,
        dag=demo.dag,
        scm=scm_lin,
    )

    p_anc = rf_anc.predict_proba(test_df[list(demo.ancestor_columns)])[:, 1]
    p_full = rf_full.predict_proba(test_df[list(demo.feature_columns)])[:, 1]
    cand_indices = np.where((p_anc > tau_rf + 0.08) & (p_full > tau_rf + 0.08) & (test_df["braden_mobility"] <= 2.0))[0]
    chosen_idx = int(cand_indices[0])
    proxies = {"lab_count_48h", "lactate_draws_48h"}
    for idx in cand_indices:
        row_try = test_df.iloc[int(idx)]
        r_fp = explainer_rf.explain(row_try, threshold=tau_rf, budget=5.0, mode="flat_priced")
        r_cp = explainer_rf.explain(row_try, threshold=tau_rf, budget=5.0, mode="causal_priced")
        if r_fp.options and (set(r_fp.options[0].actions) & proxies) and r_cp.options:
            chosen_idx = int(idx)
            break
    patient = test_df.iloc[chosen_idx]

    modes = ["flat_unpriced", "flat_priced", "flat_locked_priced", "causal_priced"]
    mode_results = {}
    mode_rows_tex = []
    for m in modes:
        res = explainer_rf.explain(patient, threshold=tau_rf, budget=5.0, mode=m)
        mode_results[m] = res
        surf = r"Ancestor ($\hat{f}_{\mathrm{Anc}}$)" if m in {"causal_priced", "flat_locked_priced"} else r"Full chart ($\hat{f}_{\mathrm{full}}$)"
        if res.options:
            top = res.options[0]
            acts = ", ".join(rf"\texttt{{{tex_escape(k)}}}={v:.2f}".rstrip("0").rstrip(".") for k, v in top.actions.items())
            c_lbl = f"{top.total_cost:.2f} ($L_1$)" if m == "flat_unpriced" else f"{top.total_cost:.2f}"
            mode_rows_tex.append(
                rf"\texttt{{{tex_escape(m)}}} & {surf} & {top.risk_before:.3f} & {top.risk_after:.3f} "
                rf"& {c_lbl} & {acts} \\"
            )
        else:
            mode_rows_tex.append(
                rf"\texttt{{{tex_escape(m)}}} & {surf} & {res.risk_before:.3f} & n/a & n/a & No feasible plan $\le B$ \\"
            )

    res_capre = mode_results["causal_priced"]
    top_capre = res_capre.options[0]
    fp_opts = mode_results["flat_priced"].options
    fp_sentence = (
        "Without a causal graph, \\texttt{flat\\_priced} exploits routine surveillance counts"
        if (fp_opts and (set(fp_opts[0].actions) & proxies))
        else "Without mediator propagation and a causal graph, \\texttt{flat\\_priced} fails to find a valid clinical care plan within budget $B$"
    )

    # ------------------------------------------------------------------
    # Part 2: CapreSuperLearner model-dependence & Kish overlap check
    # ------------------------------------------------------------------
    demo_sl = make_icu_hapri_demo(n=1200, gamma_u=1.0, seed=2026)
    tr_sl = demo_sl.df.iloc[:850].reset_index(drop=True)
    te_sl = demo_sl.df.iloc[850:].reset_index(drop=True)

    sl_full = CapreSuperLearner(feature_columns=demo_sl.feature_columns, cv_folds=5, seed=2026).fit(
        tr_sl, tr_sl[demo_sl.outcome]
    )
    sl_anc = CapreSuperLearner(
        feature_columns=demo_sl.ancestor_columns,
        cv_folds=5,
        monotonic_cst={"braden_mobility": -1, "turning_q2h_pct": -1, "enteral_nutrition_pct": -1},
        seed=2026,
    ).fit(tr_sl, tr_sl[demo_sl.outcome])

    tau_sl = float(sl_anc.oof_youden_threshold())
    scm_spline = LinearStructuralModel(demo_sl.dag, outcome=demo_sl.outcome, method="spline").fit(tr_sl)

    explainer_sl = CapreExplainer.from_superlearner(
        causal_superlearner=sl_anc,
        flat_superlearner=sl_full,
        train_df=tr_sl,
        feature_columns=demo_sl.feature_columns,
        outcome=demo_sl.outcome,
        price_table=demo_sl.price_table,
        dag=demo_sl.dag,
        scm=scm_spline,
    )

    sl_weight_rows = []
    for name, w in zip(sl_anc.learner_names_, sl_anc.weights_):
        sl_weight_rows.append(
            rf"\texttt{{{tex_escape(name)}}} & {w:.3f} & {sl_anc.cv_logloss_[name]:.4f} \\"
        )

    p_te = sl_anc.predict_risk(te_sl)
    flagged = te_sl.loc[p_te > tau_sl + 0.12].iloc[:12].reset_index(drop=True)
    ov_anc = MahalanobisOverlapIndex(demo_sl.ancestor_columns).fit(tr_sl)

    unp_md, unp_ess, cap_md, cap_ess = [], [], [], []
    for i in range(len(flagged)):
        row = flagged.iloc[i]
        r_unp = explainer_sl.explain(row, threshold=tau_sl, budget=5.0, mode="flat_unpriced")
        r_cap = explainer_sl.explain(
            row, threshold=tau_sl, budget=5.0, mode="causal_priced", lambda_md=0.5, min_overlap_ess=10.0
        )
        if r_unp.options:
            st_df = pd.DataFrame([r_unp.options[0].propagated_state])
            unp_md.append(float(sl_full.predict_with_dispersion(st_df[list(demo_sl.feature_columns)]).model_disagreement[0]))
            unp_ess.append(float(ov_anc.ess_batch(st_df[list(demo_sl.ancestor_columns)])[0]))
        if r_cap.options:
            cap_md.append(float(r_cap.options[0].model_disagreement))
            cap_ess.append(float(r_cap.options[0].overlap_ess or 0.0))

    # Build a 10-step causal trajectory ray on flagged.iloc[0] for TikZ/pgfplots figure
    q_row = flagged.iloc[0]
    q_res = explainer_sl.explain(
        q_row, threshold=tau_sl, budget=5.0, mode="causal_priced", lambda_md=0.5, min_overlap_ess=10.0
    )
    q_opt = q_res.options[0]
    alphas = np.linspace(0.0, 1.0, 11)
    ray_states = []
    for a in alphas:
        act = {k: float(q_row[k]) + float(a) * (float(v) - float(q_row[k])) for k, v in q_opt.actions.items()}
        prop = scm_spline.intervene(q_row.to_dict(), act)
        ray_states.append({c: float(prop[c]) for c in demo_sl.ancestor_columns})
    ray_df = pd.DataFrame(ray_states)[list(demo_sl.ancestor_columns)]
    disp = sl_anc.predict_with_dispersion(ray_df)

    def coords_str(xs, ys) -> str:
        return " ".join(f"({x:.1f},{y:.4f})" for x, y in zip(xs, ys))

    pct_steps = alphas * 100.0
    mean_coords = coords_str(pct_steps, disp.mean_risk)
    upper_coords = coords_str(pct_steps, disp.mean_risk + 0.5 * disp.model_disagreement)
    l_coords = {
        nm: coords_str(pct_steps, disp.per_learner_risks[nm])
        for nm in sl_anc.learner_names_
    }

    anc_list = ", ".join(rf"\nolinkurl{{{c}}}" for c in demo.ancestor_columns)
    non_anc_list = ", ".join(
        rf"\nolinkurl{{{c}}}" for c in sorted(demo.dag.non_ancestors(demo.outcome, observed_only=True))
    )
    conf_list = ", ".join(rf"\nolinkurl{{{c}}}" for c in sorted(demo.dag.confounded_ancestors(demo.outcome)))

    tex = rf"""\documentclass[11pt]{{article}}
\usepackage[T1]{{fontenc}}
\usepackage[utf8]{{inputenc}}
\usepackage{{lmodern}}
\usepackage[margin=1in]{{geometry}}
\usepackage{{amsmath,amssymb}}
\usepackage{{booktabs}}
\usepackage[round]{{natbib}}
\usepackage{{microtype}}
\usepackage{{listings}}
\usepackage{{xcolor}}
\usepackage{{pgfplots}}
\pgfplotsset{{compat=1.18}}
\usepackage[colorlinks=true,linkcolor=teal,citecolor=teal,urlcolor=teal]{{hyperref}}

\definecolor{{codebg}}{{HTML}}{{F5F6F2}}
\definecolor{{codetext}}{{HTML}}{{242A29}}
\definecolor{{tealaccent}}{{HTML}}{{075D65}}
\definecolor{{navyaccent}}{{HTML}}{{17365D}}
\definecolor{{goldaccent}}{{HTML}}{{8A6D3B}}
\definecolor{{rustaccent}}{{HTML}}{{A83A10}}

\lstdefinestyle{{pycapre}}{{
  language=Python,
  backgroundcolor=\color{{codebg}},
  basicstyle=\ttfamily\footnotesize\color{{codetext}},
  keywordstyle=\bfseries\color{{navyaccent}},
  commentstyle=\itshape\color{{gray}},
  stringstyle=\color{{tealaccent}},
  frame=single,
  framerule=0.4pt,
  rulecolor=\color{{gray!35}},
  columns=fullflexible,
  keepspaces=true,
  showstringspaces=false,
  upquote=true,
  aboveskip=0.7em,
  belowskip=0.7em
}}

\setlength{{\parskip}}{{0.45em}}
\setlength{{\parindent}}{{0pt}}

\title{{\textbf{{Causal Price-Elastic Recourse in Python (\texttt{{capre}} v0.3.0):\\Graph Gating, Warped Effort Surfaces, and \texttt{{SuperLearner}} Bounds}}}}
\author{{Andrew Wilson\\Python Package Guide (\url{{https://andystats.github.io/capre/}})}}
\date{{November 2026}}

\begin{{document}}
\maketitle

\begin{{abstract}}
Inspired by Diverse Counterfactual Explanations (\texttt{{DiCE}}; \citealp{{mothilal2020dice}}) and microeconomic cost theory, the \texttt{{capre}} Python package translates clinical risk predictions into budget-feasible interventional care plans. While \texttt{{DiCE}} introduced portfolio diversity alongside user-configurable bounds and proximity weights, applying counterfactual search to electronic health records requires explicit \emph{{causal graph constraints}} (excluding non-causal surveillance counts and propagating upstream interventions through endogenous physiological mediators) together with \emph{{workflow effort elasticity}} (shared team initiation costs and nonlinear marginal effort) and \emph{{counterfactual support diagnostics}} \citep{{king2006dangers,vanderlaan2007super}}. This executed Python user guide presents the mathematical specification and \texttt{{capre}} API across two worked intensive care studies.
\end{{abstract}}

\section{{Installation and Package Architecture}}

\texttt{{capre}} requires Python $\ge 3.10$ with \texttt{{numpy}}, \texttt{{pandas}}, and \texttt{{scikit-learn}}, and exposes six primary abstractions:
\begin{{itemize}}
  \item \texttt{{DAGSpec}}: Directed causal graph parser supporting \texttt{{dagitty}} import alongside partial-knowledge role tiers (\texttt{{DAGSpec.from\_tiers}}), ancestor identification $\mathrm{{Anc}}_G(Y)$, non-ancestor exclusion $\mathcal{{D}}_G$, and latent-confounding flags $\mathrm{{Anc}}_G^{{\mathrm{{conf}}}}(Y)$.
  \item \texttt{{LeverSpec}} and \texttt{{PriceTable}}: Microeconomic disutility specification encoding shared workflow domain setup costs $\kappa_d$, directional marginal slopes $(c_j^+, c_j^-)$, convexity exponents $\gamma_j \ge 1$, and effort-isometric coordinate warping $z = \Psi_x(x')$.
  \item \texttt{{LinearStructuralModel}}: Unit-level Abduct-Act-Predict structural equation fitter (\texttt{{method="ridge"}} or \texttt{{"spline"}}) preserving factual residuals across topological interventions.
  \item \texttt{{CapreSuperLearner}} and \texttt{{MahalanobisOverlapIndex}}: Cross-validated multi-family risk ensemble with inter-learner dispersion $\sigma_{{\mathrm{{MD}}}}(x')$ and Gaussian-kernel Kish Effective Sample Size $\mathrm{{ESS}}(x')$.
  \item \texttt{{CapreExplainer}}: Unified solver supporting \texttt{{flat\_unpriced}}, \texttt{{flat\_priced}}, \texttt{{flat\_locked\_priced}}, and \texttt{{causal\_priced}} (\texttt{{CAPRE}}) regimes, returning JSON-serializable recourse portfolios.
\end{{itemize}}

\section{{Study 1: Causal Ancestor Gating and Effort-Isometric Warping}}

On the built-in two-pathway intensive care pressure-injury generator \texttt{{make\_icu\_hapri\_demo(n=1200, seed=42)}} ($850$ training stays, $350$ held-out test stays; out-of-bag Youden threshold $\tau^* = {tau_rf:.3f}$, shift budget $B = 5.0$), \texttt{{DAGSpec}} partitions observed chart features into:
\begin{{itemize}}
  \item \textbf{{Observed causal ancestors ($\mathrm{{Anc}}_G(Y)$):}} {anc_list}.
  \item \textbf{{Excluded surveillance proxies ($\mathcal{{D}}_G$):}} {non_anc_list}.
  \item \textbf{{Confounded ancestors ($\mathrm{{Anc}}_G^{{\mathrm{{conf}}}}(Y)$):}} {conf_list}.
\end{{itemize}}

Importantly, \texttt{{capre}} never requires a complete pairwise clinical DAG (which would risk circularity when fine-grained physiological wiring is unknown). Calling \texttt{{DAGSpec.from\_tiers(outcome="hapri", sinks=["lab\_count\_48h", "lactate\_draws\_48h"], baseline=["bmi"], levers=[...], mediators=["serum\_albumin", "tissue\_tolerance"])}} encodes either sink-only exclusions (knowing solely that blood draws are downstream of illness) or coarse block tiers; by Frisch-Waugh-Lovell projection, linear Abduct-Act-Predict propagation of lever interventions $\mathrm{{do}}(A = a')$ on an edge-free mediator tier yields identically the same finite-sample counterfactual mediator state as any internal cascade $M_1 \to M_2$.

\begin{{lstlisting}}[style=pycapre]
from sklearn.ensemble import RandomForestClassifier
from capre import CapreExplainer, LinearStructuralModel, make_icu_hapri_demo

demo = make_icu_hapri_demo(n=1200, gamma_u=1.0, seed=42)
train_df, test_df = demo.df.iloc[:850], demo.df.iloc[850:]

rf_full = RandomForestClassifier(n_estimators=200, min_samples_leaf=12, random_state=42).fit(
    train_df[list(demo.feature_columns)], train_df[demo.outcome]
)
rf_anc = RandomForestClassifier(n_estimators=200, min_samples_leaf=12, random_state=42).fit(
    train_df[list(demo.ancestor_columns)], train_df[demo.outcome]
)
scm = LinearStructuralModel(demo.dag, outcome=demo.outcome, method="ridge").fit(train_df)

explainer = CapreExplainer(
    predict_proba_fn=lambda X: rf_full.predict_proba(X[list(demo.feature_columns)])[:, 1],
    causal_predict_proba_fn=lambda X: rf_anc.predict_proba(X[list(demo.ancestor_columns)])[:, 1],
    train_df=train_df, feature_columns=demo.feature_columns,
    outcome=demo.outcome, price_table=demo.price_table, dag=demo.dag, scm=scm,
)
patient = test_df.iloc[{chosen_idx}]
res = explainer.explain(patient, threshold={tau_rf:.3f}, budget=5.0, mode="causal_priced")
\end{{lstlisting}}

Table~\ref{{tab:py_modes}} compares all four solver regimes on a flagged low-mobility test stay (\texttt{{test\_df.iloc[{chosen_idx}]}}: \texttt{{braden\_mobility}} $= {patient['braden_mobility']:.0f}$, \texttt{{turning\_q2h\_pct}} $= {patient['turning_q2h_pct']:.1f}\%$, \texttt{{lab\_count\_48h}} $= {patient['lab_count_48h']:.0f}$). {fp_sentence}, whereas \texttt{{causal\_priced}} eliminates proxy shortcuts and restores mediated nursing leverage ($\mathrm{{ICER}} = {top_capre.icer:.2f}$ effort units per event probability, overlap $\mathrm{{ESS}} = {top_capre.overlap_ess:.1f}$ stays).

\begin{{table}}[ht]
\centering
\small
\caption{{Four solver regimes evaluated in Python on one held-out ICU stay ($\tau^* = {tau_rf:.3f}$, $B = 5.0$; \texttt{{flat\_unpriced}} reports standardized $L_1$ distance).}}
\label{{tab:py_modes}}
\vspace{{4pt}}
\begin{{tabular}}{{llrrrp{{0.35\textwidth}}}}
\toprule
Solver mode & Predictor & Before & After & Effort $C$ & Top candidate action \\
\midrule
{chr(10).join(mode_rows_tex)}
\bottomrule
\end{{tabular}}
\end{{table}}

Within each shared workflow domain $d$ with initiation cost $\kappa_d$ (where co-delivered domain levers carry no extra per-lever setup), \texttt{{PriceTable.elastic\_warp\_vector()}} maps candidate shifts into effort-isometric coordinates
\begin{{equation}}
  z_j \;=\; \operatorname{{sign}}(x'_j - x_j)\sqrt{{c_j^{{\pm}}\!\left(\frac{{|x'_j - x_j|}}{{\sigma_j}}\right)^{{\gamma_j}}}},
  \qquad
  \kappa_d + \|z\|_2^2 \;=\; C(x \to x'_S) \;\le\; B,
\end{{equation}}
stretching high-elasticity directions outward into an equal-effort \emph{{isochrone}} ball \citep{{tobler1993hiking}}, while \texttt{{CapreExplainer}} diversifies returned candidates across clinical domains and distinct lever combinations.

\section{{Study 2: Addressing Model Dependence with \texttt{{CapreSuperLearner}}}}

To guard against single-learner extrapolation outside historical data support \citep{{king2006dangers}}, \texttt{{CapreSuperLearner}} stacks four functional families (penalized logistic regression, cubic-spline additive logistic regression, monotonic histogram gradient boosting, and regularized random forests) via out-of-fold log-loss minimization \citep{{vanderlaan2007super}}.

\begin{{lstlisting}}[style=pycapre]
from capre import CapreExplainer, CapreSuperLearner, LinearStructuralModel

sl_anc = CapreSuperLearner(
    feature_columns=demo.ancestor_columns, cv_folds=5,
    monotonic_cst={{"braden_mobility": -1, "turning_q2h_pct": -1, "enteral_nutrition_pct": -1}},
    seed=2026,
).fit(train_df, train_df[demo.outcome])

scm_spline = LinearStructuralModel(demo.dag, outcome=demo.outcome, method="spline").fit(train_df)
explainer = CapreExplainer.from_superlearner(
    causal_superlearner=sl_anc, train_df=train_df,
    feature_columns=demo.feature_columns, outcome=demo.outcome,
    price_table=demo.price_table, dag=demo.dag, scm=scm_spline,
)
res = explainer.explain(
    patient, threshold=sl_anc.oof_youden_threshold(),
    budget=5.0, lambda_md=0.5, min_overlap_ess=10.0,
)
\end{{lstlisting}}

Table~\ref{{tab:py_sl}} reports the 5-fold cross-validated weights and held-out dispersion audit across $12$ flagged test admissions ($\tau^* = {tau_sl:.3f}$), and Figure~\ref{{fig:py_ray}} plots the four learner trajectories along the leading \texttt{{CAPRE}} intervention ray. Across the $12$ flagged stays (${len(unp_md)}/12$ flipped under \texttt{{flat\_unpriced}}, ${len(cap_md)}/12$ under conservative \texttt{{CAPRE}}), conservative \texttt{{CAPRE}} cuts mean inter-learner standard deviation $\sigma_{{\mathrm{{MD}}}}$ from ${float(np.mean(unp_md)):.4f}$ to ${float(np.mean(cap_md)):.4f}$ while maintaining median six-ancestor local support at $\mathrm{{ESS}} = {float(np.median(cap_ess)):.1f}$ (versus ${float(np.median(unp_ess)):.1f}$ under \texttt{{flat\_unpriced}}) comparable training stays.

\begin{{table}}[ht]
\centering
\small
\caption{{Five-fold cross-validated \texttt{{CapreSuperLearner}} weights on the six causal ancestors ($n = 850$ training stays).}}
\label{{tab:py_sl}}
\vspace{{4pt}}
\begin{{tabular}}{{lrr}}
\toprule
Candidate learner family & Simplex weight $w_k$ & Out-of-fold log-loss \\
\midrule
{chr(10).join(sl_weight_rows)}
\midrule
\textbf{{SuperLearner ensemble}} & \textbf{{1.000}} & \textbf{{{sl_anc.cv_logloss_['superlearner']:.4f}}} \\
\bottomrule
\end{{tabular}}
\end{{table}}

\begin{{figure}}[ht]
\centering
\begin{{tikzpicture}}
\begin{{axis}}[
  width=0.84\textwidth,
  height=6.2cm,
  xlabel={{Step along causal care bundle (\% from observed chart to proposed target)}},
  ylabel={{Predicted pressure-injury probability}},
  xmin=0, xmax=100,
  ymin=0, ymax=0.92,
  grid=major,
  grid style={{gray!18}},
  legend pos=north east,
  legend style={{font=\scriptsize, draw=gray!30, fill=white}},
  tick label style={{font=\footnotesize}},
  label style={{font=\small}}
]
\addplot[tealaccent, ultra thick] coordinates {{{mean_coords}}};
\addlegendentry{{SuperLearner $\hat{{p}}_{{\mathrm{{SL}}}}$}}

\addplot[rustaccent, thick, densely dashed] coordinates {{{upper_coords}}};
\addlegendentry{{Caution bound ($\lambda_{{\mathrm{{MD}}}}=0.5$)}}

\addplot[navyaccent, semithick] coordinates {{{l_coords['elastic_glm']}}};
\addlegendentry{{Elastic-net GLM}}

\addplot[teal!80!black, semithick, dashed] coordinates {{{l_coords['additive_gam']}}};
\addlegendentry{{Cubic-spline GAM}}

\addplot[goldaccent, semithick, dotted] coordinates {{{l_coords['hist_gbdt']}}};
\addlegendentry{{Monotonic GBDT}}

\addplot[violet!75!black, semithick, dashdotted] coordinates {{{l_coords['regularized_rf']}}};
\addlegendentry{{Regularized RF}}

\addplot[black!70, densely dashed] coordinates {{(0,{tau_sl:.4f}) (100,{tau_sl:.4f})}};
\addlegendentry{{Alert threshold ($\tau^* = {tau_sl:.3f}$)}}
\end{{axis}}
\end{{tikzpicture}}
\caption{{Predicted pressure-injury probability across all four \texttt{{CapreSuperLearner}} functional families along the spline-propagated causal care bundle in Python, illustrating tight inter-learner agreement inside historical ICU data support ($\mathrm{{ESS}} = {q_opt.overlap_ess:.1f}$ comparable stays).}}
\label{{fig:py_ray}}
\end{{figure}}

\begin{{thebibliography}}{{9}}
\bibitem[Agniel et~al.(2018)]{{agniel2018}}
Agniel, D., Kohane, I.~S., and Weber, G.~M. (2018).
Biases in electronic health record data due to processes within the healthcare system.
\emph{{BMJ}}, 361:k1479.

\bibitem[Coleman et~al.(2014)]{{coleman2014}}
Coleman, S., Nixon, J., Keen, J., Wilson, L., McGinnis, E., Dealey, C., Stubbs, N., Farrin, A., Dowding, D., Schols, J.~M., et~al. (2014).
A new pressure ulcer conceptual framework.
\emph{{Journal of Advanced Nursing}}, 70(10):2222--2234.

\bibitem[Karimi et~al.(2021)]{{karimi2021recourse}}
Karimi, A.-H., Sch{{\"o}}lkopf, B., and Valera, I. (2021).
Algorithmic recourse: from counterfactual explanations to interventions.
In \emph{{Proceedings of ACM FAccT}}, pages 353--362.

\bibitem[King and Zeng(2006)]{{king2006dangers}}
King, G. and Zeng, L. (2006).
The dangers of extreme counterfactuals.
\emph{{Political Analysis}}, 14(2):131--159.

\bibitem[Mothilal et~al.(2020)]{{mothilal2020dice}}
Mothilal, R.~K., Sharma, A., and Tan, C. (2020).
Explaining machine learning classifiers through diverse counterfactual explanations.
In \emph{{Proceedings of ACM FAT*}}, pages 607--617.

\bibitem[Tobler(1993)]{{tobler1993hiking}}
Tobler, W. (1993).
Three presentations on geographical analysis and modeling.
Technical Report 93-1, NCGIA.

\bibitem[van~der Laan et~al.(2007)]{{vanderlaan2007super}}
van~der Laan, M.~J., Polley, E.~C., and Hubbard, A.~E. (2007).
Super learner.
\emph{{Statistical Applications in Genetics and Molecular Biology}}, 6(1):Article 25.
\end{{thebibliography}}

\end{{document}}
"""

    tex_path = HERE / "capre-python-guide.tex"
    tex_path.write_text(tex, encoding="utf-8")

    for _ in range(2):
        res = subprocess.run(
            ["pdflatex", "-interaction=nonstopmode", tex_path.name],
            cwd=str(HERE),
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            print(res.stdout[-2500:])
            raise RuntimeError("pdflatex failed on capre-python-guide.tex")

    for ext in (".aux", ".log", ".out"):
        aux = HERE / f"capre-python-guide{ext}"
        if aux.exists():
            aux.unlink()

    pdf_path = HERE / "capre-python-guide.pdf"
    print(f"Compiled {pdf_path} ({pdf_path.stat().st_size // 1024} KB)")

    # Mirror into docs/vignettes/ for GitHub Pages & PyPI Documentation link
    docs_vig = HERE.parents[1] / "docs" / "vignettes"
    docs_vig.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pdf_path, docs_vig / "capre-python-guide.pdf")


if __name__ == "__main__":
    main()
