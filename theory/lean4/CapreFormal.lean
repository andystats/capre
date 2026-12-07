/-
  CapreFormal.lean
  Machine-checked Lean 4 specification (`leanprover/lean4:v4.36.0`) for CAPRE
  (Causal Price-Elastic Recourse):
    1. Finite directed graphs, reachability monotonicity, and supergraph refinement
       (monotone growth of verified non-ancestors and retention of true ancestors).
    2. Structural ancestor gating (`AdmissibleCausalLever`), multi-lever greedy
       minimal-edit pruning soundness (`pruneStep_preserves_invariants`), and
       discrete domain-setup plus power-disutility ball reduction (`elasticBall_iff_cost`
       and `nonAncestor_zero_warp_invariant`).
    3. A concrete 4-node ICU Structural Causal Model (`ICUSCM`) separating:
       - observational risk scoring (`obsClassifierFlag`, falling into the proxy trap), from
       - structural `do`-interventions (`interveneOutcome`).
    4. A finite-population counterpart of abduct-act-predict validity (Theorem 1, item 3 of
       `theory/FORMAL_ARGUMENTS.md`): `aap_risk_exact` and `aap_risk_exact_additive`, with
       three finite witnesses.
-/

namespace CapreFormal

/-- A directed graph over vertex type `V` represented by an edge predicate. -/
structure DiGraph (V : Type) where
  edge : V → V → Prop

/-- Subgraph relation: every edge of `G1` is present in `G2`. -/
def IsSubgraph {V : Type} (G1 G2 : DiGraph V) : Prop :=
  ∀ u v : V, G1.edge u v → G2.edge u v

/-- Reflexive-transitive directed reachability (`u` reaches `v` in 0 or more steps). -/
inductive Reachable {V : Type} (G : DiGraph V) : V → V → Prop where
  | refl (u : V) : Reachable G u u
  | step {u w v : V} : G.edge u w → Reachable G w v → Reachable G u v

/-- Transitivity of directed reachability. -/
theorem reachable_trans {V : Type} {G : DiGraph V} {u w v : V}
    (h1 : Reachable G u w) (h2 : Reachable G w v) : Reachable G u v := by
  induction h1 with
  | refl _ => exact h2
  | step hEdge _ ih => exact Reachable.step hEdge (ih h2)

/-- Strict causal ancestor of outcome `y` (`x ≠ y` and `x` reaches `y`). -/
def IsCausalAncestor {V : Type} (G : DiGraph V) (x y : V) : Prop :=
  x ≠ y ∧ Reachable G x y

/-- Non-ancestor node (`x ≠ y` and `x` has no directed path to `y`). -/
def IsNonAncestor {V : Type} (G : DiGraph V) (x y : V) : Prop :=
  x ≠ y ∧ ¬ Reachable G x y

/-- Monotonicity of directed reachability with respect to subgraph inclusion. -/
theorem reachable_mono {V : Type} {G1 G2 : DiGraph V}
    (hSub : IsSubgraph G1 G2) {u v : V} (hReach : Reachable G1 u v) :
    Reachable G2 u v := by
  induction hReach with
  | refl x => exact Reachable.refl x
  | step hEdge _ ih => exact Reachable.step (hSub _ _ hEdge) ih

/-- Supergraph refinement theorem (both non-ancestor expansion and ancestor retention):
    If `G_star ⊆ H2 ⊆ H1`, then:
    (a) Verified non-ancestors grow monotonically (`NonAnc H1 ⊆ NonAnc H2 ⊆ NonAnc G_star`).
    (b) Every true ancestor in `G_star` is retained in `H2` and `H1`. -/
theorem supergraph_refinement_soundness {V : Type} {G_star H2 H1 : DiGraph V}
    (hStar : IsSubgraph G_star H2) (hRefine : IsSubgraph H2 H1) {x y : V} :
    (IsNonAncestor H1 x y → IsNonAncestor H2 x y) ∧
    (IsNonAncestor H2 x y → IsNonAncestor G_star x y) ∧
    (IsCausalAncestor G_star x y → IsCausalAncestor H2 x y ∧ IsCausalAncestor H1 x y) := by
  refine ⟨?_, ?_, ?_⟩
  · intro ⟨hne, hNot1⟩
    exact ⟨hne, fun hR2 => hNot1 (reachable_mono hRefine hR2)⟩
  · intro ⟨hne, hNot2⟩
    exact ⟨hne, fun hRStar => hNot2 (reachable_mono hStar hRStar)⟩
  · intro ⟨hne, hRStar⟩
    have hR2 : Reachable H2 x y := reachable_mono hStar hRStar
    have hR1 : Reachable H1 x y := reachable_mono hRefine hR2
    exact ⟨⟨hne, hR2⟩, ⟨hne, hR1⟩⟩

/-- No descendant of a non-ancestor `d` can reach `y` (graph-surgery isolation lemma). -/
theorem nonAncestor_descendant_isolated {V : Type} {G : DiGraph V} {d w y : V}
    (hProxy : IsNonAncestor G d y) (hDesc : Reachable G d w) :
    ¬ Reachable G w y := by
  intro hwy
  exact hProxy.2 (reachable_trans hDesc hwy)

