# Lean 4 Formalization (`CapreFormal`)

This directory contains a dependency-free Lean 4 specification (`CapreFormal.lean`) verified with `leanprover/lean4:v4.36.0` (`lake build` and `lake env leanchecker CapreFormal`, zero `sorry` axioms).

## Verified Theorems

1. `reachable_trans` & `reachable_mono`: Transitivity of directed reachability and monotonicity under subgraph inclusion ($`G_1 \subseteq G_2`$).
2. `supergraph_refinement_soundness`: Along any supergraph chain $`G^* \subseteq H_2 \subseteq H_1`$, verified non-ancestors expand monotonically ($`\mathcal{D}_{H_1} \subseteq \mathcal{D}_{H_2} \subseteq \mathcal{D}_{G^*}`$) while every true causal ancestor of $`G^*`$ is conservatively retained in $`H_2`$ and $`H_1`$.
3. `nonAncestor_descendant_isolated`: No descendant of a non-ancestor $`d \in \mathcal{D}_G`$ can reach $`Y`$.
4. `causal_gate_rejects_cheap_proxy`: The ancestor admissibility gate rejects any non-ancestor proxy $`d \in \mathcal{D}_G`$ regardless of operational price.
5. `pruneStep_preserves_invariants`: Dropping a redundant lever from a feasible ancestor bundle preserves ancestor admissibility, threshold feasibility, and monotone cost reduction (`bundleCost rest ≤ bundleCost (x :: rest) ≤ budget`).
6. `icu_goodhart_trap_and_do_resolution`: Constructive 4-node ICU structural equation witness (`U_sev`, `LabCount`, `Mobility`, `HAPrI`) proving that reducing `LabCount` is strictly cheaper (`1 < 2`) and flips the observational classifier (`obsClassifierFlag = false`) while leaving true `do`-interventional injury unchanged (`interveneOutcome = true`), whereas `AdmissibleCausalLever` rejects `LabCount`, selects `Mobility`, and reduces `interveneOutcome` to `false`.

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
