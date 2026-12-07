# Formal Arguments: Structural Validity, Action Pricing, Effort-Warped Surfaces, and DAG Monotonicity

This document records the mathematical foundations for **CAPRE** (*Causal Price-Elastic Recourse*, package `capre`) and its companion surface-warping and graph-monotonicity propositions. Machine-checked finite-graph, effort-isometry, and 4-node structural counterparts live in [`theory/lean4/CapreFormal.lean`](lean4/CapreFormal.lean) (`leanprover/lean4:v4.36.0`).

## 1. Structural Causal Model Setup

Let $`\mathcal{M} = \langle U, V \cup \{Y\}, \mathcal{F}, P(U) \rangle`$ be a structural causal model (SCM) inducing a directed acyclic graph (DAG) $`G = (V \cup \{Y\}, E)`$ over pre-outcome observed features $`V = \{X_1, \dots, X_p\}`$, binary outcome $`Y \in \{0, 1\}`$, and exogenous disturbances $`U`$ (including possible latent common causes $`U_{\mathrm{sev}}`$). Each endogenous node satisfies $`X_j = g_j(X_{\mathrm{Pa}_G(j)}, U_j)`$ and $`Y = g_Y(X_{\mathrm{Pa}_G(Y)}, U_Y)`$.

Partition $`V`$ along two distinct axes:
1. **Structural causal ancestry:**
   - Outcome ancestors: $`\mathrm{Anc}_G(Y) = \{X_j \in V : \text{there exists a directed path } X_j \to \dots \to Y \text{ in } G\}`$.
   - Non-ancestors (diagnostic proxies, symptoms, colliders, post-outcome records): $`\mathcal{D}_G = V \setminus \mathrm{Anc}_G(Y)`$.
   - Confounded ancestors: $`\mathrm{Anc}_G^{\mathrm{conf}}(Y) = \{X_j \in \mathrm{Anc}_G(Y) : \text{no } Z \subseteq V \setminus \{X_j\} \text{ satisfies the adjustment criterion relative to } (X_j, Y) \text{ in } G\}`$, the observed ancestors whose total effect on $`Y`$ no adjustment for observed variables identifies (Shpitser, VanderWeele and Robins, 2010; Perković et al., 2018). Call a node *forbidden* when it lies on a directed path from $`X_j`$ to $`Y`$ and is not $`X_j`$, or descends from such a node. A set $`Z`$ satisfies the criterion when it contains no forbidden node and blocks every path between $`X_j`$ and $`Y`$ that is not a directed path from $`X_j`$ to $`Y`$. Membership is decided without enumerating sets (van der Zander, Liśkiewicz and Textor, 2019): $`X_j \in \mathrm{Anc}_G^{\mathrm{conf}}(Y)`$ exactly when the observed ancestors of $`X_j`$ or $`Y`$, excluding $`X_j`$, $`Y`$ and the forbidden nodes, fail to d-separate $`X_j`$ from $`Y`$ once the first edge of every directed path from $`X_j`$ to $`Y`$ is deleted. Remark 1 compares this set with the wider latent-path set that earlier versions of `capre` used.
2. **Operational bedside disutility:** On standardized feature units $`\sigma_j > 0`$, moving $`x \to x'_S`$ across active workflow domains $`\mathcal{D}_{\mathrm{dom}}(S)`$ incurs scope-subadditive setup plus directional convex effort:

   ```math
   C(x \to x'_S) = \sum_{d \in \mathcal{D}_{\mathrm{dom}}(S)} \kappa_d + \sum_{j \in S \setminus S_{\mathrm{shared}}} \kappa_j + \sum_{j \in S} \left[ c_j^+ \left(\frac{(x'_j - x_j)_+}{\sigma_j}\right)^{\!\gamma_j} + c_j^- \left(\frac{(x_j - x'_j)_+}{\sigma_j}\right)^{\!\gamma_j} \right],
   ```

   where $`\kappa_d, \kappa_j \ge 0`$ are domain and lever initiation costs, $`c_j^+, c_j^- \in [0, \infty]`$ are directional marginal slopes ($`+\infty`$ forbids harmful or impossible directions), $`\gamma_j \ge 1`$ is the effort convexity exponent, and $`B > 0`$ is the shift action budget.

## 2. Diagnostic-Proxy Goodhart Trap and Confounded Ancestors

