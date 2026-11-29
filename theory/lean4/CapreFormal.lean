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

end CapreFormal
