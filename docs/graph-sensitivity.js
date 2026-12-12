// Every value below comes from the R audit, including each pass decision.
(() => {
  const data = graphSensitivity;
  const get = id => document.getElementById(id);
  const percent = value => (100 * value).toFixed(1) + "%";
  const card = value => value.toFixed(1) + "%";
  const months = value => value.toFixed(2) + " mo";
  const units = {
    shift: [ "", " extra hours per week" ],
    payment: [ "$", " per month" ],
    transfer: [ "$", " per month" ]
  };
  const reasons = {
    shift: "The same shift reduces card use equally in both DAGs. Only DAG A puts some earnings directly into reserves. That extra cash makes the difference at the cutoff.",
    payment: "The larger payment reduces card use in both DAGs. The decision holds even if none of the earnings go straight into reserves.",
    transfer: "Setting more money aside increases reserves in both DAGs. Neither score falls far enough to pass. Here the disputed arrow makes little difference."
  };
  const balances = { revolving_util_pct: "card use", cushion_months: "reserves" };

  get("applicant").textContent = data.applicant;
  get("before").textContent = percent(data.before);
  get("cutoff").textContent = percent(data.cutoff);
  get("scale-mark").textContent = percent(data.cutoff) + " cutoff";
  get("compare").style.setProperty("--cutoff", percent(data.cutoff / data.before));
  get("baseline").textContent = "Before any change, the shop used " + card(data.utilization) +
    " of its credit line and held enough cash to cover " + data.reserves.toFixed(2) + " months of expenses.";

  function addRow(body, label) {
    const row = body.insertRow();
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = label;
    row.append(heading);
    return row;
  }

  function showPlan(key) {
    const plan = data.plans[key];
    const rows = get("graph-rows");
    rows.replaceChildren();
    const scores = [];
    for (const [name, graph] of Object.entries(plan.graphs)) {
      const row = addRow(rows, "DAG " + name);
      row.className = graph.passes ? "pass" : "miss";
      row.insertCell().textContent = card(graph.utilization);
      row.insertCell().textContent = months(graph.reserves);
      const scale = row.insertCell();
      scale.className = "scale";
      scale.setAttribute("aria-hidden", "true");
      const track = document.createElement("div");
      track.style.setProperty("--score", percent(graph.score / data.before));
      scale.append(track);
      row.insertCell().textContent = percent(graph.score);
      row.insertCell().textContent = graph.passes ? "Pass" : "Fail";
      scores.push("DAG " + name + " " + percent(graph.score) + (graph.passes ? " passes." : " fails."));
    }
    get("scores").textContent = scores.join(" ");
    get("verdict").textContent = "Passes under " + plan.passing + " of " + plan.total + " DAGs.";
    get("reason").textContent = reasons[key];
    const { A, B } = plan.graphs;
    get("support").textContent = "CAPRE measures how well the training data cover each projected case. " +
      "The effective sample size is " + A.ess.toFixed(1) + " under A and " + B.ess.toFixed(1) +
      " under B, above the minimum of " + data.minEss + ". The model was fitted on " +
      data.training.toLocaleString("en-US") + " synthetic loans. With a single model there is no disagreement margin.";
    const flagged = A.flags.map(flag => balances[flag]).join(" and ");
    get("flags").textContent = "The action has a path to default in both DAGs and carries no confounding flag. " +
      "Under both graphs CAPRE flags " + flagged + " because hidden strain also affects default. " +
      "These flags are separate from the pass decision.";
    get("price").textContent = "The price table assigns " + plan.effort.toFixed(2) +
      " effort units to this plan under either DAG. This comparison applies no effort budget.";
  }

  const radios = document.querySelectorAll('input[name="plan"]');
  for (const radio of radios) {
    const { from, to, graphs, passing, total } = data.plans[radio.value];
    const [prefix, suffix] = units[radio.value];
    radio.labels[0].querySelector("small").textContent = prefix + from + " to " + prefix + to + suffix;
    const row = addRow(get("plan-rows"), radio.labels[0].querySelector("b").textContent);
    row.insertCell().textContent = percent(graphs.A.score);
    row.insertCell().textContent = percent(graphs.B.score);
    row.insertCell().textContent = passing + " of " + total;
    radio.addEventListener("change", () => showPlan(radio.value));
    if (radio.checked) showPlan(radio.value);
  }
  get("compare").hidden = false;
  document.querySelector(".overview").hidden = false;

  // Display the same code readers download, including the actual settings.
  get("r-source").textContent = data.source;
  get("r-call").textContent = data.source.slice(data.source.indexOf("audit <-"), data.source.indexOf("\nprint("));
  get("source").hidden = false;
})();