### Proposition 1 (The Diagnostic-Proxy Goodhart Trap)
Suppose $`G`$ contains a latent severity factor $`U_{\mathrm{sev}}`$ with edges $`U_{\mathrm{sev}} \to D`$ ($`D \in \mathcal{D}_G`$, $`D \notin \mathrm{Anc}_G(Y)`$) and $`U_{\mathrm{sev}} \to Y`$. Let $`f^*(x) = P(Y = 1 \mid X = x)`$ be the Bayes-optimal observational risk predictor. For a flagged patient $`x`$ with $`f^*(x) > \tau^*`$, suppose there exists $`d^*`$ such that $`f^*(x_{-D}, d^*) \le \tau^*`$ and

```math
C_D(x_D \to d^*) < \inf \big\{ C(x \to x') : x'_{-D} \neq x_{-D}, \; f^*(x') \le \tau^* \big\}.
```

Then:
1. **Unique proxy selection:** Every global minimizer $`\tilde{x}`$ of $`\min_{x' : f^*(x') \le \tau^*} C(x \to x')`$ satisfies $`\tilde{x}_{-D} = x_{-D}`$ and $`\tilde{x}_D \neq x_D`$ (alters $`D`$ alone).
2. **Zero interventional effect:** Under $`\mathcal{M}`$, intervening on $`D`$ leaves the structural equations and exogenous distribution of $`(\mathrm{Anc}_G(Y), U_Y)`$ invariant, so $`Y^{\mathrm{do}(X = \tilde{x})}(u) = Y(u)`$ for every unit $`u`$ and

   ```math
   P\big(Y^{\mathrm{do}(X = \tilde{x})} = 1 \mid X = x\big) = P(Y = 1 \mid X = x) > \tau^*.
   ```

*Why realistic clinical pricing amplifies proxy share relative to unpriced search:* Unpriced $`L_1`$ search freely perturbs endogenous physiological mediators ($`M \in \mathrm{Pa}_G(Y)`$) and baseline chronic traits. Setting $`c_M^\pm = +\infty`$ on endogenous mediators and pricing chronic traits above $`B`$ without imposing $`S \subseteq \mathrm{Anc}_G(Y)`$ collapses non-proxy feasible routes (mediator starvation) and concentrates surviving low-cost solutions onto cheap monitoring counts $`D \in \mathcal{D}_G`$.

### Corollary 1 (Partial-Proxy Bias on Confounded Ancestors)
Excluding $`\mathcal{D}_G`$ eliminates pure non-ancestor shortcuts ($`0\%`$ edits on $`\mathcal{D}_G`$). An ancestor $`A \in \mathrm{Anc}_G(Y)`$ can still act as a *partial proxy* for unobserved severity $`U_{\mathrm{sev}}`$, through either fitted model:
1. **Mediator equation.** If $`U_{\mathrm{sev}}`$ is a parent of a mediator $`M`$ with $`A \in \mathrm{Pa}_G^{\mathrm{obs}}(M)`$, regressing $`M`$ on $`\mathrm{Pa}_G^{\mathrm{obs}}(M)`$ omits $`U_{\mathrm{sev}}`$ and biases the structural slope $`\hat{\beta}_{A \to M}`$ whenever $`\mathrm{Cov}(A, U_{\mathrm{sev}} \mid \mathrm{Pa}_G^{\mathrm{obs}}(M) \setminus \{A\}) \neq 0`$.
2. **Outcome predictor.** If $`U_{\mathrm{sev}}`$ is a parent of both $`Y`$ and an ancestor $`A`$ that the plan sets directly, an observational risk predictor $`f_{\mathrm{Anc}}(x_{\mathrm{Anc}}) = P(Y = 1 \mid X_{\mathrm{Anc}} = x_{\mathrm{Anc}})`$ updates its implicit posterior $`P(U_{\mathrm{sev}} \mid X_{\mathrm{Anc}})`$ when $`A`$ moves toward healthier values, inflating apparent model recourse relative to unit-level oracle recourse $`P(Y^{\mathrm{do}(A = a')} = 1 \mid x, u) \le \tau^*`$.

Whenever $`U_{\mathrm{sev}}`$ is a parent of $`A`$ and of $`Y`$, or of $`A`$ and of a mediator $`M`$ that $`A`$ points into, $`A \in \mathrm{Anc}_G^{\mathrm{conf}}(Y)`$: the path $`A \leftarrow U_{\mathrm{sev}} \to Y`$ contains no observed node, and $`A \leftarrow U_{\mathrm{sev}} \to M \to \dots \to Y`$ is blocked only by $`M`$ or a later node on it, each forbidden for $`A`$ because it lies on a directed path from $`A`$ to $`Y`$. The converse fails. Item 1 needs only dependence between $`A`$ and $`U_{\mathrm{sev}}`$ given the other regressors, so it also reaches ancestors outside $`\mathrm{Anc}_G^{\mathrm{conf}}(Y)`$ (Remark 1, example (i)).