/-- Operational cost specification for single-lever and bundle actions. -/
structure LeverSpec (V : Type) where
  cost : V → Nat
  modifiable : V → Prop

/-- A single lever is structurally and operationally admissible under budget `B`. -/
def AdmissibleCausalLever {V : Type}
    (G : DiGraph V) (spec : LeverSpec V) (budget : Nat) (y : V) (x : V) : Prop :=
  IsCausalAncestor G x y ∧ spec.modifiable x ∧ spec.cost x ≤ budget

/-- Theorem: The ancestor gate rejects any non-ancestor proxy regardless of how small its cost is. -/
theorem causal_gate_rejects_cheap_proxy {V : Type}
    (G : DiGraph V) (spec : LeverSpec V) (budget : Nat) (y d : V)
    (hProxy : IsNonAncestor G d y) :
    ¬ AdmissibleCausalLever G spec budget y d := by
  intro ⟨⟨_, hReach⟩, _, _⟩
  exact hProxy.2 hReach

/-- Additive cost of a multi-lever intervention bundle represented as a list of levers. -/
def bundleCost {V : Type} (spec : LeverSpec V) : List V → Nat
  | []      => 0
  | x :: xs => spec.cost x + bundleCost spec xs

/-- Dropping a free-rider lever from a feasible ancestor bundle preserves ancestor admissibility,
    preserves threshold feasibility when the reduced bundle passes the threshold test, and
    monotonically reduces bundle cost. -/
theorem pruneStep_preserves_invariants {V : Type}
    (G : DiGraph V) (spec : LeverSpec V) (budget : Nat) (y : V)
    (feasible : List V → Prop)
    (x : V) (rest : List V)
    (hAnc : ∀ v ∈ (x :: rest), IsCausalAncestor G v y ∧ spec.modifiable v)
    (hBudget : bundleCost spec (x :: rest) ≤ budget)
    (hFeasRest : feasible rest) :
    (∀ v ∈ rest, IsCausalAncestor G v y ∧ spec.modifiable v) ∧
    feasible rest ∧
    bundleCost spec rest ≤ bundleCost spec (x :: rest) ∧
    bundleCost spec rest ≤ budget := by
  have hLe : bundleCost spec rest ≤ bundleCost spec (x :: rest) := by
    simp [bundleCost]
  refine ⟨?_, hFeasRest, hLe, Nat.le_trans hLe hBudget⟩
  intro v hv
  exact hAnc v (List.mem_cons_of_mem x hv)

/-- Discrete directional power disutility `c * (delta ^ gamma)` for integer step `delta`. -/
def dirPowerCost (slope delta gamma : Nat) : Nat :=
  slope * (delta ^ gamma)

/-- Sum of directional power disutilities across an active domain bundle `(slope, delta, gamma)`. -/
def domainPowerVarCost : List (Nat × Nat × Nat) → Nat
  | [] => 0
  | (c, d, g) :: rest => dirPowerCost c d g + domainPowerVarCost rest

/-- Sum of squared warped coordinates across a vector of squared norms `zSq_j`. -/
def sumWarpedSq : List Nat → Nat
  | [] => 0
  | zSq :: rest => zSq + sumWarpedSq rest

/-- Inductive correspondence: if each coordinate's squared warped value `zSq_j` equals its
    directional power disutility `c_j * delta_j ^ gamma_j`, then for any nonempty active
    bundle inside shared domain `kappa`, total disutility `kappa + domainPowerVarCost` is
    bounded by `budget` (with `kappa ≤ budget`) iff `sumWarpedSq ≤ budget - kappa`. -/
theorem elasticBall_iff_cost
    (kappa budget : Nat) (hKap : kappa ≤ budget)
    (terms : List (Nat × Nat × Nat)) (zSqs : List Nat)
    (hMatch : zSqs = terms.map (fun t => dirPowerCost t.1 t.2.1 t.2.2)) :
    kappa + domainPowerVarCost terms ≤ budget ↔ sumWarpedSq zSqs ≤ budget - kappa := by
  subst hMatch
  have hEq : sumWarpedSq (terms.map (fun t => dirPowerCost t.1 t.2.1 t.2.2)) = domainPowerVarCost terms := by
    induction terms with
    | nil => rfl
    | cons hd tl ih =>
      simp [domainPowerVarCost, sumWarpedSq, ih]
  rw [hEq]
  omega

/-- Appending any zero-projected non-ancestor coordinate (`zSq = 0`) leaves warped squared radius invariant. -/
theorem nonAncestor_zero_warp_invariant (zSqs : List Nat) :
    sumWarpedSq (0 :: zSqs) = sumWarpedSq zSqs := by
  simp [sumWarpedSq]

/-- Conservative sink-only partial-knowledge graph: every variable not known to be a
    downstream sink (`¬ isSink u ∧ u ≠ y`) is conservatively allowed to point to `y`,
    while verified sinks (`isSink u`) have zero outgoing edges into clinical nodes or `y`. -/
def sinkOnlyGraph {V : Type} (isSink : V → Prop) (y : V) : DiGraph V where
  edge u v := ¬ isSink u ∧ u ≠ y ∧ v = y

/-- Sink-only partial-knowledge soundness: knowing only that `isSink d` has no outgoing
    causal paths to `y` suffices to exclude `d` in both `sinkOnlyGraph` and any compatible
    true graph `G_star`, while retaining every non-sink variable as a candidate ancestor. -/
