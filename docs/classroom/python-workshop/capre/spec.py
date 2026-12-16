"""Core data contracts for CAPRE (Causal Price-Elastic Recourse): DAG specifications,
directional convex action pricing, elastic coordinate warping, and recourse outputs."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import permutations
import json
import math
import re
import warnings
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union
import pandas as pd

FrozenSetStr = frozenset


@dataclass(frozen=True)
class DAGSpec:
    """Directed acyclic graph over observed and optional latent variables."""

    nodes: Tuple[str, ...]
    edges: Tuple[Tuple[str, str], ...]
    latent_nodes: FrozenSetStr = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        node_set = set(self.nodes)
        for u, v in self.edges:
            if u not in node_set or v not in node_set:
                raise ValueError(f"Edge ({u!r}, {v!r}) references node outside DAGSpec.nodes.")
            if u == v:
                raise ValueError(f"Self-loop on {u!r} is not allowed in DAGSpec.")
        _ = self.topological_order()

    @classmethod
    def from_edges(
        cls,
        edges: Iterable[Tuple[str, str]],
        nodes: Optional[Iterable[str]] = None,
        latent_nodes: Optional[Iterable[str]] = None,
    ) -> "DAGSpec":
        cleaned_edges: List[Tuple[str, str]] = []
        for u, v in edges:
            if u is None or v is None:
                raise ValueError("DAGSpec edge endpoints must not be None.")
            su, sv = str(u).strip(), str(v).strip()
            if not su or not sv:
                raise ValueError(f"DAGSpec edge endpoints must be non-empty strings; got ({u!r}, {v!r}).")
            cleaned_edges.append((su, sv))
        edge_list = tuple(dict.fromkeys(cleaned_edges))
        node_set: Set[str] = {str(n).strip() for n in (nodes or ()) if n is not None and str(n).strip()}
        for u, v in edge_list:
            node_set.add(u)
            node_set.add(v)
        latents = frozenset(str(n).strip() for n in (latent_nodes or ()) if n is not None and str(n).strip())
        node_set |= set(latents)
        return cls(nodes=tuple(sorted(node_set)), edges=edge_list, latent_nodes=latents)

    @classmethod
    def from_dagitty(cls, text: str) -> "DAGSpec":
        if not isinstance(text, str):
            raise ValueError("Expected a DAGitty string in DAGSpec.from_dagitty.")
        uncommented = "\n".join(
            ln for ln in text.splitlines() if not ln.strip().startswith(("#", "//"))
        ).strip()
        if re.match(r"^(pdag|mag|pag|digraph)\b", uncommented, flags=re.IGNORECASE):
            raise ValueError("Only 'dag { ... }' specifications are supported in DAGSpec.from_dagitty.")
        body = re.sub(r"^\s*dag\s*\{|\}\s*$", "", uncommented, flags=re.IGNORECASE | re.DOTALL)

        # Double-quoted node names may hold spaces and punctuation. Swap each one,
        # outside attribute brackets, for a placeholder token until parsing is done.
        q_prefix = "__Q"
        while q_prefix in body:
            q_prefix += "_"
        q_names: List[str] = []

        def _swap(m: "re.Match[str]") -> str:
            found = m.group(0)
            if found.startswith('"'):
                q_names.append(found[1:-1].strip())
                return f"{q_prefix}{len(q_names)}__"
            return re.sub(r"[;\n]", " ", found)

        body = re.sub(r'\[[^\]]*\]|"[^"]*"', _swap, body)
        if '"' in re.sub(r"\[[^\]]*\]", "", body):
            raise ValueError("Unbalanced double quote in DAGSpec.from_dagitty.")
        q_tokens = [f"{q_prefix}{i + 1}__" for i in range(len(q_names))]

        def _show(x: str) -> str:
            for tok, nm in zip(q_tokens, q_names):
                x = x.replace(tok, f'"{nm}"')
            return x.strip()

        def _node_name(x: str, raw: str) -> str:
            if x in q_tokens:
                nm = q_names[q_tokens.index(x)]
                if not nm:
                    raise ValueError(f"Empty quoted node name in DAGitty line: {_show(raw)}")
                return nm
            if (
                q_prefix in x
                or re.search(r"[<>=@'()|,:]", x)
                or x.startswith("-")
                or x.endswith("-")
                or any(glyph in x for glyph in "←→↔")
            ):
                raise ValueError(
                    f"Unrecognized node name {_show(x)!r} in DAGitty line: {_show(raw)}. "
                    "Check the arrow spelling, or wrap an unusual name in double quotes."
                )
            return x

        if "{" in body or "}" in body:
            raise ValueError(
                "Grouped brace syntax '{a b} -> c' is not supported; expand edges explicitly."
            )
        edges: List[Tuple[str, str]] = []
        nodes: Set[str] = set()
        latents: Set[str] = set()

        for raw_line in re.split(r"[;\n]+", body):
            line = raw_line.strip()
            if not line or line.startswith("#") or line.startswith("//"):
                continue
            if re.match(r"^bb\s*=", line, flags=re.IGNORECASE):
                continue

            for m in re.finditer(r"([^\s\[\]]+)\s*\[([^\]]*)\]", line):
                attrs = re.sub(r'"[^"]*"', " ", m.group(2))
                if re.search(r"\blatent\b", attrs, flags=re.IGNORECASE):
                    latents.add(_node_name(m.group(1), raw_line))

            clean = re.sub(r"\[[^\]]*\]", " ", line).strip()
            if not clean:
                continue
            if re.search(r"(?<!<)--(?!>)", clean):
                raise ValueError(
                    f"Undirected '--' edges are not supported in DAGSpec.from_dagitty: {_show(raw_line)}"
                )

            tokens = re.split(r"\s*(<->|->|<-)\s*", clean)
            if len(tokens) == 1:
                words = clean.split()
                if len(words) > 1:
                    raise ValueError(
                        f"Unrecognized DAGitty statement: {_show(raw_line)}. "
                        "Write one node per line, or join nodes with '->', '<-' or '<->'."
                    )
                tok = words[0]
                if "=" in tok:
                    value = tok.split("=", 1)[1]
                    if not re.match(r"^[A-Za-z][A-Za-z0-9_.]*=", tok) or not (
                        value in q_tokens or re.fullmatch(r"[A-Za-z0-9_.,+-]*", value)
                    ):
                        raise ValueError(f"Unrecognized DAGitty statement: {_show(raw_line)}")
                    continue
                nodes.add(_node_name(tok, raw_line))
                continue

            operands = [t.strip() for t in tokens[0::2]]
            ops = tokens[1::2]
            if any(not opnd or len(opnd.split()) != 1 for opnd in operands):
                raise ValueError(f"Malformed or ambiguous DAGitty edge line: {_show(raw_line)}")
            operands = [_node_name(opnd, raw_line) for opnd in operands]

            for idx, op in enumerate(ops):
                lhs, rhs = operands[idx], operands[idx + 1]
                if op == "->":
                    edges.append((lhs, rhs))
                elif op == "<-":
                    edges.append((rhs, lhs))
                elif op == "<->":
                    a, b = sorted((lhs, rhs))
                    u_name = f"_U_{a}_{b}"
                    latents.add(u_name)
                    edges.append((u_name, lhs))
                    edges.append((u_name, rhs))

        if not edges and not nodes and not latents:
            warnings.warn(
                "No nodes or edges were found in the DAGitty text. Returning an empty graph.",
                stacklevel=2,
            )
        return cls.from_edges(edges=edges, nodes=nodes, latent_nodes=latents)

    @classmethod
    def from_tiers(
        cls,
        outcome: str,
        *,
        sinks: Optional[Iterable[str]] = None,
        features: Optional[Iterable[str]] = None,
        baseline: Optional[Iterable[str]] = None,
        levers: Optional[Iterable[str]] = None,
        mediators: Optional[Iterable[str]] = None,
        latent_severity: bool = False,
    ) -> "DAGSpec":
        """Construct a conservative partial-knowledge DAG from coarse role tiers without full internal wiring.

        Supports two partial-knowledge regimes that avoid circular full-DAG assumptions:
          1. Sink-only exclusion: supply `outcome`, `features`, and `sinks` (variables known to be
             downstream of illness/recording, such as blood-draw tallies). All other features are
             retained as conservative candidate ancestors without assuming internal edges.
          2. Block-tier ordering: partition observed features into `baseline` (W), actionable `levers` (A),
             endogenous `mediators` (M, with zero internal M -> M edges required by reduced-form invariance),
             and downstream `sinks` (D).
        """
        if not isinstance(outcome, str) or not outcome.strip():
            raise ValueError("outcome must be a non-empty string in DAGSpec.from_tiers.")
        out_node = outcome.strip()

        def _clean_tier(items: Optional[Iterable[str]], label: str) -> List[str]:
            res: List[str] = []
            for raw in items or ():
                if raw is None or not str(raw).strip():
                    raise ValueError(f"Empty or None node name in {label}.")
                nm = str(raw).strip()
                if nm not in res:
                    res.append(nm)
            return res

        sink_list = _clean_tier(sinks, "sinks")
        base_list = _clean_tier(baseline, "baseline")
        lever_list = _clean_tier(levers, "levers")
        med_list = _clean_tier(mediators, "mediators")
        feat_list = _clean_tier(features, "features")

        named_tiers = [("outcome", [out_node]), ("sinks", sink_list), ("baseline", base_list), ("levers", lever_list), ("mediators", med_list)]
        seen_owner: Dict[str, str] = {}
        for t_name, t_nodes in named_tiers:
            for nm in t_nodes:
                if nm in seen_owner:
                    raise ValueError(f"Node {nm!r} appears in both {seen_owner[nm]!r} and {t_name!r} in DAGSpec.from_tiers.")
                seen_owner[nm] = t_name

        for nm in feat_list:
            if nm not in seen_owner:
                lever_list.append(nm)
                seen_owner[nm] = "levers"

        if not (sink_list or base_list or lever_list or med_list):
            raise ValueError("DAGSpec.from_tiers requires at least one feature across sinks, baseline, levers, or mediators.")

        edges: List[Tuple[str, str]] = []
        nodes: Set[str] = {out_node, *sink_list, *base_list, *lever_list, *med_list}
        latents: Set[str] = set()

        for u in [*base_list, *lever_list]:
            for m in med_list:
                edges.append((u, m))
            edges.append((u, out_node))
        for m in med_list:
            edges.append((m, out_node))

        if latent_severity:
            u_lat = "U_severity" if "U_severity" not in nodes else "_U_tier_severity"
            latents.add(u_lat)
            nodes.add(u_lat)
            for target in [*lever_list, *med_list, *sink_list, out_node]:
                edges.append((u_lat, target))

        return cls.from_edges(edges=edges, nodes=nodes, latent_nodes=latents)

    @classmethod
    def from_daglettes(
        cls,
        outcome: str,
        features: Iterable[str],
        daglettes: Union["DAGSpec", str, Iterable[Union["DAGSpec", str]]] = (),
        *,
        no_effect: Optional[Iterable[Tuple[str, str]]] = None,
        roles: Optional["DAGSpec"] = None,
    ) -> "DAGSpec":
        """Join several DAGlettes (subgraphs an analyst will defend) and leave the rest open.

        `features` lists every observed variable, including every column the risk model uses. A feature
        keeps an arrow to `outcome` unless the claims rule it out, so silence is not read as absence.

        `daglettes` holds `DAGSpec` objects or DAGitty text such as ``"turning -> tissue"``. Their arrows
        are claims. `no_effect` holds ``(a, b)`` pairs: `a` does not affect `b`, directly or through other
        variables. `roles` is an optional graph from `from_tiers`. Its arrows are possible, not claimed,
        so `no_effect` can remove them. Its sinks are claims.

        What follows from the claims is applied too. If `a` causes `c` and `a` does not affect `outcome`,
        `c` does not affect `outcome` either. If the levers affect one mediator and not another, an arrow
        between the two can only run from the second to the first, and that arrow is left open. Claims that
        contradict each other raise an error, because they belong in rival graphs (see
        `capre_graph_sensitivity`).

        No other arrow between features is added, because its direction is unknown: an action is carried
        through to another feature only along arrows in `daglettes` or `roles`. Unmeasured common causes
        are not added either. Name them as latent nodes.
        """
        if isinstance(features, str):
            raise ValueError("features must be a list of names in DAGSpec.from_daglettes, not a single string.")
        unplaced = cls.from_tiers(outcome, features=features)
        out_node = outcome.strip()

        pieces = [daglettes] if isinstance(daglettes, (DAGSpec, str)) else list(daglettes)
        pieces = [cls.from_dagitty(p) if isinstance(p, str) else p for p in pieces]
        graphs = pieces if roles is None else [*pieces, roles]
        if not all(isinstance(g, DAGSpec) for g in graphs):
            raise ValueError("Supply each DAGlette as a DAGSpec or DAGitty text, and roles as a DAGSpec.")

        latents: Set[str] = set().union(*(g.latent_nodes for g in graphs))
        observed: Set[str] = set().union(*(set(g.nodes) - g.latent_nodes for g in graphs))
        mixed = sorted(latents & (observed | set(unplaced.nodes)))
        if mixed:
            raise ValueError(f"Marked latent in one place and observed in another: {', '.join(mixed)}.")
        unknown = sorted(observed - set(unplaced.nodes))
        if unknown:
            raise ValueError(
                f"Not listed in features: {', '.join(unknown)}. Check the spelling, or mark an unmeasured variable as latent."
            )

        try:
            stated = cls.from_edges([e for p in pieces for e in p.edges], nodes=unplaced.nodes, latent_nodes=latents)
        except ValueError as err:
            raise ValueError(
                "The DAGlettes contradict each other: joined, their arrows form a cycle. "
                "Compare them as rival graphs with capre_graph_sensitivity."
            ) from err
        up, down = stated._steps()

        claims = [(str(a).strip(), str(b).strip()) for a, b in no_effect or ()]
        unknown = sorted({n for pair in claims for n in pair} - set(stated.nodes))
        if unknown:
            raise ValueError(f"Unknown name in no_effect: {', '.join(unknown)}.")
        if roles is not None:
            claims += [(s, out_node) for s in sorted(roles.non_ancestors(out_node))]
        closed: Set[Tuple[str, str]] = set()
        for a, b in claims:
            below = cls._reach(down, [a])
            if b in below:
                raise ValueError(
                    f"{a!r} is said not to affect {b!r}, but the DAGlettes give it a path there. "
                    "If that path came from DAGSpec.from_tiers, supply that graph as roles."
                )
            closed |= {(u, v) for u in below for v in cls._reach(up, [b])}

        placed = set() if roles is None else set(roles.nodes)
        after_outcome = cls._reach(down, [out_node])
        possible = [] if roles is None else list(roles.edges)
        possible += [(u, v) for u, v in unplaced.edges if u not in placed and u not in after_outcome]
        try:
            joined = cls.from_edges(
                [*stated.edges, *(e for e in possible if e not in closed)], nodes=stated.nodes, latent_nodes=latents
            )
        except ValueError as err:
            raise ValueError("The DAGlettes contradict roles: joined, their arrows form a cycle.") from err

        for a, b in claims:
            between = joined.descendants(a) & joined.ancestors(b)
            if between:
                raise ValueError(
                    f"{a!r} is said not to affect {b!r}, but roles leave a path through {', '.join(sorted(between))}. "
                    "Say in no_effect which step is missing."
                )

        # Arrows among mediators do not matter while the same features enter each one. When an exclusion
        # separates two mediators they do, so draw the one direction that is still possible.
        def ruled_out(u: str, v: str) -> bool:
            above, below = cls._reach(up, [u]), cls._reach(down, [v])
            return any(a in above and b in below for a, b in claims)

        mediators = [] if roles is None else [n for n in roles.nodes if n != out_node and roles.parents(n, observed_only=True)]
        for u, v in permutations(mediators, 2):
            up, down = joined._steps()
            linked = v in cls._reach(down, [u]) or u in cls._reach(down, [v])
            if not linked and ruled_out(v, u) and not ruled_out(u, v):
                joined = cls.from_edges([*joined.edges, (u, v)], nodes=joined.nodes, latent_nodes=latents)
        return joined

    def _require_node(self, node: str) -> None:
        if node not in self.nodes:
            raise ValueError(f"Node {node!r} is not present in DAGSpec.nodes.")

    def parents(self, node: str, observed_only: bool = False) -> List[str]:
        self._require_node(node)
        ps = [u for u, v in self.edges if v == node]
        if observed_only:
            ps = [u for u in ps if u not in self.latent_nodes]
        return sorted(set(ps))

    def children(self, node: str, observed_only: bool = False) -> List[str]:
        self._require_node(node)
        cs = [v for u, v in self.edges if u == node]
        if observed_only:
            cs = [v for v in cs if v not in self.latent_nodes]
        return sorted(set(cs))

    def ancestors(self, node: str, observed_only: bool = False) -> Set[str]:
        self._require_node(node)
        visited: Set[str] = set()
        stack = list(self.parents(node, observed_only=False))
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            stack.extend(self.parents(cur, observed_only=False))
        visited.discard(node)
        if observed_only:
            visited -= set(self.latent_nodes)
        return visited

    def descendants(self, node: str, observed_only: bool = False) -> Set[str]:
        self._require_node(node)
        visited: Set[str] = set()
        stack = list(self.children(node, observed_only=False))
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            stack.extend(self.children(cur, observed_only=False))
        visited.discard(node)
        if observed_only:
            visited -= set(self.latent_nodes)
        return visited

    def non_ancestors(self, outcome: str, observed_only: bool = True) -> Set[str]:
        anc = self.ancestors(outcome, observed_only=False)
        pool = set(self.nodes) - {outcome} - anc
        if observed_only:
            pool -= set(self.latent_nodes)
        return pool

    def _steps(self) -> Tuple[Dict[str, List[str]], Dict[str, List[str]]]:
        """Parents by node and children by node."""
        up: Dict[str, List[str]] = {}
        down: Dict[str, List[str]] = {}
        for u, v in self.edges:
            up.setdefault(v, []).append(u)
            down.setdefault(u, []).append(v)
        return up, down

    @staticmethod
    def _reach(
        step: Dict[str, List[str]],
        nodes: Iterable[str],
        skip: Optional[Tuple[str, Set[str]]] = None,
    ) -> Set[str]:
        """Nodes reachable from `nodes` along `step`. `skip=(x, targets)` ignores the
        moves between `x` and each node in `targets`."""
        visited: Set[str] = set()
        stack = list(nodes)
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            nxt = step.get(cur, ())
            if skip is not None and cur in skip[1]:
                nxt = [n for n in nxt if n != skip[0]]
            stack.extend(nxt)
        return visited

    @staticmethod
    def _d_separated(
        up: Dict[str, List[str]],
        a: str,
        b: str,
        given: Set[str],
        skip: Optional[Tuple[str, Set[str]]] = None,
    ) -> bool:
        keep = DAGSpec._reach(up, [a, b, *given], skip=skip)
        links: Dict[str, Set[str]] = {}
        for v in keep:
            ps = up.get(v, ())
            if skip is not None and v in skip[1]:
                ps = [p for p in ps if p != skip[0]]
            for p in ps:
                links.setdefault(p, set()).add(v)
                links.setdefault(v, set()).add(p)
                links[p].update(q for q in ps if q != p)
        visited: Set[str] = set()
        stack = [a]
        while stack:
            cur = stack.pop()
            if cur in visited or cur in given:
                continue
            if cur == b:
                return False
            visited.add(cur)
            stack.extend(links.get(cur, ()))
        return True

    def _has_adjustment_set(
        self,
        up: Dict[str, List[str]],
        down: Dict[str, List[str]],
        x: str,
        outcome: str,
        outcome_up: Set[str],
    ) -> bool:
        causal = (self._reach(down, [x]) & outcome_up) - {x}
        forbidden = {x, outcome} | set(self.latent_nodes) | self._reach(down, causal)
        given = self._reach(up, [x, outcome]) - forbidden
        return self._d_separated(up, x, outcome, given, skip=(x, causal))

    def confounded_ancestors(self, outcome: str, rule: str = "adjustment") -> Set[str]:
        """Return observed outcome ancestors whose effect on `outcome` is confounded by a latent node.

        With ``rule="adjustment"`` (the default) an ancestor is returned when no set of
        observed nodes satisfies the adjustment criterion for its total effect on
        `outcome`. With ``rule="latent_path"`` an ancestor is returned whenever a latent
        ancestor of it reaches `outcome` along a directed path that avoids its outgoing
        edges, whether or not an observed node blocks that path.
        """
        if rule not in ("adjustment", "latent_path"):
            raise ValueError(f"Unsupported rule {rule!r}; expected 'adjustment' or 'latent_path'.")
        obs_anc = self.ancestors(outcome, observed_only=True)
        if not self.latent_nodes or not obs_anc:
            return set()
        up, down = self._steps()
        latents = set(self.latent_nodes)
        outcome_up = self._reach(up, [outcome])
        flagged: Set[str] = set()
        for x in obs_anc:
            x_latents = (self._reach(up, [x]) - {x}) & latents
            if not x_latents:
                continue
            if rule == "adjustment":
                if not self._has_adjustment_set(up, down, x, outcome, outcome_up):
                    flagged.add(x)
                continue
            out_latents_cut = self._reach(up, [outcome], skip=(x, set(down.get(x, ())))) & latents
            if x_latents & out_latents_cut:
                flagged.add(x)
        return flagged

    def topological_order(self, observed_only: bool = False) -> List[str]:
        in_deg: Dict[str, int] = {n: 0 for n in self.nodes}
        adj: Dict[str, List[str]] = {n: [] for n in self.nodes}
        for u, v in self.edges:
            adj[u].append(v)
            in_deg[v] += 1
        ready = sorted([n for n, d in in_deg.items() if d == 0])
        order: List[str] = []
        while ready:
            u = ready.pop(0)
            order.append(u)
            for v in sorted(adj[u]):
                in_deg[v] -= 1
                if in_deg[v] == 0:
                    ready.append(v)
                    ready.sort()
        if len(order) != len(self.nodes):
            raise ValueError("Graph contains a directed cycle; DAGSpec requires acyclicity.")
        if observed_only:
            order = [n for n in order if n not in self.latent_nodes]
        return order


@dataclass(frozen=True)
class LeverSpec:
    """Actionability, directional disutility, and elastic coordinate map for one feature."""

    feature: str
    modifiable: bool = True
    setup_cost: float = 0.0
    cost_up: float = 1.0
    cost_down: float = 1.0
    convexity: float = 1.0
    bounds: Tuple[float, float] = (-math.inf, math.inf)
    step: Optional[float] = None
    domain: str = "general"
    rationale: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.feature, str) or not self.feature.strip():
            raise ValueError("LeverSpec.feature must be a non-empty string.")
        if (
            math.isnan(self.setup_cost)
            or math.isnan(self.cost_up)
            or math.isnan(self.cost_down)
            or self.setup_cost < 0
            or self.cost_up < 0
            or self.cost_down < 0
        ):
            raise ValueError(f"Costs must be non-negative and non-NaN on LeverSpec({self.feature!r}).")
        if math.isinf(self.setup_cost):
            raise ValueError(f"setup_cost must be finite on LeverSpec({self.feature!r}).")
        if self.convexity <= 0 or not math.isfinite(self.convexity):
            raise ValueError(f"Convexity exponent must be finite and > 0 on LeverSpec({self.feature!r}).")
        if (
            len(self.bounds) != 2
            or math.isnan(self.bounds[0])
            or math.isnan(self.bounds[1])
            or self.bounds[0] > self.bounds[1]
        ):
            raise ValueError(f"Invalid bounds {self.bounds} on LeverSpec({self.feature!r}).")
        if self.step is not None and (not math.isfinite(self.step) or self.step <= 0):
            raise ValueError(f"step must be None or a positive finite float on LeverSpec({self.feature!r}).")

    def is_nontrivial_move(self, x_from: float, x_to: float, scale: float = 1.0, tol: float = 1e-7) -> bool:
        unit = 1.0 if (not math.isfinite(scale) or scale <= 1e-12) else float(scale)
        return abs(float(x_to) - float(x_from)) / unit > tol

    def variable_cost(
        self,
        x_from: float,
        x_to: float,
        scale: float = 1.0,
        tol: float = 1e-7,
    ) -> float:
        unit = 1.0 if (not math.isfinite(scale) or scale <= 1e-12) else float(scale)
        raw_diff = float(x_to) - float(x_from)
        if abs(raw_diff) / unit <= tol:
            return 0.0
        if not self.modifiable:
            return math.inf
        lo, hi = self.bounds
        if float(x_to) < lo - tol * unit or float(x_to) > hi + tol * unit:
            return math.inf
        delta = raw_diff / unit
        mag = abs(delta) ** float(self.convexity)
        slope = self.cost_up if delta > 0 else self.cost_down
        if math.isinf(slope):
            return math.inf
        return float(slope) * mag

    def transition_cost(
        self,
        x_from: float,
        x_to: float,
        scale: float = 1.0,
        tol: float = 1e-7,
        include_setup: bool = True,
    ) -> float:
        if not self.is_nontrivial_move(x_from, x_to, scale=scale, tol=tol):
            return 0.0
        vc = self.variable_cost(x_from, x_to, scale=scale, tol=tol)
        if math.isinf(vc):
            return math.inf
        return (float(self.setup_cost) if include_setup else 0.0) + vc

    def elastic_coordinate(
        self,
        x_from: float,
        x_to: float,
        scale: float = 1.0,
        tol: float = 1e-7,
    ) -> float:
        """Effort-isometric coordinate warp Psi_{x,j}(x'_j).

        Maps variable disutility into Euclidean squared norm so ||z||_2^2 equals
        total variable effort sum_j c_j^+- (|x'_j - x_j|/sigma_j)^{gamma_j}.
        Infeasible or forbidden directions map to +-inf.
        """
        vc = self.variable_cost(x_from, x_to, scale=scale, tol=tol)
        if vc == 0.0:
            return 0.0
        sgn = 1.0 if float(x_to) >= float(x_from) else -1.0
        if math.isinf(vc):
            return sgn * math.inf
        return sgn * math.sqrt(vc)


@dataclass
class PriceTable:
    """Collection of LeverSpecs with scope-subadditive cost and elastic-warp evaluation."""

    levers: Dict[str, LeverSpec]
    domain_setup_costs: Dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for dom, val in self.domain_setup_costs.items():
            if not isinstance(dom, str) or not dom.strip() or not math.isfinite(float(val)) or float(val) < 0:
                raise ValueError(f"Invalid domain_setup_costs entry {dom!r}: {val!r}; expected finite >= 0.")

    @classmethod
    def from_list(
        cls,
        items: Sequence[LeverSpec],
        domain_setup_costs: Optional[Dict[str, float]] = None,
    ) -> "PriceTable":
        seen: Set[str] = set()
        lever_map: Dict[str, LeverSpec] = {}
        for item in items:
            if item.feature in seen:
                raise ValueError(f"Duplicate LeverSpec for feature {item.feature!r} in PriceTable.from_list.")
            seen.add(item.feature)
            lever_map[item.feature] = item
        return cls(
            lever_map,
            domain_setup_costs=dict(domain_setup_costs or {}),
        )

    def get(self, feature: str) -> LeverSpec:
        if feature in self.levers:
            return self.levers[feature]
        return LeverSpec(feature=feature, modifiable=False, cost_up=math.inf, cost_down=math.inf)

    def total_cost(
        self,
        factual: Dict[str, float],
        actions: Dict[str, float],
        scale_by: Optional[Dict[str, float]] = None,
    ) -> float:
        total = 0.0
        activated_domains: Set[str] = set()
        for feat, target in actions.items():
            if feat not in factual:
                raise KeyError(f"Feature {feat!r} is missing from factual state.")
            x0, x1 = float(factual[feat]), float(target)
            if math.isnan(x0) or math.isnan(x1):
                raise ValueError(f"Non-missing factual and target values are required for {feat!r}.")
            spec = self.get(feat)
            raw_scale = float((scale_by or {}).get(feat, 1.0))
            if not spec.is_nontrivial_move(x0, x1, scale=raw_scale):
                continue
            shared_domain = spec.domain in self.domain_setup_costs
            c = spec.transition_cost(
                x0,
                x1,
                scale=raw_scale,
                include_setup=not shared_domain,
            )
            if math.isinf(c):
                return math.inf
            if shared_domain:
                activated_domains.add(spec.domain)
            total += c
        for dom in activated_domains:
            total += float(self.domain_setup_costs[dom])
        return total

    def elastic_warp_vector(
        self,
        factual: Dict[str, float],
        candidate: Dict[str, float],
        scale_by: Optional[Dict[str, float]] = None,
        allowed_features: Optional[Set[str]] = None,
    ) -> Dict[str, float]:
        """Map candidate state x' into effort-isometric coordinates z = Psi_x(x')."""
        out: Dict[str, float] = {}
        for feat, x0 in factual.items():
            x1 = float(candidate.get(feat, x0))
            if allowed_features is not None and feat not in allowed_features:
                out[feat] = 0.0
                continue
            spec = self.get(feat)
            sc = (scale_by or {}).get(feat, 1.0)
            out[feat] = spec.elastic_coordinate(float(x0), x1, scale=float(sc))
        return out


@dataclass
class CounterfactualOption:
    actions: Dict[str, float]
    propagated_state: Dict[str, float]
    risk_before: float
    risk_after: float
    total_cost: float
    domains: Tuple[str, ...]
    descent_curve: List[float] = field(default_factory=list)
    model_disagreement: float = 0.0
    overlap_ess: Optional[float] = None

    @property
    def risk_reduction(self) -> float:
        return float(self.risk_before) - float(self.risk_after)

    @property
    def icer(self) -> float:
        """Incremental cost-effectiveness ratio: effort units per absolute risk point reduced."""
        drop = self.risk_reduction
        if drop <= 1e-12:
            return math.inf
        return float(self.total_cost) / drop

    def net_benefit(self, willingness_to_work: float) -> float:
        """Net Clinical Benefit in effort units: W_Y * (risk_before - risk_after) - total_cost."""
        w_val = float(willingness_to_work)
        if not math.isfinite(w_val) or w_val < 0:
            raise ValueError("willingness_to_work must be finite and non-negative.")
        return w_val * self.risk_reduction - float(self.total_cost)


def _json_num(val: Optional[float], ndigits: int) -> Optional[float]:
    if val is None:
        return None
    f = float(val)
    if not math.isfinite(f):
        return None
    return round(f, ndigits)


@dataclass(frozen=True)
class GraphOptionEvaluation:
    """Identifiability and estimation audit of one action bundle under one competing DAG."""

    graph_name: str
    all_actions_ancestors: bool
    non_ancestor_actions: Tuple[str, ...]
    confounded_actions: Tuple[str, ...]
    confounded_mediators: Tuple[str, ...]
    propagated_state: Dict[str, float]
    risk_before: float
    risk_after: float
    model_disagreement: float
    buffered_risk: float
    overlap_ess: float
    clears_threshold: bool
    passes: bool

    def to_dict(self, factual: Optional[Dict[str, float]] = None) -> dict:
        return {
            "graph_name": self.graph_name,
            "all_actions_ancestors": bool(self.all_actions_ancestors),
            "non_ancestor_actions": list(self.non_ancestor_actions),
            "confounded_actions": list(self.confounded_actions),
            "confounded_mediators": list(self.confounded_mediators),
            "propagated_mediator_levels": {
                k: _json_num(v, 4)
                for k, v in self.propagated_state.items()
                if factual is None or abs(float(v) - float(factual.get(k, v))) > 1e-7
            },
            "risk_before": _json_num(self.risk_before, 6),
            "risk_after": _json_num(self.risk_after, 6),
            "model_disagreement": _json_num(self.model_disagreement, 6),
            "buffered_risk": _json_num(self.buffered_risk, 6),
            "overlap_ess": _json_num(self.overlap_ess, 2),
            "clears_threshold": bool(self.clears_threshold),
            "passes": bool(self.passes),
        }


@dataclass(frozen=True)
class OptionGraphSensitivity:
    """Cross-graph robustness summary for one candidate option across competing domain DAGs."""

    option_index: int
    actions: Dict[str, float]
    total_cost: float
    evaluations: Dict[str, GraphOptionEvaluation]
    n_graphs: int
    n_ancestor_valid: int
    n_unconfounded_actions: int
    n_unconfounded_pathways: int
    n_passing: int
    pass_rate: float
    all_graphs_pass: bool
    min_risk_after: float
    max_risk_after: float
    max_buffered_risk: float
    min_overlap_ess: float

    def to_dict(self, factual: Optional[Dict[str, float]] = None) -> dict:
        return {
            "option_index": int(self.option_index),
            "actions": {k: _json_num(v, 4) for k, v in self.actions.items()},
            "total_cost": _json_num(self.total_cost, 4),
            "n_graphs": int(self.n_graphs),
            "n_ancestor_valid": int(self.n_ancestor_valid),
            "n_unconfounded_actions": int(self.n_unconfounded_actions),
            "n_unconfounded_pathways": int(self.n_unconfounded_pathways),
            "n_passing": int(self.n_passing),
            "pass_rate": _json_num(self.pass_rate, 6),
            "all_graphs_pass": bool(self.all_graphs_pass),
            "min_risk_after": _json_num(self.min_risk_after, 6),
            "max_risk_after": _json_num(self.max_risk_after, 6),
            "max_buffered_risk": _json_num(self.max_buffered_risk, 6),
            "min_overlap_ess": _json_num(self.min_overlap_ess, 2),
            "evaluations": {
                g_name: ev.to_dict(factual=factual)
                for g_name, ev in self.evaluations.items()
            },
        }


@dataclass
class GraphSensitivityResult:
    """Structural sensitivity report across domain-specified competing causal graphs."""

    graph_names: Tuple[str, ...]
    threshold: float
    lambda_md: float
    min_overlap_ess: float
    confounding_rule: str
    options: List[OptionGraphSensitivity]

    def to_dataframe(self) -> pd.DataFrame:
        """Return a tidy DataFrame with one row per (option_index, graph_name)."""
        cols = [
            "option_index",
            "actions",
            "total_cost",
            "graph",
            "all_actions_ancestors",
            "non_ancestor_actions",
            "confounded_actions",
            "confounded_mediators",
            "risk_before",
            "risk_after",
            "model_disagreement",
            "buffered_risk",
            "overlap_ess",
            "clears_threshold",
            "passes",
        ]
        rows: List[dict] = []
        for opt in self.options:
            act_str = ", ".join(f"{k}={v:g}" for k, v in opt.actions.items())
            for g_name in self.graph_names:
                ev = opt.evaluations[g_name]
                rows.append(
                    {
                        "option_index": int(opt.option_index),
                        "actions": act_str,
                        "total_cost": float(opt.total_cost),
                        "graph": g_name,
                        "all_actions_ancestors": bool(ev.all_actions_ancestors),
                        "non_ancestor_actions": ",".join(ev.non_ancestor_actions),
                        "confounded_actions": ",".join(ev.confounded_actions),
                        "confounded_mediators": ",".join(ev.confounded_mediators),
                        "risk_before": float(ev.risk_before),
                        "risk_after": float(ev.risk_after),
                        "model_disagreement": float(ev.model_disagreement),
                        "buffered_risk": float(ev.buffered_risk),
                        "overlap_ess": float(ev.overlap_ess),
                        "clears_threshold": bool(ev.clears_threshold),
                        "passes": bool(ev.passes),
                    }
                )
        if not rows:
            return pd.DataFrame(columns=cols)
        return pd.DataFrame(rows, columns=cols)

    def summary_dataframe(self) -> pd.DataFrame:
        """Return a one-row-per-option cross-graph summary DataFrame."""
        cols = [
            "option_index",
            "actions",
            "total_cost",
            "n_graphs",
            "n_ancestor_valid",
            "n_unconfounded_actions",
            "n_unconfounded_pathways",
            "n_passing",
            "pass_rate",
            "all_graphs_pass",
            "min_risk_after",
            "max_risk_after",
            "max_buffered_risk",
            "min_overlap_ess",
        ]
        rows: List[dict] = []
        for opt in self.options:
            act_str = ", ".join(f"{k}={v:g}" for k, v in opt.actions.items())
            rows.append(
                {
                    "option_index": int(opt.option_index),
                    "actions": act_str,
                    "total_cost": float(opt.total_cost),
                    "n_graphs": int(opt.n_graphs),
                    "n_ancestor_valid": int(opt.n_ancestor_valid),
                    "n_unconfounded_actions": int(opt.n_unconfounded_actions),
                    "n_unconfounded_pathways": int(opt.n_unconfounded_pathways),
                    "n_passing": int(opt.n_passing),
                    "pass_rate": float(opt.pass_rate),
                    "all_graphs_pass": bool(opt.all_graphs_pass),
                    "min_risk_after": float(opt.min_risk_after),
                    "max_risk_after": float(opt.max_risk_after),
                    "max_buffered_risk": float(opt.max_buffered_risk),
                    "min_overlap_ess": float(opt.min_overlap_ess),
                }
            )
        if not rows:
            return pd.DataFrame(columns=cols)
        return pd.DataFrame(rows, columns=cols)

    def to_dict(self, factual: Optional[Dict[str, float]] = None) -> dict:
        return {
            "graph_names": list(self.graph_names),
            "threshold": _json_num(self.threshold, 6),
            "lambda_md": _json_num(self.lambda_md, 6),
            "min_overlap_ess": _json_num(self.min_overlap_ess, 2),
            "confounding_rule": self.confounding_rule,
            "options": [opt.to_dict(factual=factual) for opt in self.options],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, allow_nan=False)


@dataclass
class RecourseResult:
    mode: str
    threshold: float
    budget: float
    risk_before: float
    already_below_threshold: bool
    admissible_levers: List[str]
    rejected_non_ancestors: List[str]
    confounded_ancestors: List[str]
    causal_shap_attributions: Dict[str, float]
    options: List[CounterfactualOption]
    graph_sensitivity: Optional[GraphSensitivityResult] = None

    def to_dict(self, factual: Optional[Dict[str, float]] = None) -> dict:
        payload = {
            "mode": self.mode,
            "threshold": _json_num(self.threshold, 6),
            "budget": _json_num(self.budget, 6),
            "risk_before": _json_num(self.risk_before, 6),
            "already_below_threshold": bool(self.already_below_threshold),
            "admissible_levers": list(self.admissible_levers),
            "rejected_non_ancestors": list(self.rejected_non_ancestors),
            "confounded_ancestors": list(self.confounded_ancestors),
            "causal_shap_attributions": {
                k: _json_num(v, 6) for k, v in self.causal_shap_attributions.items()
            },
            "options": [
                {
                    "actions": {k: _json_num(v, 4) for k, v in opt.actions.items()},
                    "propagated_mediator_levels": {
                        k: _json_num(v, 4)
                        for k, v in opt.propagated_state.items()
                        if k not in opt.actions
                        and (factual is None or abs(float(v) - float(factual.get(k, v))) > 1e-7)
                    },
                    "risk_before": _json_num(opt.risk_before, 6),
                    "risk_after": _json_num(opt.risk_after, 6),
                    "model_disagreement": _json_num(opt.model_disagreement, 6),
                    "overlap_ess": _json_num(opt.overlap_ess, 2),
                    "icer": _json_num(opt.icer, 4),
                    "total_cost": _json_num(opt.total_cost, 4),
                    "domains": list(opt.domains),
                    "descent_curve": [_json_num(p, 5) for p in opt.descent_curve],
                }
                for opt in opt_list(self.options)
            ],
        }
        if self.graph_sensitivity is not None:
            payload["graph_sensitivity"] = self.graph_sensitivity.to_dict(factual=factual)
        return payload

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, allow_nan=False)


def opt_list(options: Sequence[CounterfactualOption]) -> Sequence[CounterfactualOption]:
    return options