Consequently, point identification of interventional recourse requires (i) invertible additive exogenous noise on continuous mediators for abduction, (ii) no unmeasured confounding at any step from $`S`$ through the mediators to $`Y`$ (conditions (a) and (b) of Theorem 1, item 3), and (iii) positivity at propagated counterfactual states. `capre` reports the members of $`\mathrm{Anc}_G^{\mathrm{conf}}(Y)`$ among the model features as `confounded_ancestors` with every result from a mode that uses the graph, whatever $`S`$ is, and marks them in the graph plot. The search does not use the flag to block or rank plans. Risk drops propagated from or through a reported ancestor should be read as working-DAG sensitivity projections.

### Remark 1 (The Latent-Path Set, Containment, and What Membership Certifies)
Write $`U_{\mathrm{lat}}`$ for the latent nodes of $`G`$. Earlier versions of `capre` defined the confounded set as the latent-path set

```math
\mathrm{Anc}_G^{\mathrm{lat}}(Y) = \{X_j \in \mathrm{Anc}_G(Y) : \mathrm{Anc}_G(X_j) \cap \mathrm{Anc}_{G_{\underline{X_j}}}(Y) \cap U_{\mathrm{lat}} \neq \emptyset\},
```

where $`G_{\underline{X_j}}`$ deletes the outgoing edges of $`X_j`$: some latent ancestor of $`X_j`$ reaches $`Y`$ along a directed path that avoids $`X_j`$, whether or not an observed node blocks that path. The packages compute both sets: `capre_confounded_ancestors(rule = "adjustment")` (the default) and `rule = "latent_path"` in R, and the same `rule` argument of `DAGSpec.confounded_ancestors` in Python.

1. **Containment:** $`\mathrm{Anc}_G^{\mathrm{conf}}(Y) \subseteq \mathrm{Anc}_G^{\mathrm{lat}}(Y)`$.

   *Proof.* In this proof a node counts as its own ancestor. Let $`X \in \mathrm{Anc}_G^{\mathrm{conf}}(Y)`$. Let $`Z`$ be the observed ancestors of $`X`$ or $`Y`$, excluding $`X`$, $`Y`$ and the nodes forbidden for $`X`$, and let $`G'`$ be $`G`$ without the first edge of each directed path from $`X`$ to $`Y`$. By the constructive criterion, some path $`\pi = (X = v_0, v_1, \dots, v_k = Y)`$ in $`G'`$ is open given $`Z`$. Every node on an open path is an ancestor of an endpoint or of a conditioning node, and every member of $`Z`$ is an ancestor of $`X`$ or $`Y`$, so each $`v_i`$ is an ancestor of $`X`$ or of $`Y`$ in $`G`$. The first edge cannot be $`X \to v_1`$: a child of $`X`$ is not an ancestor of $`X`$, so $`v_1`$ would be an ancestor of $`Y`$, and $`G'`$ does not contain that edge. Hence $`v_1 \to X`$. Let $`v_i`$ be the last node on $`\pi`$ that is an ancestor of $`X`$, so $`1 \le i < k`$. Because $`v_{i+1}`$ is not an ancestor of $`X`$, the edge between them is $`v_i \to v_{i+1}`$. That makes $`v_i`$ a non-collider on $`\pi`$, so $`v_i \notin Z`$. An ancestor of $`X`$ other than $`X`$ is neither $`Y`$ nor a descendant of $`X`$, so it is left out of $`Z`$ only when it is latent: $`v_i \in U_{\mathrm{lat}}`$. The node $`v_{i+1}`$ is an ancestor of $`Y`$ and not of $`X`$, so a directed path leads from it to $`Y`$ and no such path passes through $`X`$. Prefixing $`v_i`$ gives a latent ancestor of $`X`$ with a directed path to $`Y`$ that avoids $`X`$, which is membership in $`\mathrm{Anc}_G^{\mathrm{lat}}(Y)`$. $`\square`$

2. **The inclusion can be strict.** (i) In $`U \to B \to A \to M \to Y`$ with $`U \to M`$ and $`U`$ latent, $`\{B\}`$ is a valid adjustment set for $`A`$, so $`\mathrm{Anc}_G^{\mathrm{conf}}(Y) = \{B\}`$ while $`\mathrm{Anc}_G^{\mathrm{lat}}(Y) = \{A, B\}`$. (ii) In the front-door graph $`U \to X`$, $`U \to Y`$, $`X \to M \to Y`$ with $`U`$ latent, $`\mathrm{Anc}_G^{\mathrm{conf}}(Y) = \{X\}`$ while $`\mathrm{Anc}_G^{\mathrm{lat}}(Y) = \{X, M\}`$.