theorem sink_only_supergraph_gate {V : Type} (isSink : V → Prop) (G_star : DiGraph V) (y : V)
    (hNoSinkOut : ∀ u v : V, G_star.edge u v → ¬ isSink u) :
    (∀ d : V, d ≠ y → isSink d →
      IsNonAncestor (sinkOnlyGraph isSink y) d y ∧ IsNonAncestor G_star d y) ∧
    (∀ x : V, x ≠ y → ¬ isSink x →
      IsCausalAncestor (sinkOnlyGraph isSink y) x y) := by
  refine ⟨?_, ?_⟩
  · intro d hdNe hdSink
    refine ⟨⟨hdNe, ?_⟩, ⟨hdNe, ?_⟩⟩
    · intro hR
      cases hR with
      | refl _ => exact hdNe rfl
      | step hEdge _ => exact hEdge.1 hdSink
    · intro hRStar
      cases hRStar with
      | refl _ => exact hdNe rfl
      | step hEdge _ => exact (hNoSinkOut d _ hEdge) hdSink
  · intro x hxNe hxNotSink
    exact ⟨hxNe, Reachable.step ⟨hxNotSink, hxNe, rfl⟩ (Reachable.refl y)⟩

/-- Sequential two-mediator cascade with internal mediator edge `M1 -> M2` (slope `beta`). -/
def seqMed1 (alpha gamma a w u1 : Int) : Int :=
  alpha * a + gamma * w + u1

def seqMed2 (alpha beta gamma delta a w u1 u2 : Int) : Int :=
  beta * seqMed1 alpha gamma a w u1 + delta * a + u2

/-- Edge-free block-tier Abduct-Act-Predict update predicting `M2` directly from `(A, W)`
    without knowing `M1 -> M2`, `u1`, or `u2`. -/
def tierReducedPredict (pi_a pi_w a_obs a_new w m2_obs : Int) : Int :=
  pi_a * a_new + pi_w * w + (m2_obs - (pi_a * a_obs + pi_w * w))

/-- Block-tier reduced-form invariance: under any intervention `a_obs -> a_new` on upstream
    care levers `A` (holding baseline `W` and exogenous mediator disturbances `u1, u2` fixed),
    the edge-free tier-only prediction on `M2` equals sequential `M1 -> M2` propagation identically. -/
theorem tiered_reduced_form_exact
    (alpha beta gamma delta a_obs a_new w u1 u2 : Int) :
    tierReducedPredict (beta * alpha + delta) (beta * gamma) a_obs a_new w
      (seqMed2 alpha beta gamma delta a_obs w u1 u2) =
    seqMed2 alpha beta gamma delta a_new w u1 u2 := by
  unfold tierReducedPredict seqMed2 seqMed1
  have h1 : (beta * alpha + delta) * a_new = beta * (alpha * a_new) + delta * a_new := by
    rw [Int.add_mul, Int.mul_assoc]
  have h2 : (beta * alpha + delta) * a_obs = beta * (alpha * a_obs) + delta * a_obs := by
    rw [Int.add_mul, Int.mul_assoc]
  have h3 : (beta * gamma) * w = beta * (gamma * w) := by
    rw [Int.mul_assoc]
  have h4 : beta * (alpha * a_obs + gamma * w + u1) =
      beta * (alpha * a_obs) + beta * (gamma * w) + beta * u1 := by
    rw [Int.mul_add, Int.mul_add]
  have h5 : beta * (alpha * a_new + gamma * w + u1) =
      beta * (alpha * a_new) + beta * (gamma * w) + beta * u1 := by
    rw [Int.mul_add, Int.mul_add]
  rw [h1, h2, h3, h4, h5]
  omega

inductive ICUNode where
  | U_sev
  | LabCount
  | Mobility
  | HAPrI
  deriving DecidableEq

open ICUNode

def icuGraph : DiGraph ICUNode where
  edge u v :=
    (u = U_sev ∧ v = LabCount) ∨
    (u = U_sev ∧ v = Mobility) ∨
    (u = U_sev ∧ v = HAPrI) ∨
    (u = Mobility ∧ v = HAPrI)

def icuSpec : LeverSpec ICUNode where
  cost
    | U_sev    => 999
    | LabCount => 1
    | Mobility => 2
    | HAPrI    => 999
  modifiable
    | LabCount => True
    | Mobility => True
    | _        => False

def factualLab (u_sev : Bool) : Nat := if u_sev then 10 else 1
def factualMob (u_sev : Bool) : Nat := if u_sev then 0 else 1
def structHAPrI (u_sev : Bool) (mob : Nat) : Bool := u_sev && (mob == 0)

def obsClassifierFlag (lab mob : Nat) : Bool := decide (lab ≥ 5) && (mob == 0)

def interveneOutcome (u_sev : Bool) (target : ICUNode) (val : Nat) : Bool :=
  match target with
  | LabCount => structHAPrI u_sev (factualMob u_sev)
  | Mobility => structHAPrI u_sev val
  | _        => structHAPrI u_sev (factualMob u_sev)

