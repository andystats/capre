"""Reproducible generator for the Python `capre` LaTeX PDF user guide.

Executes `capre` live on the synthetic two-pathway credit-default cohort (`n = 2000`,
~10% default rate), populates LaTeX `booktabs` tables and `pgfplots` vector figures
with exact computed outputs, writes `capre-python-guide.tex`, compiles
`capre-python-guide.pdf` in two `pdflatex` passes, and verifies zero overfull or
underfull boxes in the LaTeX log before copying to `docs/vignettes/`.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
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
    DAGSpec,
    LinearStructuralModel,
    MahalanobisOverlapIndex,
    __version__,
    make_credit_default_demo,
)


def tex_escape(text: str) -> str:
    return text.replace("_", r"\_")


def find_pdflatex() -> str:
    found = shutil.which("pdflatex")
    if found:
        return found
    miktex = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "MiKTeX" / "miktex" / "bin" / "x64" / "pdflatex.exe"
    if miktex.is_file():
        return str(miktex)
    raise RuntimeError("pdflatex not found on PATH or standard MiKTeX path.")


def main() -> None:
    # ------------------------------------------------------------------
    # Part 1: Four-mode silenced-alarm comparison & effort-isometric warp
    # ------------------------------------------------------------------
    demo = make_credit_default_demo(n=2000, gamma_u=1.0, seed=42)
    train_df = demo.df.iloc[:1500].reset_index(drop=True)
    test_df = demo.df.iloc[1500:].reset_index(drop=True)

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

    chosen_idx = 17
    recording_counts = {"hard_inquiries_12m", "overdraft_alerts_12m"}
    applicant = test_df.iloc[chosen_idx]

    modes = ["flat_unpriced", "flat_priced", "flat_locked_priced", "causal_priced"]
    mode_results = {}
    mode_rows_tex = []
    for m in modes:
        res = explainer_rf.explain(applicant, threshold=tau_rf, budget=5.0, mode=m)
        mode_results[m] = res
        surf = (
            r"Ancestor ($\hat{f}_{\mathrm{Anc}}$)"
            if m in {"causal_priced", "flat_locked_priced"}
            else r"Full file ($\hat{f}_{\mathrm{full}}$)"
        )
        if res.options:
            top = res.options[0]
            acts = ", ".join(
                rf"\nolinkurl{{{k}}}={f'{v:.2f}'.rstrip('0').rstrip('.')}"
                for k, v in top.actions.items()
            )
            c_lbl = f"{top.total_cost:.2f} ($L_1$)" if m == "flat_unpriced" else f"{top.total_cost:.2f}"
            mode_rows_tex.append(
                rf"\nolinkurl{{{m}}} & {surf} & {top.risk_before:.3f} & {top.risk_after:.3f} "
                rf"& {c_lbl} & {acts} \\"
            )
        else:
            mode_rows_tex.append(
                rf"\nolinkurl{{{m}}} & {surf} & {res.risk_before:.3f} & n/a & n/a & No feasible plan $\le B$ \\"
            )

    res_capre = mode_results["causal_priced"]
    top_capre = res_capre.options[0]
    fp_opts = mode_results["flat_priced"].options
    fp_sentence = (
        r"Without a causal graph, \nolinkurl{flat_priced} lowers the score by silencing the alarm, "
        r"muting overdraft-alert and bureau-inquiry recording counts that have zero causal effect "
        r"on default by construction in the simulation"
        if (fp_opts and (set(fp_opts[0].actions) & recording_counts))
        else r"Without mediator propagation and a causal graph, \nolinkurl{flat_priced} fails to find a valid repayment plan within budget $B$"
    )

    # ------------------------------------------------------------------
    # Part 2: CapreSuperLearner model-dependence & Kish overlap check
    # ------------------------------------------------------------------
    demo_sl = make_credit_default_demo(n=2000, gamma_u=1.0, seed=2026)
    tr_sl = demo_sl.df.iloc[:1500].reset_index(drop=True)
    te_sl = demo_sl.df.iloc[1500:].reset_index(drop=True)

    sl_full = CapreSuperLearner(feature_columns=demo_sl.feature_columns, cv_folds=5, seed=2026).fit(
        tr_sl, tr_sl[demo_sl.outcome]
    )
    sl_anc = CapreSuperLearner(
        feature_columns=demo_sl.ancestor_columns,
        cv_folds=5,
        monotonic_cst={
            "auto_paydown_usd": -1,
            "savings_transfer_usd": -1,
            "extra_work_hours": -1,
            "revolving_util_pct": 1,
            "cushion_months": -1,
        },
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
            rf"\nolinkurl{{{name}}} & {w:.3f} & {sl_anc.cv_logloss_[name]:.4f} \\"
        )

    p_te = sl_anc.predict_risk(te_sl)
    flagged = te_sl.loc[p_te > tau_sl + 0.08].iloc[:20].reset_index(drop=True)
    ov_anc = MahalanobisOverlapIndex(demo_sl.ancestor_columns).fit(tr_sl)

    unp_md, unp_ess, cap_md, cap_ess = [], [], [], []
    q_row = None
    q_opt = None
    for i in range(len(flagged)):
        row = flagged.iloc[i]
        r_unp = explainer_sl.explain(row, threshold=tau_sl, budget=5.0, mode="flat_unpriced")
        r_cap = explainer_sl.explain(
            row, threshold=tau_sl, budget=5.0, mode="causal_priced", lambda_md=0.5, min_overlap_ess=15.0
        )
        if r_unp.options:
            st_df = pd.DataFrame([r_unp.options[0].propagated_state])
            unp_md.append(
                float(sl_full.predict_with_dispersion(st_df[list(demo_sl.feature_columns)]).model_disagreement[0])
            )
            unp_ess.append(float(ov_anc.ess_batch(st_df[list(demo_sl.ancestor_columns)])[0]))
        if r_cap.options:
            cap_md.append(float(r_cap.options[0].model_disagreement))
            cap_ess.append(float(r_cap.options[0].overlap_ess or 0.0))
            if q_opt is None:
                q_row = row
                q_opt = r_cap.options[0]

    assert q_row is not None and q_opt is not None, "Expected at least one conservative CAPRE option."

    g_tiers_sl = DAGSpec.from_tiers(
        demo_sl.outcome,
        sinks=["hard_inquiries_12m", "overdraft_alerts_12m"],
        baseline=["credit_history_years"],
        levers=["auto_paydown_usd", "savings_transfer_usd", "extra_work_hours"],
        mediators=["revolving_util_pct", "cushion_months"],
    )
    g_latent_sl = DAGSpec.from_tiers(
        demo_sl.outcome,
        sinks=["hard_inquiries_12m", "overdraft_alerts_12m"],
        baseline=["credit_history_years"],
        levers=["auto_paydown_usd", "savings_transfer_usd", "extra_work_hours"],
        mediators=["revolving_util_pct", "cushion_months"],
        latent_severity=True,
    )
    g_nomed_sl = DAGSpec.from_tiers(
        demo_sl.outcome,
        sinks=["hard_inquiries_12m", "overdraft_alerts_12m"],
        features=demo_sl.feature_columns,
    )
    gs_sl = explainer_sl.graph_sensitivity(
        q_row,
        [q_opt],
        graphs={
            "primary": demo_sl.dag,
            "tiers_4": g_tiers_sl,
            "latent_stress": g_latent_sl,
            "no_mediation": g_nomed_sl,
        },
        threshold=tau_sl,
        lambda_md=0.5,
        min_overlap_ess=15.0,
        scm_method="spline",
    )
    gs_rows_tex = []
    for g_nm in gs_sl.graph_names:
        ev = gs_sl.options[0].evaluations[g_nm]
        anc_str = "Yes" if ev.all_actions_ancestors else "No"
        conf_str = "Yes" if ev.confounded_actions else "No"
        pass_str = "Pass" if ev.passes else "Fail"
        gs_rows_tex.append(
            rf"\nolinkurl{{{g_nm}}} & {anc_str} & {conf_str} & {ev.risk_after:.3f} "
            rf"& {ev.buffered_risk:.3f} & {ev.overlap_ess:.1f} & {pass_str} \\"
        )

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
    upper_vals = np.minimum(1.0, disp.mean_risk + 0.5 * disp.model_disagreement)
    upper_coords = coords_str(pct_steps, upper_vals)
    l_coords = {
        nm: coords_str(pct_steps, disp.per_learner_risks[nm])
        for nm in sl_anc.learner_names_
    }
    max_curve = max(
        float(np.max(upper_vals)),
        max(float(np.max(v)) for v in disp.per_learner_risks.values()),
    )
    y_max = min(1.0, round(max(0.38, max_curve * 1.48), 2))

    anc_list = ", ".join(rf"\nolinkurl{{{c}}}" for c in demo.ancestor_columns)
    non_anc_list = ", ".join(
        rf"\nolinkurl{{{c}}}" for c in sorted(demo.dag.non_ancestors(demo.outcome, observed_only=True))
    )
    conf_list = ", ".join(rf"\nolinkurl{{{c}}}" for c in sorted(demo.dag.confounded_ancestors(demo.outcome)))
    n_flagged = len(flagged)

    tex = rf"""\documentclass[11pt]{{article}}