3. **What membership certifies.** $`X_j \in \mathrm{Anc}_G^{\mathrm{conf}}(Y)`$ says that no adjustment for observed variables identifies the total effect of $`X_j`$ on $`Y`$. The effect may still be identified by other means: in example (ii), $`X`$ is a member and its effect is identified through $`M`$ (Pearl, 1995). Membership is assessed one variable at a time, so it does not assess the joint intervention of a plan that moves several levers. $`X_j \notin \mathrm{Anc}_G^{\mathrm{conf}}(Y)`$ says that a valid adjustment set exists. Whether the fitted equations used one is a separate question, because $`\hat{\mathcal{M}}_G`$ regresses each node on its observed parents. In example (i), $`A`$ is not a member, yet $`\mathrm{Pa}_G^{\mathrm{obs}}(M) = \{A\}`$ leaves $`A \leftarrow B \leftarrow U \to M`$ open. With unit coefficients and independent unit-variance noise, $`\mathrm{Cov}(A, U) = 1`$ and $`\mathrm{Var}(A) = 3`$, so the fitted slope of $`M`$ on $`A`$ converges to $`4/3`$ against a structural slope of $`1`$, and adding $`B`$ to the regression restores $`1`$.

## 3. Effort-Isometric Surface Warping and Portfolio Diversity

### Proposition 2 (Effort-Isometric Coordinate Warp and Euclidean Ball Duality)
Fix a baseline patient $`x`$ and a shared clinical workflow domain $`d`$ with initiation cost $`\kappa_d \ge 0`$ (where co-delivered levers $`j \in S_d \subseteq \mathrm{Anc}_G(Y)`$ carry $`\kappa_j = 0`$ beyond $`\kappa_d`$). Define the directional elastic coordinate homeomorphism $`\Psi_x : \mathbb{R}^{|S_d|} \to \mathbb{R}^{|S_d|}`$ componentwise on finite-cost orthants by

```math
z_j = \Psi_{x,j}(x'_j) = \begin{cases} +\sqrt{c_j^+ \bigl((x'_j - x_j)/\sigma_j\bigr)^{\gamma_j}}, & x'_j \ge x_j, \\[4pt] -\sqrt{c_j^- \bigl((x_j - x'_j)/\sigma_j\bigr)^{\gamma_j}}, & x'_j < x_j, \end{cases}
```

mapping forbidden directions ($`c_j^\pm = +\infty`$) to $`\pm\infty`$ and non-ancestors $`D \in \mathcal{D}_G`$ to $`z_D \equiv 0`$. Then:
1. **Exact Effort Isometry (discrete bundle counterpart machine-checked as `elasticBall_iff_cost` in `CapreFormal.lean`):** For every nonzero active bundle $`x'_{S_d} \neq x_{S_d}`$,

   ```math
   \kappa_d + \|z\|_2^2 = \kappa_d + \sum_{j \in S_d} z_j^2 = C(x \to x'_{S_d}),
   ```

   so the anisotropic convex budget $`C(x \to x'_{S_d}) \le B`$ is equivalent to the punctured Euclidean ball $`0 < \|z\|_2^2 \le B - \kappa_d`$.
2. **Causal Risk Pullback:** Pulling the ancestor risk surface back through the abducted structural equations $`\tilde{R}_x(z) = \hat{f}_{\mathrm{Anc}}\bigl(\hat{\mathcal{M}}_G(\mathrm{do}(X_{S_d} = \Psi_x^{-1}(z)); \hat{u})_{\mathrm{Anc}}\bigr)`$ contracts elastic levers (small $`c_j^\pm`$) toward the origin so unit radial steps carry steeper directional risk reductions $`\|\nabla_z \tilde{R}_x\|`$, while stretching stiff levers (large $`c_j^\pm`$) outward.
3. **Geometric Complementarity with Portfolio Diversity:** Without causal ancestor gating and effort warping, any Euclidean diversity objective over unwarped coordinates $`(X, D)`$ treats non-causal surveillance axes and high-effort clinical axes symmetrically. Evaluated instead on the effort-isometric causal chord $`\{z : 0 < \|z\|_2^2 \le B - \kappa_d,\; \tilde{R}_x(z) \le \tau^*\}`$, a determinantal diversity objective ($`\det K_Z`$, where $`K_{Z,ab} = (1 + \|z^{(a)} - z^{(b)}\|_2^2)^{-1}`$; Mothilal, Sharma and Tan, 2020) selects approximately equi-effort, mechanistically distinct care bundles around the minimum-disutility projection $`z^\star`$. The `capre` packages do not implement a determinantal term: they return the cheapest passing plan from each effort domain and lever set.