theorem labCount_not_reachable_hapri : ¬ Reachable icuGraph LabCount HAPrI := by
  intro h
  cases h with
  | step hEdge _ =>
    rcases hEdge with ⟨h1, _⟩ | ⟨h1, _⟩ | ⟨h1, _⟩ | ⟨h1, _⟩ <;> cases h1

theorem icu_goodhart_trap_and_do_resolution :
    obsClassifierFlag (factualLab true) (factualMob true) = true ∧
    structHAPrI true (factualMob true) = true ∧
    icuSpec.cost LabCount < icuSpec.cost Mobility ∧
    obsClassifierFlag 0 (factualMob true) = false ∧
    interveneOutcome true LabCount 0 = true ∧
    ¬ AdmissibleCausalLever icuGraph icuSpec 3 HAPrI LabCount ∧
    AdmissibleCausalLever icuGraph icuSpec 3 HAPrI Mobility ∧
    interveneOutcome true Mobility 1 = false := by
  refine ⟨by decide, by decide, by decide, by decide, by decide, ?_, ?_, by decide⟩
  · apply causal_gate_rejects_cheap_proxy
    exact ⟨by decide, labCount_not_reachable_hapri⟩
  · refine ⟨⟨by decide, ?_⟩, trivial, by decide⟩
    exact Reachable.step (Or.inr (Or.inr (Or.inr ⟨rfl, rfl⟩))) (Reachable.refl HAPrI)

/-!
  Finite counterpart of Theorem 1, item 3 in `theory/FORMAL_ARGUMENTS.md`:
  abduct-act-predict on an additive pathway returns the conditional interventional risk.

    1. Condition (a): in a finite population, if the disturbances of a node sum to zero within
       a stratum of its parents, the stratum total of the node is the stratum size times its
       structural part, so the mean of a nonempty stratum is the structural part
       (`stratum_mean_is_structure`).
    2. Unit level (conditions (a) and (c)): on a pathway of additive structural equations,
       abduction recovers each disturbance, the map from disturbances to pathway values is
       one-to-one, and the state propagated from the abducted disturbances is the true
       counterfactual state (`abduct_propagate`, `propagate_injective`, `aap_state_exact`).
    3. Population level (condition (b)): if the law of the outcome's unobserved input does not
       depend on the lever given the unmoved ancestors and the pathway disturbances, the
       observational risk at the propagated state equals the interventional risk among units
       that share the factual state (`aap_risk_exact`, `aap_risk_exact_additive`). The
       theorems take the mechanisms as supplied and state the equality as cross-multiplied
       counts. It is an equality of risks when the factual stratum and the planned stratum
       are both nonempty (condition (d)).
    4. Three finite witnesses for the remarks that follow the theorem.

  Not covered: continuous variables and densities, whether a fitted regression recovers the
  supplied mechanisms, and consistency of the fitted models (condition (e)).
-/


/-- Number of list members that satisfy `p`. -/
def countIf {α : Type} (p : α → Bool) : List α → Nat
  | [] => 0
  | a :: as => (if p a then 1 else 0) + countIf p as

/-- Sum of `f` over the list members that satisfy `p`. -/
def sumIf {α : Type} (p : α → Bool) (f : α → Int) : List α → Int
  | [] => 0
  | a :: as => (if p a then f a else 0) + sumIf p f as

/-- Each unit is a pair of parent values and a disturbance, and the node's value is its
    structural part `g` at the parent values plus the disturbance. Within the units that share
    parent values `p`, the node's values sum to the stratum size times `g p`, plus the sum of
    the disturbances. -/
theorem stratum_sum_structure {P : Type} [DecidableEq P] (g : P → Int) (p : P)
    (units : List (P × Int)) :
    sumIf (fun u => decide (u.1 = p)) (fun u => g u.1 + u.2) units =
      (countIf (fun u => decide (u.1 = p)) units : Int) * g p +
        sumIf (fun u => decide (u.1 = p)) (fun u => u.2) units := by
  induction units with
  | nil => simp [sumIf, countIf]
  | cons u us ih =>
    by_cases h : u.1 = p
    · simp only [sumIf, countIf, h, decide_true, ite_true]
      rw [ih, Int.natCast_add, Int.add_mul]
      simp only [Int.natCast_one, Int.one_mul]
      omega
    · simp only [sumIf, countIf, h, decide_false]
      rw [ih]
      simp

/-- Condition (a) in its mean form: if the disturbances of the units that share parent values
    `p` sum to zero, the stratum total of the node is the stratum size times its structural
    part. The mean of a nonempty stratum is then `g p`, the value a regression saturated in
    the parents returns. For an empty stratum the identity reads `0 = 0`. -/
theorem stratum_mean_is_structure {P : Type} [DecidableEq P] (g : P → Int) (p : P)
    (units : List (P × Int))
    (hmean : sumIf (fun u => decide (u.1 = p)) (fun u => u.2) units = 0) :
    sumIf (fun u => decide (u.1 = p)) (fun u => g u.1 + u.2) units =
      (countIf (fun u => decide (u.1 = p)) units : Int) * g p := by
  rw [stratum_sum_structure g p units, hmean, Int.add_zero]

/-- Structural parts of the pathway equations in topological order. Each reads the context `c`
    (lever values and the ancestors a plan leaves in place) and the values of the earlier
    pathway nodes, most recent first. -/
