# Lean 4 Formalization (`CapreFormal`)

This directory contains a dependency-free Lean 4 specification (`CapreFormal.lean`) verified with `leanprover/lean4:v4.36.0` (`lake build` and `lake env leanchecker CapreFormal`, zero `sorry` axioms).

## Verified Theorems

1. `reachable_trans` & `reachable_mono`: Transitivity of directed reachability and monotonicity under subgraph inclusion ($`G_1 \subseteq G_2`$).
2. `supergraph_refinement_soundness`: Along any supergraph chain $`G^* \subseteq H_2 \subseteq H_1`$, verified non-ancestors expand monotonically ($`\mathcal{D}_{H_1} \subseteq \mathcal{D}_{H_2} \subseteq \mathcal{D}_{G^*}`$) while every true causal ancestor of $`G^*`$ is conservatively retained in $`H_2`$ and $`H_1`$.
3. `nonAncestor_descendant_isolated`: No descendant of a non-ancestor $`d \in \mathcal{D}_G`$ can reach $`Y`$.
4. `causal_gate_rejects_cheap_proxy`: The ancestor admissibility gate rejects any non-ancestor proxy $`d \in \mathcal{D}_G`$ regardless of operational price.
5. `pruneStep_preserves_invariants`: Dropping a redundant lever from a feasible ancestor bundle preserves ancestor admissibility, threshold feasibility, and monotone cost reduction (`bundleCost rest ≤ bundleCost (x :: rest) ≤ budget`).
6. `icu_goodhart_trap_and_do_resolution`: Constructive 4-node ICU structural equation witness (`U_sev`, `LabCount`, `Mobility`, `HAPrI`) proving that reducing `LabCount` is strictly cheaper (`1 < 2`) and flips the observational classifier (`obsClassifierFlag = false`) while leaving true `do`-interventional injury unchanged (`interveneOutcome = true`), whereas `AdmissibleCausalLever` rejects `LabCount`, selects `Mobility`, and reduces `interveneOutcome` to `false`.

### Abduct-act-predict validity (Theorem 1, item 3 of `theory/FORMAL_ARGUMENTS.md`, finite-population form)

7. `stratum_mean_is_structure`: condition (a). If a node's disturbances sum to zero among the units that share its parent values, the stratum total of the node is the stratum size times its structural part, so the mean of a nonempty stratum is the structural part.
8. `abduct_propagate`, `propagate_injective` and `aap_state_exact`: on a pathway of additive structural equations, abduction recovers each disturbance, the map from disturbances to pathway values is one-to-one, and the state propagated from the abducted disturbances is the true counterfactual state.
9. `aap_risk_exact` and `aap_risk_exact_additive`: condition (b). If the law of the outcome's unobserved input does not depend on the lever given the unmoved ancestors and the pathway disturbances, the observational risk at the propagated state equals the interventional risk among the units that share the factual state. The mechanisms are taken as supplied and the equality is stated as cross-multiplied counts, so it is an equality of risks when the factual stratum and the planned stratum are both nonempty (condition (d)). Condition (c) is built into the counterfactual count.
10. Three finite witnesses for the remarks after the theorem:
    - `sharedPop_indep`, `shared_hidden_cause_exact` and `shared_hidden_cause_counts`: a hidden cause shared by a mediator and the outcome, where item 9 applies and the plan changes the risk. The stored disturbance is uncentered; centering it gives the literal form of condition (a) and the same counts.
    - `two_mediator_chain_overshoots`: a lever with no hidden cause, where the fitted step between two mediators is 3 against a structural step of 2.
    - `confounded_lever_breaks_exactness`: a lever that causes the outcome and shares a hidden cause with it, where condition (b) fails and the reported risk is 1 in 4 against an interventional risk of 3 in 4.

These results are about finite populations. They do not check that a fitted regression recovers the mechanisms, and they do not cover continuous variables or the estimation claim of the theorem.

## Local Reproduction

On Windows:

```powershell
winget install --id Lean.Elan --accept-package-agreements --accept-source-agreements
& "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Lean.Elan_Microsoft.Winget.Source_8wekyb3d8bbwe\elan-init.exe" -y --default-toolchain leanprover/lean4:v4.36.0
lake build
lake env leanchecker CapreFormal
```

On macOS / Linux:

```bash
curl https://elan.lean-lang.org/elan-init.sh -sSf | sh -s -- -y --default-toolchain leanprover/lean4:v4.36.0
lake build
lake env leanchecker CapreFormal
```