## 4. Interventional Causal Shapley Gating and Abduct-Act-Predict Search

### Definition 1 (Marginal-Residual Interventional Causal Shapley Value)
Let $`\hat{\mathcal{M}}_G`$ denote structural equations fitted on observed parents in $`G`$, and let $`\hat{P}(U)`$ denote the empirical distribution of abducted background disturbances $`\hat{u}^{(i)} = x^{(i)} - \hat{g}_G(x^{(i)})`$ on training data. For patient $`x`$ and coalition $`S \subseteq V`$, define the interventional value function

```math
v_{x, G}(S) = \mathbb{E}_{U \sim \hat{P}(U)}\!\left[ \hat{f}_{\mathrm{Anc}}\!\big(\hat{\mathcal{M}}_G(\mathrm{do}(X_S = x_S); U)_{\mathrm{Anc}}\big) \right],
```

averaged over linear extensions consistent with the partial order of $`G`$ restricted to $`\mathrm{Anc}_G(Y)`$.

### Proposition 3 (Structural Non-Ancestor Nullity and Indirect Mediator Credit)
Under Definition 1:
1. For every non-ancestor $`D \in \mathcal{D}_G`$, $`\hat{\mathcal{M}}_G(\mathrm{do}(X_{S \cup \{D\}} = x_{S \cup \{D\}}); U)_{\mathrm{Anc}} = \hat{\mathcal{M}}_G(\mathrm{do}(X_S = x_S); U)_{\mathrm{Anc}}`$ identically for all $`S`$ and $`U`$; hence $`v_{x, G}(S \cup \{D\}) - v_{x, G}(S) = 0`$ and $`\phi_D^{\mathrm{causal}}(x; G) = 0`$.
2. For an upstream ancestor $`X_j \in \mathrm{Anc}_G(Y)`$ acting through a mediator $`M \in \mathrm{Desc}_G(j) \cap \mathrm{Anc}_G(Y)`$, coalitions with $`j \in S`$ and $`M \notin S`$ propagate $`\mathrm{do}(X_j = x_j)`$ into $`M`$, so $`\phi_j^{\mathrm{causal}}(x; G)`$ can assign non-zero indirect credit to $`X_j`$ even when $`X_j \notin \mathrm{Pa}_G(Y)`$ (subject to non-cancellation and model sensitivity on support).

