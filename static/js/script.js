/* VoyageMind AI — Frontend Controller */

function formatINR(value) {
  const num = Number(value || 0);
  return "₹" + num.toLocaleString("en-IN", { maximumFractionDigits: 0 });
}

function escapeHtml(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

/* --------------------------------------------------------------------------
   1. Planner Form Page
   -------------------------------------------------------------------------- */
function initPlannerForm() {
  const form = document.getElementById("travel-planner-form");
  if (!form) return;

  const errorBox = document.getElementById("form-error-box");
  const submitBtn = document.getElementById("submit-plan-btn");
  const interestsInput = document.getElementById("interests");

  // Interest quick-toggle chips
  document.querySelectorAll("[data-interest-chip]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const val = btn.getAttribute("data-interest-chip");
      const current = (interestsInput.value || "")
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const exists = current.some((c) => c.toLowerCase() === val.toLowerCase());
      let next;
      if (exists) {
        next = current.filter((c) => c.toLowerCase() !== val.toLowerCase());
        btn.classList.remove("selected");
      } else {
        next = [...current, val];
        btn.classList.add("selected");
      }
      interestsInput.value = next.join(", ");
    });
  });

  // Scenario preset quick-fill buttons
  const presets = {
    goa: {
      starting_location: "Hyderabad",
      destination_preference: "Goa",
      budget_inr: 25000,
      num_travelers: 2,
      duration_days: 4,
      travel_style: "Budget",
      preferred_transportation: "Train",
      accommodation_preference: "Budget Hotel / Homestay",
      interests: "Beaches, Heritage, Seafood, Sunset Views",
    },
    hills: {
      starting_location: "Guntur",
      destination_preference: "Hill stations",
      budget_inr: 15000,
      num_travelers: 2,
      duration_days: 3,
      travel_style: "Budget",
      preferred_transportation: "Train",
      accommodation_preference: "Budget Hotel / Homestay",
      interests: "Hill Stations, Nature, Coffee Plantations, Waterfalls",
    },
    bengaluru: {
      starting_location: "Bengaluru",
      destination_preference: "Any suitable destination",
      budget_inr: 50000,
      num_travelers: 4,
      duration_days: 5,
      travel_style: "Family",
      preferred_transportation: "Train",
      accommodation_preference: "3-Star Hotel",
      interests: "Sightseeing, Nature, Culture, Local Food",
    },
  };

  document.querySelectorAll("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = presets[btn.getAttribute("data-preset")];
      if (!p) return;
      Object.entries(p).forEach(([k, v]) => {
        const el = document.getElementById(k);
        if (el) el.value = v;
      });
    });
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errorBox.style.display = "none";
    errorBox.innerHTML = "";

    const payload = {
      traveler_name: document.getElementById("traveler_name").value.trim() || "Guest Traveler",
      starting_location: document.getElementById("starting_location").value.trim(),
      destination_preference: document.getElementById("destination_preference").value.trim(),
      budget_inr: Number(document.getElementById("budget_inr").value),
      num_travelers: Number(document.getElementById("num_travelers").value),
      duration_days: Number(document.getElementById("duration_days").value),
      start_date: document.getElementById("start_date").value,
      travel_style: document.getElementById("travel_style").value,
      preferred_transportation: document.getElementById("preferred_transportation").value,
      accommodation_preference: document.getElementById("accommodation_preference").value,
      interests: document.getElementById("interests").value,
      llm_model: document.getElementById("llm_model").value,
      use_live_apis: document.getElementById("use_live_apis").checked,
    };

    // Client-side validation
    const errors = [];
    if (payload.starting_location.length < 2) errors.push("Starting location is required.");
    if (payload.destination_preference.length < 2) errors.push("Destination preference is required.");
    if (!Number.isFinite(payload.budget_inr) || payload.budget_inr < 1000) {
      errors.push("Budget must be at least ₹1,000.");
    }
    if (!Number.isInteger(payload.num_travelers) || payload.num_travelers < 1 || payload.num_travelers > 50) {
      errors.push("Number of travelers must be between 1 and 50.");
    }
    if (!Number.isInteger(payload.duration_days) || payload.duration_days < 1 || payload.duration_days > 30) {
      errors.push("Travel duration must be between 1 and 30 days.");
    }
    if (!payload.start_date) errors.push("Travel start date is required.");

    if (errors.length > 0) {
      errorBox.innerHTML = errors.map((err) => `<div>• ${escapeHtml(err)}</div>`).join("");
      errorBox.style.display = "block";
      return;
    }

    submitBtn.disabled = true;
    submitBtn.textContent = "Launching Multi-Agent System...";

    try {
      const resp = await fetch("/api/plan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      if (!resp.ok) {
        const msg = data.details
          ? data.details.map((d) => `${d.loc.join(".")}: ${d.msg}`).join("; ")
          : data.error || "Failed to start travel planner.";
        throw new Error(msg);
      }
      window.location.href = data.dashboard_url || `/dashboard/${data.plan_id}`;
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.style.display = "block";
      submitBtn.disabled = false;
      submitBtn.textContent = "Launch Multi-Agent Planner";
    }
  });
}

