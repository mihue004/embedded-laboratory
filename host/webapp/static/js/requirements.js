(() => {
  const projectId = document.body.dataset.projectId;
  const form = document.getElementById("requirement-form");
  const list = document.getElementById("requirements-list");
  const status = document.getElementById("status-message");
  const saveButton = document.getElementById("save-button");
  const cancelButton = document.getElementById("cancel-edit");
  const csrfToken = document.querySelector('meta[name="csrf-token"]').content;

  let editingId = null;
  let requirements = [];

  const labels = {
    critical: "Kritisch", high: "Hoch", medium: "Mittel", low: "Niedrig",
    test: "Test", inspection: "Inspektion",
    analysis: "Analyse", demonstration: "Demonstration"
  };

  function message(text, isError = false) {
    status.textContent = text;
    status.style.color = isError ? "#a83232" : "#26733b";
  }

  function projectUrl() {
    return `/requirements/api/${encodeURIComponent(projectId)}`;
  }

  async function api(url, options = {}) {
    const response = await fetch(url, {
      ...options,
      headers: {
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.method ? { "X-CSRF-Token": csrfToken } : {}),
        ...options.headers
      }
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    return data;
  }

  function addCell(row, value) {
    const cell = document.createElement("td");
    cell.textContent = value ?? "";
    row.appendChild(cell);
    return cell;
  }

  function renderRequirementTable(target, items) {
    target.replaceChildren();

    if (!items.length) {
      const row = document.createElement("tr");
      const cell = addCell(row, "Keine passenden Anforderungen gefunden.");
      cell.colSpan = 5;
      target.appendChild(row);
      return;
    }

    for (const requirement of items) {
      const row = document.createElement("tr");

      if (requirement.status === "inactive") {
        row.classList.add("inactive");
      }

      addCell(row, requirement.requirement_id);
      addCell(row, requirement.title);
      addCell(row, labels[requirement.priority] || requirement.priority);
      addCell(row, requirement.status === "active" ? "Aktiv" : "Inaktiv");

      const actions = document.createElement("td");

      const detailButton = document.createElement("button");
      detailButton.textContent = "Details";
      detailButton.addEventListener("click", () => showDetails(requirement));
      actions.appendChild(detailButton);

      const historyButton = document.createElement("button");
      historyButton.textContent = "Historie";
      historyButton.className = "secondary";
      historyButton.addEventListener(
        "click",
        () => showHistory(requirement.requirement_id)
      );
      actions.appendChild(historyButton);

      if (requirement.status === "active") {
        const editButton = document.createElement("button");
        editButton.textContent = "Bearbeiten";
        editButton.className = "secondary";
        editButton.addEventListener("click", () => startEdit(requirement));
        actions.appendChild(editButton);

        const deactivateButton = document.createElement("button");
        deactivateButton.textContent = "Deaktivieren";
        deactivateButton.className = "danger";
        deactivateButton.addEventListener(
          "click",
          () => deactivate(requirement.requirement_id)
        );
        actions.appendChild(deactivateButton);
      } else {
        const reactivateButton = document.createElement("button");
        reactivateButton.textContent = "Reaktivieren";
        reactivateButton.className = "secondary";
        reactivateButton.addEventListener(
          "click",
          () => reactivate(requirement.requirement_id)
        );
        actions.appendChild(reactivateButton);
      }

      row.appendChild(actions);
      target.appendChild(row);
    }
  }

  function renderRequirementTable(target, items) {
    target.replaceChildren();

    if (!items.length) {
      const row = document.createElement("tr");
      const cell = addCell(row, "Keine passenden Anforderungen gefunden.");
      cell.colSpan = 5;
      target.appendChild(row);
      return;
    }

    for (const requirement of items) {
      const row = document.createElement("tr");

      if (requirement.status === "inactive") {
        row.classList.add("inactive");
      }

      addCell(row, requirement.requirement_id);
      addCell(row, requirement.title);
      addCell(row, labels[requirement.priority] || requirement.priority);
      addCell(row, requirement.status === "active" ? "Aktiv" : "Inaktiv");

      const actions = document.createElement("td");

      const detailButton = document.createElement("button");
      detailButton.textContent = "Details";
      detailButton.addEventListener("click", () => showDetails(requirement));
      actions.appendChild(detailButton);

      const historyButton = document.createElement("button");
      historyButton.textContent = "Historie";
      historyButton.className = "secondary";
      historyButton.addEventListener(
        "click",
        () => showHistory(requirement.requirement_id)
      );
      actions.appendChild(historyButton);

      if (requirement.status === "active") {
        const editButton = document.createElement("button");
        editButton.textContent = "Bearbeiten";
        editButton.className = "secondary";
        editButton.addEventListener("click", () => startEdit(requirement));
        actions.appendChild(editButton);

        const deactivateButton = document.createElement("button");
        deactivateButton.textContent = "Deaktivieren";
        deactivateButton.className = "danger";
        deactivateButton.addEventListener(
          "click",
          () => deactivate(requirement.requirement_id)
        );
        actions.appendChild(deactivateButton);
      } else {
        const reactivateButton = document.createElement("button");
        reactivateButton.textContent = "Reaktivieren";
        reactivateButton.className = "secondary";
        reactivateButton.addEventListener(
          "click",
          () => reactivate(requirement.requirement_id)
        );
        actions.appendChild(reactivateButton);
      }

      row.appendChild(actions);
      target.appendChild(row);
    }
  }

  function renderList() {
    const searchValue = document
      .getElementById("requirement-search")
      .value.trim().toLowerCase();

    const filters = {
      id: document.getElementById("search-id").value.trim().toLowerCase(),
      description: document.getElementById("search-description").value.trim().toLowerCase(),
      rationale: document.getElementById("search-rationale").value.trim().toLowerCase(),
      criteria: document.getElementById("search-criteria").value.trim().toLowerCase(),
      priority: document.getElementById("search-priority").value,
      status: document.getElementById("search-status").value
    };

    const hasSearch = Boolean(
      searchValue ||
      filters.id ||
      filters.description ||
      filters.rationale ||
      filters.criteria ||
      filters.priority ||
      filters.status
    );

    const filtered = requirements.filter(requirement =>
      (requirement.title || "").toLowerCase().includes(searchValue) &&
      (requirement.requirement_id || "").toLowerCase().includes(filters.id) &&
      (requirement.description || "").toLowerCase().includes(filters.description) &&
      (requirement.rationale || "").toLowerCase().includes(filters.rationale) &&
      (requirement.acceptance_criteria || "").toLowerCase().includes(filters.criteria) &&
      (!filters.priority || requirement.priority === filters.priority) &&
      (!filters.status || requirement.status === filters.status)
    );

    // Normale Anforderungsliste bleibt immer vollständig.
    renderRequirementTable(list, requirements);

    // Suchergebnisse werden separat unter den Suchfeldern angezeigt.
    const resultsPanel = document.getElementById("search-results-panel");
    const resultsList = document.getElementById("search-results-list");
    const countElement = document.getElementById("search-results-count");

    resultsPanel.hidden = !hasSearch;

    if (hasSearch) {
      countElement.textContent =
        `${filtered.length} von ${requirements.length} Anforderungen gefunden.`;

      renderRequirementTable(resultsList, filtered);
    } else {
      countElement.textContent = "";
      resultsList.replaceChildren();
    }
  }

  async function loadRequirements() {
    try {
      const data = await api(projectUrl());
      requirements = data.requirements;
      renderList();
      message(`${requirements.length} Anforderungen geladen.`);
    } catch (error) {
      message(error.message, true);
    }
  }

  function showDetails(requirement) {
    const panel = document.getElementById("requirement-details");
    const content = document.getElementById("details-content");
    content.replaceChildren();

    const fields = [
      ["ID", "requirement_id"], ["Titel", "title"],
      ["Aufgabenbeschreibung", "description"], ["Nutzen", "rationale"],
      ["Akzeptanzkriterien", "acceptance_criteria"],
      ["Priorität", "priority"], ["Verifikationsmethode", "verification_method"],
      ["Testreferenz", "verification_reference"], ["Status", "status"],
      ["Erstellt", "created_at"], ["Geändert", "updated_at"]
    ];

    for (const [label, key] of fields) {
      const item = document.createElement("p");
      item.className = "detail-item";
      const strong = document.createElement("strong");
      strong.textContent = `${label}: `;
      item.append(strong, document.createTextNode(requirement[key] || "–"));
      content.appendChild(item);
    }
    panel.hidden = false;
  }

  function startEdit(requirement) {
    editingId = requirement.requirement_id;
    for (const field of form.elements) {
      if (field.name && Object.hasOwn(requirement, field.name)) {
        field.value = requirement[field.name];
      }
    }
    document.getElementById("form-heading").textContent =
      `Anforderung ${editingId} bearbeiten`;
    saveButton.textContent = "Änderungen speichern";
    cancelButton.hidden = false;
    form.scrollIntoView({ behavior: "smooth" });
  }

  document.addEventListener("requirements:apply-proposal", event => {
    const change = event.detail;

    const editableFields = [
      "title",
      "description",
      "rationale",
      "acceptance_criteria",
      "priority",
      "verification_method",
      "verification_reference"
    ];

    if (!change || !editableFields.includes(change.field)) {
      message("Ungültiger Änderungsvorschlag.", true);
      return;
    }

    const requirement = requirements.find(
      item => item.requirement_id === change.requirement_id
    );

    if (!requirement || requirement.status !== "active") {
      message("Die Anforderung ist nicht verfügbar oder inaktiv.", true);
      return;
    }

    startEdit(requirement);

    const field = form.elements.namedItem(change.field);

    if (!field) {
      message("Das Formularfeld wurde nicht gefunden.", true);
      return;
    }

    field.value = change.proposed_value;
    message(
      `Vorschlag für ${change.requirement_id} übernommen. Bitte prüfen und speichern.`
    );

    field.focus();
  });

  document.addEventListener("requirements:edit-requirement", event => {
    const requirement = requirements.find(
      item => item.requirement_id === event.detail.requirement_id
    );

    if (!requirement || requirement.status !== "active") {
      message("Die Anforderung ist nicht verfügbar oder inaktiv.", true);
      return;
    }

    startEdit(requirement);

    message(
      `${requirement.requirement_id} zur Bearbeitung geöffnet.`
    );
  });

  function resetForm() {
    editingId = null;
    form.reset();
    document.getElementById("form-heading").textContent = "Neue Anforderung";
    saveButton.textContent = "Anforderung erstellen";
    cancelButton.hidden = true;
  }

  async function deactivate(id) {
    if (!confirm(`Anforderung ${id} wirklich deaktivieren? Sie bleibt erhalten.`)) return;
    try {
      await api(`${projectUrl()}/${encodeURIComponent(id)}/deactivate`, {
        method: "POST", body: "{}"
      });
      message(`${id} wurde deaktiviert.`);
      await loadRequirements();
    } catch (error) {
      message(error.message, true);
    }
  }

  async function reactivate(id) {
    if (!confirm(`Anforderung ${id} wirklich reaktivieren?`)) return;

    try {
      await api(`${projectUrl()}/${encodeURIComponent(id)}/reactivate`, {
        method: "POST", body: "{}"
      });
      message(`${id} wurde reaktiviert.`);
      await loadRequirements();
    } catch (error) {
      message(error.message, true);
    }
  }

  async function showHistory(id) {
    try {
      const history = await api(`${projectUrl()}/${encodeURIComponent(id)}/history`);
      const panel = document.getElementById("history-panel");
      const content = document.getElementById("history-content");
      content.replaceChildren();

      for (const entry of history) {
        const block = document.createElement("div");
        block.className = "history-entry";
        const heading = document.createElement("strong");
        heading.textContent = `${entry.action} – ${entry.changed_at}`;
        const snapshot = document.createElement("pre");
        snapshot.textContent = JSON.stringify(entry.snapshot, null, 2);
        block.append(heading, snapshot);
        content.appendChild(block);
      }
      panel.hidden = false;
    } catch (error) {
      message(error.message, true);
    }
  }

  const searchFields = [
    "requirement-search",
    "search-id",
    "search-description",
    "search-rationale",
    "search-criteria",
    "search-priority",
    "search-status"
  ];

  for (const id of searchFields) {
    document.getElementById(id).addEventListener("input", renderList);
  }

  document.getElementById("search-button")
    .addEventListener("click", renderList);

  for (const id of searchFields) {
    document.getElementById(id).addEventListener("keydown", event => {
      if (event.key === "Enter") {
        event.preventDefault();
        renderList();
      }
    });
  }

  document.getElementById("advanced-search-toggle")
    .addEventListener("click", event => {
      const panel = document.getElementById("advanced-search");
      panel.hidden = !panel.hidden;
      event.currentTarget.setAttribute("aria-expanded", String(!panel.hidden));
    });

  form.addEventListener("submit", async event => {
    event.preventDefault();

    const data = Object.fromEntries(new FormData(form).entries());
    try {
      if (editingId) {
        await api(`${projectUrl()}/${encodeURIComponent(editingId)}/update`, {
          method: "POST", body: JSON.stringify(data)
        });
        message(`${editingId} wurde aktualisiert.`);
      } else {
        const created = await api(projectUrl(), {
          method: "POST", body: JSON.stringify(data)
        });
        message(`${created.requirement_id} wurde erstellt.`);
      }
      resetForm();
      await loadRequirements();
    } catch (error) {
      message(error.message, true);
    }
  });

  cancelButton.addEventListener("click", resetForm);
  renderList();
  loadRequirements();
})();