abbrev Pathway (C : Type) := List (C → List Int → Int)

/-- Forward solution of the pathway: each node is its structural part plus its disturbance. -/
def propagate {C : Type} (c : C) : Pathway C → List Int → List Int → List Int
  | g :: gs, e :: es, prev => (g c prev + e) :: propagate c gs es ((g c prev + e) :: prev)
  | _, _, _ => []

/-- Abduction: each disturbance is the observed value minus the structural part. -/
def abduct {C : Type} (c : C) : Pathway C → List Int → List Int → List Int
  | g :: gs, x :: xs, prev => (x - g c prev) :: abduct c gs xs (x :: prev)
  | _, _, _ => []

/-- Abduction recovers the disturbances that generated the observed pathway values. -/
theorem abduct_propagate {C : Type} (c : C) (gs : Pathway C) :
    ∀ (es prev : List Int), es.length = gs.length →
      abduct c gs (propagate c gs es prev) prev = es := by
  induction gs with
  | nil =>
    intro es prev h
    cases es with
    | nil => rfl
    | cons e es => simp at h
  | cons g gs ih =>
    intro es prev h
    cases es with
    | nil => simp at h
    | cons e es =>
      have hlen : es.length = gs.length := by simpa using h
      simp only [propagate, abduct]
      rw [ih es ((g c prev + e) :: prev) hlen]
      congr 1
      omega

/-- Propagating the abducted disturbances under the factual context returns the observed values. -/
theorem propagate_abduct {C : Type} (c : C) (gs : Pathway C) :
    ∀ (xs prev : List Int), xs.length = gs.length →
      propagate c gs (abduct c gs xs prev) prev = xs := by
  induction gs with
  | nil =>
    intro xs prev h
    cases xs with
    | nil => rfl
    | cons x xs => simp at h
  | cons g gs ih =>
    intro xs prev h
    cases xs with
    | nil => simp at h
    | cons x xs =>
      have hlen : xs.length = gs.length := by simpa using h
      have hx : g c prev + (x - g c prev) = x := by omega
      simp only [abduct, propagate, hx]
      rw [ih xs (x :: prev) hlen]