/* --------------------------------------------------------------------------
   2. Real-Time Multi-Agent Execution Dashboard
   -------------------------------------------------------------------------- */
function initExecutionDashboard() {
  const root = document.getElementById("execution-dashboard");
  if (!root) return;

  const planId = root.getAttribute("data-plan-id");
  const initialStatus = root.getAttribute("data-status");
  if (!planId) return;

  const progressFill = document.getElementById("exec-progress-fill");
  const progressText = document.getElementById("exec-progress-text");
  const stageBadge = document.getElementById("exec-stage-badge");
  const warningsWrap = document.getElementById("exec-warnings");
  const logBody = document.getElementById("exec-log-body");
  const actionBar = document.getElementById("exec-action-bar");
  const previewDest = document.getElementById("preview-destination");
  const previewBudget = document.getElementById("preview-budget");
  const previewItin = document.getElementById("preview-itinerary");

  function setCardState(cardId, statusText, stateClass) {
    const card = document.getElementById(cardId);
    if (!card) return;
    card.classList.remove("running", "completed", "retrying", "failed");
    if (stateClass) card.classList.add(stateClass);
    const pill = card.querySelector("[data-agent-status]");
    if (pill) pill.textContent = statusText;
  }

  function renderStatus(data) {
    const pct = Number(data.progress_pct || 0);
    if (progressFill) progressFill.style.width = `${pct}%`;
    if (progressText) progressText.textContent = `${pct}% — ${data.current_stage.replace(/_/g, " ")}`;
    if (stageBadge) {
      stageBadge.textContent = data.status.toUpperCase();
      stageBadge.className = "badge " + (
        data.status === "completed" ? "badge-green" :
        data.status === "failed" ? "badge-red" : "badge-blue"
      );
    }

    // Derive real per-agent status strictly from persisted agent logs & stage
    const logs = data.logs || [];
    const latestByAgent = {};
    logs.forEach((l) => {
      latestByAgent[l.agent_name] = l;
    });

    const destLog = latestByAgent["Destination Agent"];
    const budgetLog = latestByAgent["Budget Agent"];
    const itinLog = latestByAgent["Itinerary Agent"];
    const coordLog = latestByAgent["Travel Coordinator"];

    if (destLog) {
      setCardState("card-dest-agent", destLog.status.toUpperCase(), destLog.status === "started" ? "running" : destLog.status);
    }
    if (budgetLog) {
      setCardState("card-budget-agent", budgetLog.status.toUpperCase(), budgetLog.status === "started" ? "running" : budgetLog.status);
    }
    if (itinLog) {
      setCardState("card-itin-agent", itinLog.status.toUpperCase(), itinLog.status === "started" ? "running" : itinLog.status);
    }
    if (coordLog) {
      setCardState("card-coord-agent", coordLog.status.toUpperCase(), data.status === "completed" ? "completed" : "running");
    }

    if (data.destinations && data.destinations.length > 0 && previewDest) {
      const sel = data.destinations.find((d) => d.destination_name === data.selected_destination) || data.destinations[0];
      previewDest.innerHTML = `<strong>${escapeHtml(sel.destination_name)}</strong> (${sel.suitability_score}/100) · ~${Math.round(sel.estimated_travel_distance_km)} km`;
    }

    if (data.latest_budget && previewBudget) {
      const b = data.latest_budget.breakdown;
      previewBudget.innerHTML = `Est. <strong>${formatINR(b.total_estimated_inr)}</strong> (${formatINR(b.per_person_inr)}/person) · ${b.within_budget ? "Within Budget" : "Over Budget"}`;
    }

    if (data.itinerary_days_count > 0 && previewItin) {
      previewItin.innerHTML = `<strong>${data.itinerary_days_count} day(s)</strong> scheduled with meals & transit`;
    }

    if (warningsWrap) {
      const warnings = data.warnings || [];
      if (warnings.length > 0) {
        warningsWrap.innerHTML = `<div class="alert alert-warning"><strong>System Notices:</strong><ul>${warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("")}</ul></div>`;
      } else if (data.error_message) {
        warningsWrap.innerHTML = `<div class="alert alert-error"><strong>Error:</strong> ${escapeHtml(data.error_message)}</div>`;
      } else {
        warningsWrap.innerHTML = "";
      }
    }

    if (logBody) {
      if (logs.length === 0) {
        logBody.innerHTML = `<tr><td colspan="6">Waiting for Travel Coordinator to dispatch first agent...</td></tr>`;
      } else {
        logBody.innerHTML = logs
          .map(
            (l) => `
          <tr>
            <td><strong>${escapeHtml(l.agent_name)}</strong></td>
            <td>${escapeHtml(l.stage)}</td>
            <td><span class="badge ${
              l.status === "completed" ? "badge-green" :
              l.status === "retrying" ? "badge-amber" :
              l.status === "failed" ? "badge-red" : "badge-blue"
            }">${escapeHtml(l.status)}</span></td>
            <td>#${l.attempt || 1}</td>
            <td>${l.duration_ms ? l.duration_ms + " ms" : "—"}</td>
            <td>${escapeHtml(l.output_summary || l.input_summary || l.error_message || "")}
              ${l.used_fallback ? '<span class="badge badge-amber" style="margin-left:6px;">Fallback</span>' : ""}
            </td>
          </tr>`
          )
          .join("");
      }
    }

    if (actionBar) {
      actionBar.style.display = data.status === "completed" ? "flex" : "none";
    }
  }

  async function pollOnce() {
    try {
      const resp = await fetch(`/api/plan/${planId}/status`);
      if (!resp.ok) return false;
      const data = await resp.json();
      renderStatus(data);
      return data.status === "completed" || data.status === "failed";
    } catch {
      return false;
    }
  }

  if (initialStatus !== "completed" && initialStatus !== "failed") {
    const timer = setInterval(async () => {
      const done = await pollOnce();
      if (done) clearInterval(timer);
    }, 850);
    pollOnce();
  }
}