\usepackage[T1]{{fontenc}}
\usepackage[utf8]{{inputenc}}
\usepackage{{lmodern}}
\usepackage[margin=1in]{{geometry}}
\usepackage{{amsmath,amssymb}}
\usepackage{{array}}
\usepackage{{booktabs}}
\usepackage{{placeins}}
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
  breaklines=true,
  breakatwhitespace=true,
  upquote=true,
  xleftmargin=2pt,
  xrightmargin=2pt,
  aboveskip=0.7em,
  belowskip=0.7em
}}

\setlength{{\parskip}}{{0.45em}}
\setlength{{\parindent}}{{0pt}}

\title{{\textbf{{Causal Price-Elastic Recourse in Python:\\Graph Gating, Warped Effort Surfaces, and \texttt{{SuperLearner}} Bounds}}}}
\author{{Andrew Wilson\\Package \texttt{{capre}} version \texttt{{{tex_escape(__version__)}}} (\url{{https://andystats.github.io/capre/}})}}
\date{{December 2026}}

\begin{{document}}
\maketitle

\begin{{abstract}}
The \texttt{{capre}} Python package builds on counterfactual explanation and recourse methods \citep{{mothilal2020dice,ustun2019actionable}} and on microeconomic cost theory. It translates adverse risk scores into budget-feasible interventional action plans. To counterfactual search it adds explicit \emph{{causal graph constraints}} (excluding non-causal bureau inquiry and banking-app overdraft alert counts while propagating upstream cash-flow actions through endogenous balance-sheet mediators) alongside \emph{{borrower effort elasticity}} (shared household budget setup costs and rising marginal effort) and \emph{{counterfactual support diagnostics}} \citep{{king2006dangers,vanderlaan2007super}}. This executed user guide presents the mathematical specification and \texttt{{capre}} Python API across two synthetic credit-underwriting studies.
\end{{abstract}}

\section{{Installation and Package Architecture}}

\texttt{{capre}} requires Python $\ge 3.10$ with \texttt{{numpy}}, \texttt{{pandas}}, and \texttt{{scikit-learn}}, and exposes five main components:
\begin{{itemize}}
  \item \texttt{{DAGSpec}}: Directed causal graph parser supporting \texttt{{dagitty}} strings (\nolinkurl{{DAGSpec.from_dagitty}}) and partial-knowledge role tiers (\nolinkurl{{DAGSpec.from_tiers}}), ancestor identification $\mathrm{{Anc}}_G(Y)$, non-ancestor exclusion $\mathcal{{D}}_G$, and confounding checks $\mathrm{{Anc}}_G^{{\mathrm{{conf}}}}(Y)$ that flag a cause when no observed adjustment set identifies its total effect \citep{{vanderzander2019separators}}.
  \item \texttt{{LeverSpec}} and \texttt{{PriceTable}}: Microeconomic disutility specification encoding shared household workflow setup costs $\kappa_d$, directional marginal slopes $(c_j^+, c_j^-)$, convexity exponents $\gamma_j \ge 1$, and effort-isometric coordinate warping $z = \Psi_x(x')$.
  \item \texttt{{LinearStructuralModel}}: Unit-level Abduct-Act-Predict structural equation fitter (\texttt{{"ridge"}} or \texttt{{"spline"}}) preserving individual residuals across topological interventions.
  \item \texttt{{CapreSuperLearner}} and \texttt{{MahalanobisOverlapIndex}}: Cross-validated multi-family risk ensemble with inter-learner disagreement $\sigma_{{\mathrm{{MD}}}}(x')$ and Gaussian-kernel Kish Effective Sample Size $\mathrm{{ESS}}(x')$.
  \item \texttt{{CapreExplainer}}: Counterfactual solver returning JSON-serializable \texttt{{RecourseResult}} portfolios. Only a predictor and training data are required; \nolinkurl{{price_table}}, \texttt{{dag}}, and \texttt{{scm}} are optional, and \texttt{{mode="auto"}} selects among \nolinkurl{{flat_unpriced}}, \nolinkurl{{flat_priced}}, \nolinkurl{{flat_locked_priced}}, \nolinkurl{{causal_unpriced}}, and \nolinkurl{{causal_priced}} (\texttt{{CAPRE}}) from the inputs supplied.
\end{{itemize}}

\section{{Study 1: Causal Ancestor Gating and Effort-Isometric Warping}}

On the synthetic two-pathway credit-default cohort generated by \nolinkurl{{make_credit_default_demo}} ($n = 2{{,}}000$ loan applications: $1{{,}}500$ training and $500$ held-out test around a $9\%$ default rate; out-of-bag Youden lending cutoff $\tau^* = {tau_rf:.3f}$, monthly effort budget $B = 5.0$), \texttt{{DAGSpec}} partitions observed bureau and linked bank-account features into:
\begin{{itemize}}
  \item \textbf{{Observed causal ancestors ($\mathrm{{Anc}}_G(Y)$):}} {anc_list}.
  \item \textbf{{Excluded recording counts ($\mathcal{{D}}_G$):}} {non_anc_list}.
  \item \textbf{{Confounded ancestors ($\mathrm{{Anc}}_G^{{\mathrm{{conf}}}}(Y)$):}} {conf_list} (observed causes for which no adjustment is possible).
\end{{itemize}}

\texttt{{capre}} does not require a complete pairwise underwriting DAG, avoiding circularity when fine-grained balance-sheet wiring is unknown. Calling \nolinkurl{{DAGSpec.from_tiers}} encodes either sink-only exclusions (knowing solely that inquiry and overdraft-alert counts lie downstream of cash-flow distress) or coarse block tiers; by Frisch-Waugh-Lovell projection, linear Abduct-Act-Predict propagation of lever interventions $\mathrm{{do}}(A = a')$ on an edge-free mediator tier yields the same finite-sample counterfactual mediator state as any internal cascade $M_1 \to M_2$:

\begin{{lstlisting}}[style=pycapre]
from capre import DAGSpec

dag_partial = DAGSpec.from_tiers(
    outcome="loan_default",
    sinks=["hard_inquiries_12m", "overdraft_alerts_12m"],
    baseline=["credit_history_years"],
    levers=["auto_paydown_usd", "savings_transfer_usd", "extra_work_hours"],
    mediators=["revolving_util_pct", "cushion_months"],
    latent_severity=True,
)
\end{{lstlisting}}

Fitting a full-file predictor $\hat{{f}}_{{\mathrm{{full}}}}$ on all eight columns and an ancestor predictor $\hat{{f}}_{{\mathrm{{Anc}}}}$ on the six observed causes isolates the effect of effort pricing, graph gating, and structural propagation:

\begin{{lstlisting}}[style=pycapre]
from sklearn.ensemble import RandomForestClassifier
from capre import CapreExplainer, LinearStructuralModel, make_credit_default_demo

demo = make_credit_default_demo(n=2000, gamma_u=1.0, seed=42)
train_df, test_df = demo.df.iloc[:1500], demo.df.iloc[1500:]

rf_kw = dict(n_estimators=200, min_samples_leaf=12, random_state=42)
rf_full = RandomForestClassifier(**rf_kw).fit(
    train_df[list(demo.feature_columns)], train_df[demo.outcome]
)
rf_anc = RandomForestClassifier(**rf_kw).fit(
    train_df[list(demo.ancestor_columns)], train_df[demo.outcome]
)
scm = LinearStructuralModel(demo.dag, outcome=demo.outcome, method="ridge").fit(
    train_df
)

explainer = CapreExplainer(
    predict_proba_fn=lambda X: (
        rf_full.predict_proba(X[list(demo.feature_columns)])[:, 1]
    ),
    causal_predict_proba_fn=lambda X: (
        rf_anc.predict_proba(X[list(demo.ancestor_columns)])[:, 1]
    ),
    train_df=train_df,
    feature_columns=demo.feature_columns,
    outcome=demo.outcome,
    price_table=demo.price_table,
    dag=demo.dag,
    scm=scm,
)
applicant = test_df.iloc[{chosen_idx}]
res = explainer.explain(applicant, threshold={tau_rf:.3f}, budget=5.0)  # mode="auto"
\end{{lstlisting}}

Table~\ref{{tab:py_modes}} compares four solver regimes on held-out applicant {chosen_idx} (observed \nolinkurl{{auto_paydown_usd}} $= {applicant['auto_paydown_usd']:.0f}$ USD, \nolinkurl{{savings_transfer_usd}} $= {applicant['savings_transfer_usd']:.0f}$ USD, \nolinkurl{{revolving_util_pct}} $= {applicant['revolving_util_pct']:.1f}\%$, \nolinkurl{{hard_inquiries_12m}} $= {int(applicant['hard_inquiries_12m'])}$, and \nolinkurl{{overdraft_alerts_12m}} $= {int(applicant['overdraft_alerts_12m'])}$). {fp_sentence} \citep{{miller2020strategic,karimi2021recourse}}. Full \nolinkurl{{causal_priced}} (\texttt{{CAPRE}}) excludes recording counts and propagates upstream principal paydown through balance-sheet mediators ($\mathrm{{ICER}} = {top_capre.icer:.2f}$ effort units per default-probability point, overlap $\mathrm{{ESS}} = {top_capre.overlap_ess:.1f}$ comparable applicants).

\begin{{table}}[!ht]
\centering
\footnotesize
\setlength{{\tabcolsep}}{{4.5pt}}
\caption{{Four solver regimes evaluated in Python on held-out credit applicant {chosen_idx} ($\tau^* = {tau_rf:.3f}$, $B = 5.0$; the plain search \nolinkurl{{flat_unpriced}} reports standardized $L_1$ distance).}}
\label{{tab:py_modes}}
\vspace{{4pt}}
\begin{{tabular}}{{llrrr>{{\raggedright\arraybackslash}}p{{0.31\textwidth}}}}
\toprule
Solver mode & Predictor & Before & After & Effort $C$ & Top candidate action \\
\midrule
{chr(10).join(mode_rows_tex)}
\bottomrule
\end{{tabular}}
\end{{table}}

Within each shared household domain $d$ with initiation cost $\kappa_d$ (where co-configured domain levers such as \nolinkurl{{auto_paydown_usd}} and \nolinkurl{{savings_transfer_usd}} share $\kappa_{{\mathrm{{budget}}}} = 0.45$ with no extra per-lever setup), \nolinkurl{{PriceTable.elastic_warp_vector}} maps candidate shifts into effort-isometric coordinates
\begin{{equation}}
  z_j \;=\; \operatorname{{sign}}(x'_j - x_j)\sqrt{{c_j^{{\pm}}\!\left(\frac{{|x'_j - x_j|}}{{\sigma_j}}\right)^{{\gamma_j}}}},
  \qquad
  \kappa_d + \|z\|_2^2 \;=\; C(x \to x'_S) \;\le\; B,
\end{{equation}}
stretching high-elasticity directions outward into an equal-effort \emph{{isochrone}} ball \citep{{tobler1993hiking}}, while \texttt{{CapreExplainer}} returns the cheapest passing plan from each combination of effort domains and lever sets.

\section{{Study 2: Addressing Model Dependence with \texttt{{CapreSuperLearner}}}}

To guard against single-learner extrapolation outside historical underwriting support \citep{{king2006dangers}}, \texttt{{CapreSuperLearner}} stacks four functional families (penalized logistic regression, cubic-spline additive logistic regression, monotonic histogram gradient boosting, and regularized random forests) via out-of-fold log-loss minimization \citep{{vanderlaan2007super}}.

\begin{{lstlisting}}[style=pycapre]
from capre import CapreExplainer, CapreSuperLearner, LinearStructuralModel

sl_anc = CapreSuperLearner(
    feature_columns=demo.ancestor_columns,
    cv_folds=5,
    monotonic_cst={{
        "auto_paydown_usd": -1,
        "savings_transfer_usd": -1,
        "extra_work_hours": -1,
        "revolving_util_pct": 1,
        "cushion_months": -1,
    }},
    seed=2026,
).fit(train_df, train_df[demo.outcome])

scm_spline = LinearStructuralModel(
    demo.dag, outcome=demo.outcome, method="spline"
).fit(train_df)
explainer = CapreExplainer.from_superlearner(
    causal_superlearner=sl_anc,
    train_df=train_df,
    feature_columns=demo.feature_columns,
    outcome=demo.outcome,
    price_table=demo.price_table,
    dag=demo.dag,
    scm=scm_spline,
)
res = explainer.explain(
    applicant,
    threshold=sl_anc.oof_youden_threshold(),
    budget=5.0,
    lambda_md=0.5,
    min_overlap_ess=15.0,
)
\end{{lstlisting}}

Table~\ref{{tab:py_sl}} reports the 5-fold cross-validated weights and held-out disagreement audit across ${n_flagged}$ flagged test applications ($\tau^* = {tau_sl:.3f}$), and Figure~\ref{{fig:py_ray}} plots the four learner trajectories along the leading \texttt{{CAPRE}} repayment ray. Across the ${n_flagged}$ flagged applications (${len(unp_md)}/{n_flagged}$ flipped under the plain search \nolinkurl{{flat_unpriced}}, ${len(cap_md)}/{n_flagged}$ under conservative \texttt{{CAPRE}}), mean inter-learner standard deviation $\sigma_{{\mathrm{{MD}}}}$ is ${float(np.mean(unp_md)):.4f}$ under the plain search and ${float(np.mean(cap_md)):.4f}$ under conservative \texttt{{CAPRE}}, and median six-ancestor local support is $\mathrm{{ESS}} = {float(np.median(unp_ess)):.1f}$ and ${float(np.median(cap_ess)):.1f}$ comparable training applicants \citep{{kish1965survey}}.

\begin{{table}}[!ht]
\centering
\small
\caption{{Five-fold cross-validated \texttt{{CapreSuperLearner}} weights on the six credit ancestors ($n = 1{{,}}500$ training applicants).}}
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

\begin{{figure}}[!ht]
\centering
\begin{{tikzpicture}}
\begin{{axis}}[
  width=0.84\textwidth,
  height=5.2cm,
  xlabel={{Step along causal repayment bundle (\% from observed file to proposed target)}},
  ylabel={{Predicted 12-month default probability}},
  xmin=0, xmax=100,
  ymin=0, ymax={y_max:.2f},
  grid=major,
  grid style={{gray!18}},
  legend pos=north east,
  legend columns=2,
  legend style={{font=\scriptsize, draw=gray!30, fill=white, column sep=4pt}},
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
\addlegendentry{{Lending cutoff ($\tau^* = {tau_sl:.3f}$)}}
\end{{axis}}
\end{{tikzpicture}}
\caption{{Predicted 12-month default probability across all four \texttt{{CapreSuperLearner}} functional families along the spline-propagated causal repayment bundle in Python, showing inter-learner agreement inside historical underwriting support ($\mathrm{{ESS}} = {q_opt.overlap_ess:.1f}$ comparable applicants).}}
\label{{fig:py_ray}}
\end{{figure}}

\FloatBarrier
\section{{Cross-Graph Structural Sensitivity Across Competing DAGs}}

Learner agreement ($\sigma_{{\mathrm{{MD}}}}$) and overlap ($\mathrm{{ESS}}$) assess estimation support inside one declared graph; they do not establish whether an intervention holds up under competing causal assumptions. When domain experts specify rival graphs, \nolinkurl{{explainer.graph_sensitivity}} (or passing \nolinkurl{{rival_dags}} and \nolinkurl{{require_all_graphs=True}} to \nolinkurl{{explain}}) runs each graph's identifiability gate and ancestor-matched estimation pass separately (Table~\ref{{tab:py_gs}}).

\begin{{table}}[!ht]
\centering
\small
\caption{{Cross-graph audit of the leading conservative \texttt{{CAPRE}} plan across four competing domain graphs ($\tau^* = {tau_sl:.3f}$, $\lambda_{{\mathrm{{MD}}}} = 0.5$, minimum $\mathrm{{ESS}} = 15.0$).}}
\label{{tab:py_gs}}
\vspace{{4pt}}
\begin{{tabular}}{{lccrrrc}}
\toprule
Competing graph & Ancestor & Lever conf.\ & Risk $\hat{{p}}$ & Buffered & $\mathrm{{ESS}}$ & Verdict \\
\midrule
{chr(10).join(gs_rows_tex)}
\bottomrule
\end{{tabular}}
\end{{table}}

\FloatBarrier
\section*{{Acknowledgments}}
We thank Dr.\ Imran Sarmad for suggesting the cross-graph structural sensitivity diagnostic (\texttt{{CapreExplainer.graph\_sensitivity}} and \texttt{{capre\_graph\_sensitivity()}}) across domain-specified competing causal graphs, keeping structural identification sensitivity distinct from within-graph learner disagreement and overlap.

\begin{{thebibliography}}{{99}}
\small\setlength{{\itemsep}}{{2pt}}
\bibitem[Karimi et~al.(2021)]{{karimi2021recourse}}
Karimi, A.-H., Sch{{\"o}}lkopf, B., and Valera, I. (2021).
Algorithmic recourse: from counterfactual explanations to interventions.
In \emph{{Proceedings of ACM FAccT}}, pages 353--362.

\bibitem[King and Zeng(2006)]{{king2006dangers}}
King, G. and Zeng, L. (2006).
The dangers of extreme counterfactuals.
\emph{{Political Analysis}}, 14(2):131--159.

\bibitem[Kish(1965)]{{kish1965survey}}
Kish, L. (1965).
\emph{{Survey Sampling}}.
John Wiley \& Sons, New York.

\bibitem[Miller et~al.(2020)]{{miller2020strategic}}
Miller, J., Milli, S., and Hardt, M. (2020).
Strategic classification is causal modeling in disguise.
In \emph{{Proceedings of ICML}}, volume 119 of \emph{{PMLR}}, pages 6917--6926.

\bibitem[Mothilal et~al.(2020)]{{mothilal2020dice}}
Mothilal, R.~K., Sharma, A., and Tan, C. (2020).
Explaining machine learning classifiers through diverse counterfactual explanations.
In \emph{{Proceedings of ACM FAT*}}, pages 607--617.

\bibitem[Tobler(1993)]{{tobler1993hiking}}
Tobler, W. (1993).
Three presentations on geographical analysis and modeling.
Technical Report 93-1, NCGIA.

\bibitem[Ustun et~al.(2019)]{{ustun2019actionable}}
Ustun, B., Spangher, A., and Liu, Y. (2019).
Actionable recourse in linear classification.
In \emph{{Proceedings of ACM FAT*}}, pages 10--19.

\bibitem[van~der Laan et~al.(2007)]{{vanderlaan2007super}}
van~der Laan, M.~J., Polley, E.~C., and Hubbard, A.~E. (2007).
Super learner.
\emph{{Statistical Applications in Genetics and Molecular Biology}}, 6(1):Article 25.

\bibitem[van~der Zander et~al.(2019)]{{vanderzander2019separators}}
van~der Zander, B., Li{{\'s}}kiewicz, M., and Textor, J. (2019).
Separators and adjustment sets in causal graphs: complete criteria and an algorithmic framework.
\emph{{Artificial Intelligence}}, 270:1--40.
\end{{thebibliography}}

\end{{document}}
"""

    tex_path = HERE / "capre-python-guide.tex"
    tex_path.write_text(tex, encoding="utf-8")

    pdflatex = find_pdflatex()
    log_path = HERE / "capre-python-guide.log"
    for pass_idx in range(3):
        res = subprocess.run(
            [pdflatex, "-interaction=nonstopmode", tex_path.name],
            cwd=str(HERE),
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            print(res.stdout[-2500:])
            raise RuntimeError("pdflatex failed on capre-python-guide.tex")
        log_text = log_path.read_text(encoding="utf-8", errors="replace")
        if pass_idx >= 1 and not re.search(r"Rerun to get", log_text, re.IGNORECASE):
            break
    bad_pattern = re.compile(
        r"Overfull \\[hv]box|Underfull \\[hv]box|undefined (?:references|citations)|"
        r"(?:Citation|Reference) .+ undefined|Rerun to get",
        re.IGNORECASE,
    )
    bad_lines = [ln for ln in log_text.splitlines() if bad_pattern.search(ln)]
    if bad_lines:
        raise RuntimeError(
            "LaTeX typesetting warnings in capre-python-guide.log:\n  " + "\n  ".join(bad_lines)
        )

    for ext in (".aux", ".log", ".out"):
        aux = HERE / f"capre-python-guide{ext}"
        if aux.exists():
            aux.unlink()

    pdf_path = HERE / "capre-python-guide.pdf"
    print(f"Compiled {pdf_path} ({pdf_path.stat().st_size // 1024} KB) with zero typesetting warnings.")

    # Mirror into docs/vignettes/ for GitHub Pages & PyPI Documentation link
    docs_vig = HERE.parents[1] / "docs" / "vignettes"
    docs_vig.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pdf_path, docs_vig / "capre-python-guide.pdf")


if __name__ == "__main__":
    main()