### Theorem 1 (Structural Invariants of CAPRE)
Given admissible ancestor pool $`\mathcal{L}(G, B) = \{j \in \mathrm{Anc}_G(Y) \cap \mathcal{M}_{\mathrm{mod}} : \exists x'_j \text{ with } C_j(x_j \to x'_j) \le B\}`$, Abduct-Act-Predict evaluation restricted to $`\mathrm{Anc}_G(Y)`$ and greedy price-weighted minimal-edit pruning satisfy:
1. **Non-ancestor proxy immunity:** Returned action sets satisfy $`S \subseteq \mathrm{Anc}_G(Y)`$ ($`S \cap \mathcal{D}_G = \emptyset`$), and restricting propagation to $`\mathrm{Anc}_G(Y)`$ prevents indirect leakage through non-ancestor descendants even if a full-feature predictor is supplied.
2. **Pruning soundness (machine-checked in Lean 4):** Starting from any threshold-feasible ancestor bundle $`S`$ with $`C(x \to x'_S) \le B`$, iteratively dropping single actions whose removal preserves $`\hat{f}_{\mathrm{Anc}} \le \tau^*`$ retains $`S' \subseteq \mathrm{Anc}_G(Y)`$, threshold feasibility, and $`C(x \to x'_{S'}) \le C(x \to x'_S) \le B`$.
3. **Large-sample causal validity on an unconfounded pathway:** Let $`R = (\mathrm{De}_G(S) \cap \mathrm{Anc}_G(Y)) \setminus S`$ be the observed ancestors that a plan on $`S`$ propagates into, and $`N = \mathrm{Anc}_G(Y) \setminus (S \cup R)`$ the observed ancestors it leaves in place. Suppose that
   - (a) every $`v \in R`$ obeys $`X_v = g_v(X_{\mathrm{Pa}_G^{\mathrm{obs}}(v)}) + \eta_v`$ with $`\eta_v \perp X_{\mathrm{Pa}_G^{\mathrm{obs}}(v)}`$;
   - (b) $`Y = g_Y(X_{\mathrm{Anc}}, \eta_Y)`$ with $`\eta_Y \perp X_S \mid (X_N, \eta_R)`$;
   - (c) both equations hold with $`\eta_R`$ and $`\eta_Y`$ unchanged under $`\mathrm{do}(X_S = x'_S)`$;
   - (d) $`\hat{g}_v`$ and $`\hat{f}_{\mathrm{Anc}}`$ are consistent, and the propagated state lies in the support of $`X_{\mathrm{Anc}}`$.

   Under (a) to (d), the Abduct-Act-Predict risk $`\hat{f}_{\mathrm{Anc}}\big(\hat{\mathcal{M}}_G(\mathrm{do}(X_S = x'_S); \hat{u})_{\mathrm{Anc}}\big)`$ converges to $`P\big(Y^{\mathrm{do}(X_S = x'_S)} = 1 \mid X_{\mathrm{Anc}} = x_{\mathrm{Anc}}\big)`$, so feasible counterfactuals converge to true conditional interventional recourse.

   *Proof sketch.* By (a), regressing $`X_v`$ on its observed parents recovers $`g_v`$ up to a constant, and the abducted residual $`e_v`$ is the unit's $`\eta_v`$. Let $`x'_R`$ be the values propagated from $`x'_S`$ with $`e_R`$ held fixed. Given $`X_N = x_N`$ and $`X_S = x'_S`$, the event $`X_R = x'_R`$ is the event $`\eta_R = e_R`$, so $`f_{\mathrm{Anc}}(x_N, x'_S, x'_R) = P\big(g_Y(x_N, x'_S, x'_R, \eta_Y) = 1 \mid X_N = x_N, X_S = x'_S, \eta_R = e_R\big)`$. By (c), the target is the same probability with $`X_S = x_S`$ in the conditioning event. By (b), the law of $`\eta_Y`$ given $`(X_N, \eta_R, X_S)`$ does not depend on $`X_S`$, so the two agree.

   Conditions (a) and (b) concern every node from $`S`$ to $`Y`$, and $`\mathrm{Anc}_G^{\mathrm{conf}}(Y) \cap S = \emptyset`$ does not imply them, for $`\mathrm{Anc}_G^{\mathrm{conf}}(Y)`$ or for the latent-path set of Remark 1. In $`A \to M_1 \to M_2 \to Y`$ with latent $`U \to M_1`$ and $`U \to M_2`$, the lever $`A`$ has no latent ancestor and both sets equal $`\{M_1\}`$, yet (a) fails at $`M_2`$: with unit coefficients and independent unit-variance noise, the fitted slope of $`M_2`$ on $`M_1`$ converges to $`4/3`$ against a structural slope of $`1`$, so a plan on $`A`$ is propagated too far. A member on the pathway does not settle the question either. In $`A \to M \to Y`$ with latent $`U \to M`$ and $`U \to Y`$, both sets equal $`\{M\}`$ and (a) to (c) hold for a plan on $`A`$, because abduction keeps the residual of $`M`$, which carries everything $`(A, M)`$ say about $`U`$.

## 5. Partial Structural Knowledge, Non-Circularity, and DAG Refinement

A natural methodological concern is apparent circularity: if domain teams already knew the complete pairwise DAG $`G^*`$ across dozens of clinical variables, structural discovery would be unnecessary, whereas if $`G^*`$ is unknown, demanding a full DAG appears circular. CAPRE avoids this circularity because domain physics supplies **qualitative exclusion and role-tier constraints** (what cannot cause injury, and which clinical buckets precede others), while empirical data estimates **quantitative response surfaces** along the permitted tiers (`DAGSpec.from_tiers` in Python and `capre_dag_from_tiers` in R).

1. **Sink-Only Supergraph Soundness (`sink_only_supergraph_gate` and `supergraph_refinement_soundness` in `CapreFormal.lean`):** Suppose domain knowledge establishes *only* that recording tallies and missingness flags $`D`$ lie downstream of illness or clinician concern ($`D \not\to X_{\mathrm{clin}}, Y`$), while the internal causal graph among clinical variables $`X_{\mathrm{clin}}`$ is completely unknown. Forming the maximally conservative supergraph $`H_0`$ in which every variable in $`X_{\mathrm{clin}}`$ points to $`Y`$ and $`D`$ has zero outgoing edges satisfies $`G^* \subseteq H_0`$, yielding $`\mathrm{Anc}_{G^*}(Y) \subseteq \mathrm{Anc}_{H_0}(Y)`$ and $`D \subseteq \mathrm{NonAnc}_{H_0}(Y) \subseteq \mathrm{NonAnc}_{G^*}(Y)`$. More generally, along any chain of edge-deletion supergraphs $`H_0 \supseteq H_1 \supseteq \dots \supseteq H_m = G^*`$, every adjustment set satisfying the generalized adjustment criterion (Perković et al., 2018) in $`H_k`$ remains valid in $`H_{k+1}`$ and $`G^*`$:

   ```math
   \mathrm{ValidBackdoor}(H_0) \subseteq \mathrm{ValidBackdoor}(H_1) \subseteq \dots \subseteq \mathrm{ValidBackdoor}(G^*),
   ```

   while verified non-ancestors expand monotonically ($`\mathrm{NonAnc}_{H_0}(Y) \subseteq \mathrm{NonAnc}_{H_1}(Y) \subseteq \dots \subseteq \mathrm{NonAnc}_{G^*}(Y)`$). Ruling out measurement-to-injury arrows ($`D \not\to Y`$) requires zero assumptions about internal physiological wiring.
2. **Proposition 4 (Finite-Sample Block-Tier Reduced-Form Invariance via Frisch-Waugh-Lovell; discrete cascade verified as `tiered_reduced_form_exact` in `CapreFormal.lean`):** Suppose pre-outcome features are partitioned into four coarse role tiers: baseline traits $`W`$, modifiable care levers $`A`$, endogenous physiological mediators $`M = (M_1, \dots, M_q)`$, and recording sinks $`D`$, with **unknown internal causal ordering** among $`M_1, \dots, M_q`$. Let $`G_{\mathrm{seq}}`$ be *any* DAG in which $`(W, A)`$ are parents of every $`M_k`$ and $`M`$ forms an arbitrary acyclic cascade $`M_{\pi(1)} \to \dots \to M_{\pi(q)}`$, and let $`G_{\mathrm{tier}}`$ be the edge-free block-tier graph (`from_tiers`) omitting all internal $`M_j \to M_k`$ edges. Under unpenalized linear structural equations ($`\lambda = 0`$) in any finite training sample of size $`n`$ with full-column-rank design $`X = [1, W, A]`$:
   - By the Frisch-Waugh-Lovell theorem, regressing $`M_2`$ on $`[X, M_1] = [X, P_X M_1 + \hat{e}_1]`$ (where $`X^\top \hat{e}_1 = 0`$) decomposes the sequential slope as $`\hat{\Pi}_{M_2 \mid X} = \hat{\delta}_{M_2 \mid X, M_1} + \hat{\beta}_{M_2, M_1 \mid X}\hat{\gamma}_{M_1 \mid X}`$ identically in finite samples.
   - Consequently, for every patient $`i`$ and every upstream lever intervention $`\mathrm{do}(A = a')`$ (which does not intervene directly on locked $`M`$), Abduct-Act-Predict propagation under $`G_{\mathrm{tier}}`$ recovers **identically the same finite-sample counterfactual mediator vector $`m'_i`$** as sequential propagation under $`G_{\mathrm{seq}}`$, regardless of the unknown permutation $`\pi`$ or internal mediator weights! Under nonlinear additive models, regressing $`M_k`$ flexibly on $`(W, A)`$ likewise estimates the conditional interventional expectation $`\mathbb{E}[M_k^{\mathrm{do}(A = a')} \mid W]`$ under $`(U_M \perp A \mid W)`$ without specifying internal $`M \to M`$ arrows, while comparing `flat_locked_priced` ($`A \not\to M`$) against `causal_priced` ($`A \to M`$) brackets directional ambiguity across an equivalence class of partial graphs (Maathuis, Kalisch & Bühlmann, 2009).
3. **Non-Monotonicity of Forward Edge Addition and Near-Instrument Amplification:** Moving forward from an empty graph toward $`G^*`$ by adding covariates one at a time is **not** monotone in finite-sample or prior-expected squared bias in general, for three distinct structural reasons: (i) conditioning on an M-collider opens a non-causal path (Ding & Miratrix, 2015), (ii) opposite-signed confounders that partially cancel in a smaller adjustment set can un-cancel when only one is adjusted, and (iii) adjusting for a covariate strongly predictive of treatment $`A`$ and weakly related to $`Y`$ reduces residual exposure variance $`\mathrm{Var}(A \mid W)`$ and amplifies bias from any remaining unmeasured confounder $`U`$ (Z-bias / near-instrument amplification; Ding, VanderWeele & Robins, 2017; Cinelli, Forney & Pearl, 2024). Expected squared bias decreases monotonically only when added covariates block open backdoor paths without reducing unconfounded exposure variance (for example, pure outcome-side ancestors orthogonal to $`U`$).

## 6. Microeconomic and Health-Economic Foundations of Action Pricing

Once the structural ancestor gate restricts search to $`S \subseteq \mathrm{Anc}_G(Y)`$, clinical action prices cease to act as ad hoc patches for causal misspecification and instead play a rigorous microeconomic role: parametrizing the **clinician and health-system disutility function** $`C(x \to x')`$.

### 6.1 Net Clinical Benefit, Shadow Prices, and Marginal Rates of Technical Substitution
Let $`\Delta \hat{R}^{\mathrm{do}}(x \to x'_S) = \hat{f}_{\mathrm{Anc}}(x_{\mathrm{Anc}}) - \hat{f}_{\mathrm{Anc}}(x^{\mathrm{SCM}}(x'_S)_{\mathrm{Anc}})`$ denote the estimated interventional risk reduction, and let $`W_Y > 0`$ denote the health system's willingness-to-work (in bedside nursing minutes or dollars per prevented event; Padula & Delarmente, 2019). Following the Net Health Benefit framework (Stinnett & Mullahy, 1998), the expected **Net Clinical Benefit** of bundle $`x'_S`$ is

```math
\mathrm{NCB}(x \to x'_S; W_Y) = W_Y \cdot \Delta \hat{R}^{\mathrm{do}}(x \to x'_S) - C(x \to x'_S).
```

1. **ICER and Lagrangian Duality:** Every returned `CounterfactualOption` carries an **Incremental Cost-Effectiveness Ratio** $`\mathrm{ICER}(x \to x'_S) = C(x \to x'_S) / \Delta \hat{R}^{\mathrm{do}}(x \to x'_S)`$, preferring $`\mathrm{NCB} > 0 \iff \mathrm{ICER} < W_Y`$. Solving the threshold-constrained problem $`\min_{x'_S \subseteq \mathrm{Anc}_G(Y)} C(x \to x'_S)`$ subject to $`\hat{f}_{\mathrm{Anc}}(x^{\mathrm{SCM}}(x'_S)_{\mathrm{Anc}}) \le \tau^*`$ induces a dual shadow price $`\lambda^* = -\partial C^* / \partial \tau^*`$ equal to the marginal bedside effort required per percentage-point reduction in injury risk at the threshold.
2. **First-Order Optimality Along Iso-Risk Contours:** Along a smooth iso-risk contour $`\hat{f}_{\mathrm{Anc}}(x^{\mathrm{SCM}}(x'_S)_{\mathrm{Anc}}) = \tau^*`$, first-order optimality equates the ratio of marginal disutilities $`\partial C / \partial x'_j \div \partial C / \partial x'_k`$ to the **Marginal Rate of Technical Substitution (MRTS)** $`\partial \hat{f}_{\mathrm{Anc}}^{\mathrm{SCM}} / \partial x'_j \div \partial \hat{f}_{\mathrm{Anc}}^{\mathrm{SCM}} / \partial x'_k`$.

### 6.2 Four-Tier Elicitation Ladder for Clinical Disutility Parameters
1. **Numeraire-Calibrated Subjective Ratio Scales (Rapid Prototyping):** Designate one familiar bedside task (e.g., a standard scheduled turn assist) as the unit numeraire ($`1.0`$ effort unit) and elicit relative setup and marginal effort multiples from clinical leads. Our `Credence`-MIMIC AKI sensitivity arm confirms that `CAPRE` retains full oracle recourse under $`\pm 35\%`$ multiplicative rating noise around true disutilities.
2. **Discrete Choice Experiments (DCEs) Calibrating CAPRE (Stated Preference Utility):** Present critical-care nurses and physicians with paired vignettes of candidate intervention bundles (Lancsar & Louviere, 2008) and fit a random utility / mixed logit model $`U_{i,b} = -\theta_i^\top \phi(x \to x'_b) + \varepsilon_{i,b}`$. Estimated part-worth utilities $`\hat{\theta}`$ identify $`(\kappa_d, c_j^+, c_j^-, \gamma_j)`$ on a common cardinal disutility scale while quantifying inter-clinician preference heterogeneity.
3. **Time-Driven Activity-Based Costing (TDABC; Physical Resource Units):** Measure workflow initiation minutes ($`\kappa_d`$), per-step clinician minutes ($`c_j^\pm`$), and supply costs directly at the bedside (Kaplan & Porter, 2011), setting shift budget $`B`$ to available discretionary nursing minutes per high-risk admission.
4. **Revealed-Preference / Inverse Optimization:** Estimate implicit transition barriers from historical flowsheet transition frequencies among clinically comparable ICU stays, separating biological/protocol constraints from modifiable practice variation.