/* --------------------------------------------------------------------------
   3. Destination Selection & Regeneration
   -------------------------------------------------------------------------- */
function initDestinationRegeneration() {
  document.querySelectorAll("[data-regenerate-dest]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const planId = btn.getAttribute("data-plan-id");
      const destName = btn.getAttribute("data-regenerate-dest");
      btn.disabled = true;
      btn.textContent = `Regenerating for ${destName}...`;
      try {
        const resp = await fetch(`/api/plan/${planId}/regenerate`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ selected_destination: destName }),
        });
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.error || "Regeneration failed");
        window.location.href = data.dashboard_url || `/dashboard/${data.plan_id}`;
      } catch (err) {
        alert(err.message);
        btn.disabled = false;
        btn.textContent = `Select & Regenerate Plan`;
      }
    });
  });
}

/* --------------------------------------------------------------------------
   4. Budget Dashboard Charts (Chart.js + Offline Canvas Fallback)
   -------------------------------------------------------------------------- */
function drawFallbackBarChart(canvas, labels, values, colors) {
  const ctx = canvas.getContext("2d");
  const w = (canvas.width = canvas.parentElement.clientWidth || 440);
  const h = (canvas.height = 260);
  ctx.clearRect(0, 0, w, h);

  const maxVal = Math.max(...values, 1);
  const padL = 130;
  const padR = 65;
  const barH = 22;
  const gap = 12;

  ctx.font = "12px Inter, Segoe UI, sans-serif";
  labels.forEach((lbl, idx) => {
    const y = 16 + idx * (barH + gap);
    const barW = ((w - padL - padR) * values[idx]) / maxVal;

    ctx.fillStyle = "#334155";
    ctx.textAlign = "right";
    ctx.fillText(lbl, padL - 10, y + 15);

    ctx.fillStyle = colors[idx % colors.length];
    ctx.fillRect(padL, y, Math.max(4, barW), barH);

    ctx.fillStyle = "#0f172a";
    ctx.textAlign = "left";
    ctx.fillText(formatINR(values[idx]), padL + barW + 8, y + 15);
  });
}