/-- Given the context, distinct disturbance vectors give distinct pathway values. -/
theorem propagate_injective {C : Type} (c : C) (gs : Pathway C) (es es' : List Int)
    (h : es.length = gs.length) (h' : es'.length = gs.length)
    (heq : propagate c gs es [] = propagate c gs es' []) : es = es' := by
  have hab := congrArg (fun xs => abduct c gs xs []) heq
  simp only [abduct_propagate c gs es [] h, abduct_propagate c gs es' [] h'] at hab
  exact hab

/-- Unit-level exactness of abduct-act-predict. `c` is the factual context and `c'` the context
    under the plan. The state propagated under `c'` from the abducted disturbances equals the
    state the structural equations produce under `c'` with the unit's own disturbances. -/
theorem aap_state_exact {C : Type} (c c' : C) (gs : Pathway C) (es : List Int)
    (h : es.length = gs.length) :
    propagate c' gs (abduct c gs (propagate c gs es []) []) [] = propagate c' gs es [] := by
  rw [abduct_propagate c gs es [] h]

/-- One unit of a finite population: the ancestors a plan leaves in place (`n`), the lever
    values (`s`), the pathway disturbances (`e`), and the outcome's unobserved input (`y`). -/
structure PopUnit (N S E EY : Type) where
  n : N
  s : S
  e : E
  y : EY

section Risk

variable {N S E EY XR : Type}

/-- Units with unmoved ancestors `n`, lever `s` and pathway disturbances `e` whose outcome
    input lies in the event `φ`. -/
def stratumCount [DecidableEq N] [DecidableEq S] [DecidableEq E]
    (pop : List (PopUnit N S E EY)) (n : N) (s : S) (e : E) (φ : EY → Bool) : Nat :=
  countIf (fun u => decide (u.n = n ∧ u.s = s ∧ u.e = e) && φ u.y) pop

/-- Condition (b): given the unmoved ancestors and the pathway disturbances, the law of the
    outcome's unobserved input is the same at every lever value. Written with counts and
    cross-multiplied, so that no division is needed. -/
def OutcomeInputIndepOfLever [DecidableEq N] [DecidableEq S] [DecidableEq E]
    (pop : List (PopUnit N S E EY)) : Prop :=
  ∀ (n : N) (e : E) (s s' : S) (φ : EY → Bool),
    stratumCount pop n s' e φ * stratumCount pop n s e (fun _ => true) =
    stratumCount pop n s e φ * stratumCount pop n s' e (fun _ => true)

/-- Units observed with unmoved ancestors `n`, lever `s` and pathway values `r`. -/
def obsAll [DecidableEq N] [DecidableEq S] [DecidableEq XR]
    (xr : N → S → E → XR) (pop : List (PopUnit N S E EY)) (n : N) (s : S) (r : XR) : Nat :=
  countIf (fun u => decide (u.n = n ∧ u.s = s ∧ xr u.n u.s u.e = r)) pop

/-- Units observed with `(n, s, r)` and outcome 1. `obsPos / obsAll` is the observational risk
    `P(Y = 1 | X_N = n, X_S = s, X_R = r)`. -/
def obsPos [DecidableEq N] [DecidableEq S] [DecidableEq XR]
    (xr : N → S → E → XR) (gY : N → S → XR → EY → Bool)
    (pop : List (PopUnit N S E EY)) (n : N) (s : S) (r : XR) : Nat :=
  countIf (fun u => decide (u.n = n ∧ u.s = s ∧ xr u.n u.s u.e = r) &&
    gY u.n u.s (xr u.n u.s u.e) u.y) pop

/-- Units observed with `(n, s, r)` whose outcome would be 1 under `do(X_S = s')`, each keeping
    its own disturbances and outcome input (condition (c)). `cfPos / obsAll` is the conditional
    interventional risk `P(Y^{do(X_S = s')} = 1 | X_N = n, X_S = s, X_R = r)`. -/
def cfPos [DecidableEq N] [DecidableEq S] [DecidableEq XR]
    (xr : N → S → E → XR) (gY : N → S → XR → EY → Bool)
    (pop : List (PopUnit N S E EY)) (n : N) (s : S) (r : XR) (s' : S) : Nat :=
  countIf (fun u => decide (u.n = n ∧ u.s = s ∧ xr u.n u.s u.e = r) &&
    gY u.n s' (xr u.n s' u.e) u.y) pop

/-- When pathway values determine the disturbances, the event "pathway values equal those of
    disturbance `e₀`" is the event "disturbances equal `e₀`". -/
theorem stratum_iff (xr : N → S → E → XR)
    (hinj : ∀ n s e e', xr n s e = xr n s e' → e = e')
    (u : PopUnit N S E EY) (n : N) (t : S) (e₀ : E) :
    (u.n = n ∧ u.s = t ∧ xr u.n u.s u.e = xr n t e₀) ↔ (u.n = n ∧ u.s = t ∧ u.e = e₀) := by
  constructor
  · intro ⟨hn, hs, hx⟩
    rw [hn, hs] at hx
    exact ⟨hn, hs, hinj n t _ _ hx⟩
  · intro ⟨hn, hs, he⟩
    refine ⟨hn, hs, ?_⟩
    rw [hn, hs, he]

/-- Population-level exactness of abduct-act-predict (Theorem 1, item 3, finite form).
    Take a unit with unmoved ancestors `n`, lever `s` and disturbances `e₀`, and a plan that sets
    the lever to `s'`. If pathway values determine the disturbances and condition (b) holds, the
    observational risk at the propagated state `(n, s', xr n s' e₀)` equals the interventional
    risk among the units that share the factual state `(n, s, xr n s e₀)`. The equality of the
    two ratios is stated cross-multiplied, so it is an equality of risks when both strata are
    nonempty. When no unit is observed at the propagated state (condition (d) fails) or at
    the factual state, both sides are zero. -/
theorem aap_risk_exact [DecidableEq N] [DecidableEq S] [DecidableEq E] [DecidableEq XR]
    (xr : N → S → E → XR) (gY : N → S → XR → EY → Bool)
    (pop : List (PopUnit N S E EY))
    (hinj : ∀ n s e e', xr n s e = xr n s e' → e = e')
    (hci : OutcomeInputIndepOfLever pop)
    (n : N) (s s' : S) (e₀ : E) :
    obsPos xr gY pop n s' (xr n s' e₀) * obsAll xr pop n s (xr n s e₀) =
    cfPos xr gY pop n s (xr n s e₀) s' * obsAll xr pop n s' (xr n s' e₀) := by
  have hAll : ∀ t : S, obsAll xr pop n t (xr n t e₀) = stratumCount pop n t e₀ (fun _ => true) := by
    intro t
    unfold obsAll stratumCount
    congr 1
    funext u
    simp only [Bool.and_true]
    exact decide_eq_decide.mpr (stratum_iff xr hinj u n t e₀)
  have hPos : obsPos xr gY pop n s' (xr n s' e₀) =
      stratumCount pop n s' e₀ (fun y => gY n s' (xr n s' e₀) y) := by
    unfold obsPos stratumCount
    congr 1
    funext u
    by_cases hB : u.n = n ∧ u.s = s' ∧ u.e = e₀
    · have hA := (stratum_iff xr hinj u n s' e₀).mpr hB
      have hn := hB.1
      have hs := hB.2.1
      have he := hB.2.2
      rw [decide_eq_true hA, decide_eq_true hB, Bool.true_and, Bool.true_and, hn, hs, he]
    · have hA : ¬ (u.n = n ∧ u.s = s' ∧ xr u.n u.s u.e = xr n s' e₀) :=
        fun h => hB ((stratum_iff xr hinj u n s' e₀).mp h)
      rw [decide_eq_false hA, decide_eq_false hB, Bool.false_and, Bool.false_and]
  have hCf : cfPos xr gY pop n s (xr n s e₀) s' =
      stratumCount pop n s e₀ (fun y => gY n s' (xr n s' e₀) y) := by
    unfold cfPos stratumCount
    congr 1
    funext u
    by_cases hB : u.n = n ∧ u.s = s ∧ u.e = e₀
    · have hA := (stratum_iff xr hinj u n s e₀).mpr hB
      have hn := hB.1
      have he := hB.2.2
      rw [decide_eq_true hA, decide_eq_true hB, Bool.true_and, Bool.true_and, hn, he]
    · have hA : ¬ (u.n = n ∧ u.s = s ∧ xr u.n u.s u.e = xr n s e₀) :=
        fun h => hB ((stratum_iff xr hinj u n s e₀).mp h)
      rw [decide_eq_false hA, decide_eq_false hB, Bool.false_and, Bool.false_and]
  rw [hPos, hCf, hAll s, hAll s']
  exact hci n e₀ s s' (fun y => gY n s' (xr n s' e₀) y)

end Risk

/-- Disturbance vectors of the right length for a pathway. -/
abbrev Disturbances {C : Type} (gs : Pathway C) := { es : List Int // es.length = gs.length }

/-- Pathway values of a unit with unmoved ancestors `n`, lever `s` and disturbances `e`. -/
def pathState {N S : Type} (gs : Pathway (N × S)) (n : N) (s : S) (e : Disturbances gs) : List Int :=
  propagate (n, s) gs e.val []

/-- Theorem 1, item 3 for an additive pathway in a finite population, in observable terms.
    `r` is the unit's observed pathway state. `r'` is what abduct-act-predict computes from
    `r`: abduct under the factual lever `s`, propagate under the planned lever `s'`. Under
    condition (b), the observational risk at `(n, s', r')` equals the interventional risk
    among the units observed at `(n, s, r)`. The equality is stated cross-multiplied, so it
    is an equality of risks when both strata are nonempty. -/
theorem aap_risk_exact_additive {N S EY : Type} [DecidableEq N] [DecidableEq S]
    (gs : Pathway (N × S)) (gY : N → S → List Int → EY → Bool)
    (pop : List (PopUnit N S (Disturbances gs) EY))
    (hci : OutcomeInputIndepOfLever pop)
    (n : N) (s s' : S) (e₀ : Disturbances gs)
    (r r' : List Int)
    (hr : r = pathState gs n s e₀)
    (hr' : r' = propagate (n, s') gs (abduct (n, s) gs r []) []) :
    obsPos (pathState gs) gY pop n s' r' * obsAll (pathState gs) pop n s r =
    cfPos (pathState gs) gY pop n s r s' * obsAll (pathState gs) pop n s' r' := by
  have hstate : r' = pathState gs n s' e₀ := by
    rw [hr', hr]
    exact aap_state_exact (n, s) (n, s') gs e₀.val e₀.property
  rw [hstate, hr]
  exact aap_risk_exact (pathState gs) gY pop
    (fun n s e e' h => Subtype.ext (propagate_injective (n, s) gs e.val e'.val e.property e'.property h))
    hci n s s' e₀

/-! ### Witness 1. A hidden cause shared by a mediator and the outcome does not break exactness.

Graph `A → M → Y` with hidden `U → M` and `U → Y`, and `U` independent of the lever `A`.
`M = A + U + ε`, so the disturbance of `M` is `e = U + ε`. `Y = 1` exactly when `M < 1 + U`.
The stored disturbance has mean 1 at each lever value. The literal form of condition (a) takes
the structural part `A + 1` and the residual `e - 1`, which gives the same counts.
Injectivity is the only requirement the risk theorem places on the mediator map.
The population crosses `A ∈ {0, 1}` with `(U, ε) ∈ {0, 1}²`. The outcome input stored with
each unit is `U`. -/

def sharedPop : List (PopUnit Unit Bool (Fin 3) Bool) :=
  [⟨(), false, 0, false⟩, ⟨(), false, 1, false⟩, ⟨(), false, 1, true⟩, ⟨(), false, 2, true⟩,
   ⟨(), true, 0, false⟩, ⟨(), true, 1, false⟩, ⟨(), true, 1, true⟩, ⟨(), true, 2, true⟩]

def sharedM (_ : Unit) (a : Bool) (e : Fin 3) : Nat := a.toNat + e.val

def sharedY (_ : Unit) (_ : Bool) (m : Nat) (u : Bool) : Bool := decide (m < 1 + u.toNat)

theorem sharedM_injective (n : Unit) (a : Bool) (e e' : Fin 3)
    (h : sharedM n a e = sharedM n a e') : e = e' := by
  unfold sharedM at h
  exact Fin.ext (by omega)

/-- Condition (b) holds in this population: given the disturbance of `M`, the law of `U` is the
    same at both lever values. -/
theorem sharedPop_indep : OutcomeInputIndepOfLever sharedPop := by
  intro n e s s' φ
  obtain ⟨a, b, rfl⟩ : ∃ a b : Bool, φ = fun y => if y then a else b :=
    ⟨φ true, φ false, by funext y; cases y <;> rfl⟩
  cases n
  revert e s s' a b
  decide

/-- The general theorem applies: for every lever value, plan and disturbance, the risk read at
    the propagated state equals the interventional risk of the units that share the factual
    state. -/
theorem shared_hidden_cause_exact (a a' : Bool) (e₀ : Fin 3) :
    obsPos sharedM sharedY sharedPop () a' (sharedM () a' e₀) *
      obsAll sharedM sharedPop () a (sharedM () a e₀) =
    cfPos sharedM sharedY sharedPop () a (sharedM () a e₀) a' *
      obsAll sharedM sharedPop () a' (sharedM () a' e₀) :=
  aap_risk_exact sharedM sharedY sharedPop sharedM_injective sharedPop_indep () a a' e₀

/-- The statement is not empty here. `U` moves with the disturbance of `M`: no unit with
    `e = 0` has `U = 1` and every unit with `e = 2` does. Of the two units observed at
    `A = 0, M = 1`, one has `Y = 1`, and under `do(A = 1)` neither does. Two units are observed
    at the propagated state `A = 1, M = 2`, and neither has `Y = 1`. -/
theorem shared_hidden_cause_counts :
    stratumCount sharedPop () false 0 (fun u => u) = 0 ∧
    stratumCount sharedPop () false 2 (fun u => u) = 1 ∧
    obsAll sharedM sharedPop () false 1 = 2 ∧
    obsPos sharedM sharedY sharedPop () false 1 = 1 ∧
    cfPos sharedM sharedY sharedPop () false 1 true = 0 ∧
    obsAll sharedM sharedPop () true 2 = 2 ∧
    obsPos sharedM sharedY sharedPop () true 2 = 0 := by
  decide

/-! ### Witness 2. A lever with no hidden cause can still be propagated too far.

Graph `A → M1 → M2 → Y` with hidden `U → M1` and `U → M2`. `M1 = 2A + 2U` and
`M2 = M1 + 2U`. The population crosses `A ∈ {0, 1}` with `U ∈ {0, 1}`. The fitted equations are
the population means of each mediator given its observed parent. -/

def chainPop : List (Int × Int) := [(0, 0), (0, 1), (1, 0), (1, 1)]

def chainM1 (a u : Int) : Int := 2 * a + 2 * u

def chainM2 (m1 u : Int) : Int := m1 + 2 * u

/-- Mean of `M1` given `A = a`. -/
def chainFitM1 (a : Int) : Int := 2 * a + 1

/-- Mean of `M2` given `M1 = m1` on the support `{0, 2, 4}`. -/
def chainFitM2 (m1 : Int) : Int := if m1 = 0 then 0 else if m1 = 2 then 3 else 6

/-- The fitted equations are the population regressions on the observed parent (residuals sum
    to zero in every stratum). The fitted step of `M2` per two units of `M1` is 3 against a
    structural step of 2. For the unit `(A, U) = (0, 0)` under `do(A = 1)`, abduct-act-predict
    gets `M1` right and puts `M2` at 3, where the true counterfactual value is 2. -/
theorem two_mediator_chain_overshoots :
    (∀ a ∈ [0, 1], sumIf (fun p => decide (p.1 = a))
        (fun p => chainM1 p.1 p.2 - chainFitM1 a) chainPop = 0) ∧
    (∀ m ∈ [0, 2, 4], sumIf (fun p => decide (chainM1 p.1 p.2 = m))
        (fun p => chainM2 (chainM1 p.1 p.2) p.2 - chainFitM2 m) chainPop = 0) ∧
    chainFitM2 2 - chainFitM2 0 = 3 ∧
    chainM2 2 0 - chainM2 0 0 = 2 ∧
    chainFitM1 1 + (chainM1 0 0 - chainFitM1 0) = chainM1 1 0 ∧
    chainFitM2 (chainM1 1 0) + (chainM2 (chainM1 0 0) 0 - chainFitM2 (chainM1 0 0)) = 3 ∧
    chainM2 (chainM1 1 0) 0 = 2 := by
  decide

/-! ### Witness 3. A hidden cause of the lever and the outcome breaks condition (b).

Graph `U → A`, `U → Y`, `A → Y`, with no pathway nodes. `Y = 1` exactly when `A = 0` or `U = 1`,
so `A` is a cause of `Y`. Of the four units at `A = 0`, three have `U = 1`. Of the four units
at `A = 1`, one has `U = 1`. -/

def confoundedPop : List (PopUnit Unit Nat Unit Nat) :=
  [⟨(), 0, (), 1⟩, ⟨(), 0, (), 1⟩, ⟨(), 0, (), 1⟩, ⟨(), 0, (), 0⟩,
   ⟨(), 1, (), 1⟩, ⟨(), 1, (), 0⟩, ⟨(), 1, (), 0⟩, ⟨(), 1, (), 0⟩]

def confoundedR (_ : Unit) (_ : Nat) (_ : Unit) : Unit := ()

def confoundedY (_ : Unit) (a : Nat) (_ : Unit) (u : Nat) : Bool := decide (a = 0 ∨ u = 1)

/-- Condition (b) fails, and for the units at `A = 0` under `do(A = 1)` the risk read at the new
    state is 1 in 4 while the interventional risk is 3 in 4. -/
theorem confounded_lever_breaks_exactness :
    ¬ OutcomeInputIndepOfLever confoundedPop ∧
    obsPos confoundedR confoundedY confoundedPop () 1 () = 1 ∧
    obsAll confoundedR confoundedPop () 1 () = 4 ∧
    cfPos confoundedR confoundedY confoundedPop () 0 () 1 = 3 ∧
    obsAll confoundedR confoundedPop () 0 () = 4 := by
  refine ⟨?_, by decide, by decide, by decide, by decide⟩
  intro h
  have h1 := h () () 0 1 (fun u => decide (u = 1))
  revert h1
  decide

end CapreFormal