function initBudgetCharts() {
  const dataEl = document.getElementById("budget-chart-data");
  if (!dataEl) return;

  const b = JSON.parse(dataEl.textContent);
  const travelers = Number(dataEl.getAttribute("data-travelers") || 1);
  let perPersonMode = false;

  const catLabels = [
    "Transport",
    "Stay",
    "Food",
    "Sightseeing",
    "Local Transit",
    "Misc",
    "Emergency",
  ];
  const catBase = [
    b.transportation_inr,
    b.accommodation_inr,
    b.food_inr,
    b.activities_sightseeing_inr,
    b.local_transportation_inr,
    b.miscellaneous_inr,
    b.emergency_reserve_inr,
  ];
  const palette = ["#0d9488", "#0284c7", "#f59e0b", "#8b5cf6", "#ec4899", "#64748b", "#ef4444"];

  const c1 = document.getElementById("expenseBreakdownChart");
  const c2 = document.getElementById("budgetComparisonChart");
  let chart1 = null;
  let chart2 = null;

  function renderCharts() {
    const divisor = perPersonMode ? Math.max(1, travelers) : 1;
    const catVals = catBase.map((v) => Math.round(v / divisor));
    const userBudget = Math.round(b.user_budget_inr / divisor);
    const estTotal = Math.round(b.total_estimated_inr / divisor);
    const remBudget = Math.round(Math.max(0, b.remaining_budget_inr) / divisor);

    if (window.Chart) {
      if (chart1) chart1.destroy();
      if (chart2) chart2.destroy();

      chart1 = new window.Chart(c1.getContext("2d"), {
        type: "doughnut",
        data: {
          labels: catLabels,
          datasets: [{ data: catVals, backgroundColor: palette, borderWidth: 2, borderColor: "#fff" }],
        },
        options: {
          responsive: true,
          plugins: { legend: { position: "bottom" } },
        },
      });

      chart2 = new window.Chart(c2.getContext("2d"), {
        type: "bar",
        data: {
          labels: ["User Budget", "Estimated Cost", "Remaining"],
          datasets: [
            {
              label: perPersonMode ? "INR Per Person" : "INR Group Total",
              data: [userBudget, estTotal, remBudget],
              backgroundColor: ["#0284c7", b.within_budget ? "#0d9488" : "#dc2626", "#16a34a"],
              borderRadius: 8,
            },
          ],
        },
        options: {
          responsive: true,
          plugins: { legend: { display: false } },
          scales: { y: { beginAtZero: true } },
        },
      });
    } else {
      drawFallbackBarChart(c1, catLabels, catVals, palette);
      drawFallbackBarChart(c2, ["User Budget", "Estimated", "Remaining"], [userBudget, estTotal, remBudget], ["#0284c7", "#0d9488", "#16a34a"]);
    }

    document.querySelectorAll("[data-cost-group]").forEach((cell) => {
      const grp = Number(cell.getAttribute("data-cost-group"));
      cell.textContent = formatINR(grp / divisor);
    });
  }

  const toggleBtn = document.getElementById("toggle-cost-view");
  if (toggleBtn) {
    toggleBtn.addEventListener("click", () => {
      perPersonMode = !perPersonMode;
      toggleBtn.textContent = perPersonMode ? "Showing: Per-Person Cost (Switch to Group)" : "Showing: Group Total (Switch to Per-Person)";
      renderCharts();
    });
  }

  renderCharts();
}

/* --------------------------------------------------------------------------
   5. Itinerary Accordion & Saved Plans Delete
   -------------------------------------------------------------------------- */
function initItineraryAccordion() {
  const expandAll = document.getElementById("expand-all-days");
  const collapseAll = document.getElementById("collapse-all-days");

  document.querySelectorAll("[data-day-toggle]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-day-toggle");
      const body = document.getElementById(targetId);
      if (!body) return;
      body.classList.toggle("collapsed");
      const arrow = btn.querySelector("[data-day-arrow]");
      if (arrow) arrow.textContent = body.classList.contains("collapsed") ? "▼ Show" : "▲ Hide";
    });
  });

  if (expandAll) {
    expandAll.addEventListener("click", () => {
      document.querySelectorAll(".day-body").forEach((b) => b.classList.remove("collapsed"));
      document.querySelectorAll("[data-day-arrow]").forEach((a) => (a.textContent = "▲ Hide"));
    });
  }
  if (collapseAll) {
    collapseAll.addEventListener("click", () => {
      document.querySelectorAll(".day-body").forEach((b) => b.classList.add("collapsed"));
      document.querySelectorAll("[data-day-arrow]").forEach((a) => (a.textContent = "▼ Show"));
    });
  }
}

function initSavedPlansActions() {
  document.querySelectorAll("[data-delete-plan]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const pid = btn.getAttribute("data-delete-plan");
      if (!confirm("Delete this saved travel plan permanently?")) return;
      btn.disabled = true;
      const resp = await fetch(`/api/plan/${pid}`, { method: "DELETE" });
      if (resp.ok) {
        const row = document.getElementById(`plan-row-${pid}`);
        if (row) row.remove();
      } else {
        alert("Failed to delete plan.");
        btn.disabled = false;
      }
    });
  });
}

document.addEventListener("DOMContentLoaded", () => {
  initPlannerForm();
  initExecutionDashboard();
  initDestinationRegeneration();
  initBudgetCharts();
  initItineraryAccordion();
  initSavedPlansActions();
});
