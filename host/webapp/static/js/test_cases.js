
"use strict";

const projectId = document.body.dataset.projectId;
const csrfToken = document.querySelector(
  'meta[name="csrf-token"]'
).content;

const apiBase = `/test-cases/api/${encodeURIComponent(projectId)}`;

const elements = {
  list: document.getElementById("test-case-list"),
  search: document.getElementById("test-case-search"),
  executionType: document.getElementById("filter-execution-type"),
  status: document.getElementById("filter-status"),
  statusMessage: document.getElementById("status-message"),

  requirementSummary: document.getElementById("requirement-summary"),
  requirementList: document.getElementById("requirement-list"),
  inactiveRequirementList: document.getElementById(
    "inactive-requirement-list"
  ),
  requirementSearch: document.getElementById("requirement-search"),
  createFromSelectedRequirements: document.getElementById(
    "create-from-selected-requirements"
  ),
  requirementDetails: document.getElementById("requirement-details"),
  requirementDetailContent: document.getElementById(
    "requirement-detail-content"
  ),
  toggleRequirements: document.getElementById("toggle-requirements"),
  closeRequirementDetails: document.getElementById(
    "close-requirement-details"
  ),

  createButton: document.getElementById("create-test-case"),
  editor: document.getElementById("test-case-editor"),
  editorTitle: document.getElementById("editor-title"),
  form: document.getElementById("test-case-form"),
  testCaseId: document.getElementById("test-case-id"),

  title: document.getElementById("test-case-title"),
  description: document.getElementById("test-case-description"),
  objective: document.getElementById("test-case-objective"),
  preconditions: document.getElementById("test-case-preconditions"),
  expectedResult: document.getElementById("test-case-expected-result"),
  executionTypeInput: document.getElementById(
    "test-case-execution-type"
  ),

  assignedRequirements: document.getElementById(
    "assigned-requirements"
  ),
  openRequirementPicker: document.getElementById(
    "open-requirement-picker"
  ),
  closeRequirementPicker: document.getElementById(
    "close-requirement-picker"
  ),
  requirementPicker: document.getElementById("requirement-picker"),
  editorRequirementSearch: document.getElementById(
    "editor-requirement-search"
  ),
  editorRequirementOptions: document.getElementById(
    "editor-requirement-options"
  ),

  steps: document.getElementById("test-steps"),
  addStep: document.getElementById("add-test-step"),
  cancelButton: document.getElementById("cancel-test-case"),

  details: document.getElementById("test-case-details"),
  detailContent: document.getElementById("test-case-detail-content"),

  history: document.getElementById("test-case-history"),
  historyContent: document.getElementById("test-case-history-content"),
};

let testCases = [];
let requirements = [];

let selectedRequirementIds = new Set();
let assignedRequirementIds = new Set();

const requirementsApi = `/requirements/api/${encodeURIComponent(projectId)}`;


async function api(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: {
      ...(options.body ? {
        "Content-Type": "application/json"
      } : {}),
      ...(options.method ? {
        "X-CSRF-Token": csrfToken
      } : {}),
      ...options.headers
    }
  });

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    throw new Error(
      data.error || `Serverfehler (${response.status}).`
    );
  }

  return data;
}


function showMessage(message, type = "success") {
  elements.statusMessage.textContent = message;
  elements.statusMessage.className = type;
}


function clearMessage() {
  elements.statusMessage.textContent = "";
  elements.statusMessage.className = "";
}


function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, character => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;"
  })[character]);
}


function typeLabel(type) {
  return {
    software: "Software",
    hardware: "Hardware",
    manual: "Manuell"
  }[type] || type;
}


function statusLabel(status) {
  return status === "active" ? "Aktiv" : "Inaktiv";
}


async function loadTestCases() {
  try {
    const data = await api(apiBase);
    testCases = data.test_cases || [];
    renderTestCases();
    renderRequirementCoverage();
  } catch (error) {
    elements.list.innerHTML = `
      <tr>
        <td colspan="6">${escapeHtml(error.message)}</td>
      </tr>
    `;
    showMessage(error.message, "error");
  }
}


async function loadRequirements() {
  try {
    const data = await api(requirementsApi);
    requirements = data.requirements || [];
    renderRequirementCoverage();
  } catch (error) {
    elements.requirementSummary.textContent =
      `Requirements konnten nicht geladen werden: ${error.message}`;
  }
}


function renderRequirementCoverage() {
  const active = requirements.filter(
    requirement => requirement.status === "active"
  );

  const inactive = requirements.filter(
    requirement => requirement.status !== "active"
  );

  const coveredIds = new Set(
    testCases
      .filter(testCase => testCase.status === "active")
      .flatMap(testCase => testCase.requirement_ids || [])
  );

  const covered = active.filter(
    requirement => coveredIds.has(requirement.requirement_id)
  );

  const uncovered = active.filter(
    requirement => !coveredIds.has(requirement.requirement_id)
  );

  elements.requirementSummary.textContent =
    `${active.length} aktive Requirements · ` +
    `${covered.length} zugeordnet · ` +
    `${uncovered.length} nicht zugeordnet`;

  renderRequirementList(
    elements.requirementList,
    active,
    coveredIds
  );

  renderRequirementList(
    elements.inactiveRequirementList,
    inactive,
    coveredIds
  );
}


function renderRequirementList(container, items, coveredIds) {
  const search = elements.requirementSearch.value.trim().toLowerCase();

  const filtered = items.filter(requirement =>
    [
      requirement.requirement_id,
      requirement.title,
      requirement.status
    ].some(value => String(value || "").toLowerCase().includes(search))
  );

  if (filtered.length === 0) {
    container.textContent = items.length
      ? "Keine passenden Requirements gefunden."
      : "Keine Requirements vorhanden.";
    return;
  }

  container.innerHTML = filtered.map(requirement => {
    const id = requirement.requirement_id;
    const covered = coveredIds.has(id);
    const active = requirement.status === "active";
    const status = active
      ? (covered ? "Zugeordnet" : "Nicht zugeordnet")
      : "Inaktiv";

    return `
      <div class="requirement-entry">
        <div class="requirement-select">
          ${active ? `
            <input
              type="checkbox"
              data-requirement-select="${escapeHtml(id)}"
              aria-label="Requirement ${escapeHtml(id)} auswählen"
              ${selectedRequirementIds.has(id) ? "checked" : ""}
            >
          ` : ""}
        </div>

        <div class="requirement-info">
          <strong>${escapeHtml(id)}</strong>
          <span>${escapeHtml(requirement.title)}</span>
        </div>

        <div class="requirement-actions">
          <small>${status}</small>
          <button
            type="button"
            class="secondary"
            data-requirement-details="${escapeHtml(id)}"
          >
            Details
          </button>
        </div>
      </div>
    `;
  }).join("");
}


function updateRequirementSelectionButton() {
  elements.createFromSelectedRequirements.disabled =
    selectedRequirementIds.size === 0;
}


function renderTestCases() {
  const search = elements.search.value.trim().toLowerCase();
  const executionType = elements.executionType.value;
  const status = elements.status.value;

  const filtered = testCases.filter(testCase => {
    const definition = testCase.definition;

    const matchesSearch = [
      testCase.test_case_id,
      definition.title,
      definition.description,
      definition.objective
    ].some(value =>
      String(value ?? "").toLowerCase().includes(search)
    );

    const matchesType =
      !executionType ||
      definition.execution_type === executionType;

    const matchesStatus =
      status === "all" ||
      testCase.status === status;

    return matchesSearch && matchesType && matchesStatus;
  });

  if (filtered.length === 0) {
    elements.list.innerHTML = `
      <tr>
        <td colspan="6">Keine passenden Test Cases gefunden.</td>
      </tr>
    `;
    return;
  }

  elements.list.innerHTML = filtered.map(testCase => `
    <tr>
      <td>${escapeHtml(testCase.test_case_id)}</td>
      <td>${escapeHtml(testCase.definition.title)}</td>
      <td>${escapeHtml(typeLabel(
        testCase.definition.execution_type
      ))}</td>
      <td>${escapeHtml(testCase.current_version)}</td>
      <td>${escapeHtml(statusLabel(testCase.status))}</td>
      <td class="actions">
        <button type="button"
                class="secondary"
                data-action="details"
                data-id="${escapeHtml(testCase.test_case_id)}">
          Details
        </button>
        <button type="button"
                class="secondary"
                data-action="edit"
                data-id="${escapeHtml(testCase.test_case_id)}"
                ${testCase.status !== "active" ? "disabled" : ""}>
          Bearbeiten
        </button>
        <button type="button"
                class="secondary"
                data-action="history"
                data-id="${escapeHtml(testCase.test_case_id)}">
          Historie
        </button>
        <button type="button"
                class="secondary"
                data-action="toggle-status"
                data-id="${escapeHtml(testCase.test_case_id)}">
          ${testCase.status === "active"
            ? "Deaktivieren"
            : "Aktivieren"}
        </button>
      </td>
    </tr>
  `).join("");
}


function addStep(step = {}) {
  const container = document.createElement("div");
  container.className = "test-step";

  container.innerHTML = `
    <div class="test-step-header">
      <strong>Testschritt</strong>
      <button type="button" class="secondary remove-step">
        Entfernen
      </button>
    </div>

    <label>Beschreibung</label>
    <textarea class="step-description" required></textarea>

    <label>Erwartetes Ergebnis</label>
    <textarea class="step-expected-result"></textarea>
  `;

  container.querySelector(".step-description").value =
    step.description || "";

  container.querySelector(".step-expected-result").value =
    step.expected_result || "";

  container.querySelector(".remove-step").addEventListener(
    "click",
    () => container.remove()
  );

  elements.steps.appendChild(container);
}


function collectSteps() {
  return Array.from(
    elements.steps.querySelectorAll(".test-step")
  ).map(container => ({
    description: container.querySelector(
      ".step-description"
    ).value.trim(),

    expected_result: container.querySelector(
      ".step-expected-result"
    ).value.trim(),

    parameters: {}
  }));
}


function renderAssignedRequirements() {
  if (assignedRequirementIds.size === 0) {
    elements.assignedRequirements.textContent =
      "Noch keine Requirements zugeordnet.";
    return;
  }

  elements.assignedRequirements.innerHTML =
    Array.from(assignedRequirementIds).map(requirementId => {
      const requirement = requirements.find(
        item => item.requirement_id === requirementId
      );

      const title = requirement?.title || "Unbekanntes Requirement";

      return `
        <div class="assigned-requirement">
          <span>
            <strong>${escapeHtml(requirementId)}</strong>
            – ${escapeHtml(title)}
          </span>
          <button
            type="button"
            class="secondary"
            data-remove-assigned-requirement="${escapeHtml(requirementId)}"
          >
            Entfernen
          </button>
        </div>
      `;
    }).join("");
}


function renderRequirementPicker() {
  const search = elements.editorRequirementSearch.value
    .trim()
    .toLowerCase();

  const availableRequirements = requirements.filter(requirement =>
    requirement.status === "active" &&
    !assignedRequirementIds.has(requirement.requirement_id) &&
    [
      requirement.requirement_id,
      requirement.title
    ].some(value => String(value || "").toLowerCase().includes(search))
  );

  if (availableRequirements.length === 0) {
    elements.editorRequirementOptions.textContent =
      "Keine passenden Requirements gefunden.";
    return;
  }

  elements.editorRequirementOptions.innerHTML =
    availableRequirements.map(requirement => `
      <button
        type="button"
        class="requirement-picker-option"
        data-add-requirement="${escapeHtml(requirement.requirement_id)}"
      >
        <strong>${escapeHtml(requirement.requirement_id)}</strong>
        – ${escapeHtml(requirement.title)}
      </button>
    `).join("");
}


function openEditor(testCase = null, initialRequirementIds = []) {
  clearMessage();

  elements.form.reset();
  elements.steps.innerHTML = "";

  elements.testCaseId.value = testCase?.test_case_id || "";
  elements.editorTitle.textContent = testCase
    ? `Test Case bearbeiten (${testCase.test_case_id})`
    : "Test Case erstellen";

  const definition = testCase?.definition || {};

  elements.title.value = definition.title || "";
  elements.description.value = definition.description || "";
  elements.objective.value = definition.objective || "";
  elements.preconditions.value = definition.preconditions || "";
  elements.expectedResult.value =
    definition.expected_result || "";

  elements.executionTypeInput.value =
    definition.execution_type || "software";

  assignedRequirementIds = new Set(
    testCase
      ? (testCase.requirement_ids || [])
      : initialRequirementIds
  );

  elements.requirementPicker.hidden = true;
  elements.editorRequirementSearch.value = "";

  renderAssignedRequirements();
  renderRequirementPicker();

  (testCase?.steps || []).forEach(addStep);

  elements.editor.hidden = false;
  elements.editor.scrollIntoView({
    behavior: "smooth",
    block: "start"
  });
}


function closeEditor() {
  elements.editor.hidden = true;
  elements.form.reset();
  elements.steps.innerHTML = "";

  assignedRequirementIds.clear();
  elements.requirementPicker.hidden = true;
  elements.editorRequirementSearch.value = "";

  renderAssignedRequirements();
}


async function saveTestCase(event) {
  event.preventDefault();
  clearMessage();

  const testCaseId = elements.testCaseId.value;

  const definition = {
    title: elements.title.value.trim(),
    description: elements.description.value.trim(),
    objective: elements.objective.value.trim(),
    preconditions: elements.preconditions.value.trim(),
    expected_result: elements.expectedResult.value.trim(),
    execution_type: elements.executionTypeInput.value
  };

  const steps = collectSteps();

  const requirementIds = Array.from(assignedRequirementIds);

  try {
    if (testCaseId) {
      await api(
        `${apiBase}/${encodeURIComponent(testCaseId)}/update`,
        {
          method: "POST",
          body: JSON.stringify({
            changes: definition,
            steps,
            requirement_ids: requirementIds
          })
        }
      );

      showMessage("Test Case wurde aktualisiert.");
    } else {
      await api(apiBase, {
        method: "POST",
        body: JSON.stringify({
          ...definition,
          steps,
          requirement_ids: requirementIds
        })
      });

      showMessage("Test Case wurde erstellt.");
    }

    closeEditor();
    await loadTestCases();
  } catch (error) {
    showMessage(error.message, "error");
  }
}


async function showRequirementDetails(requirementId) {
  const requirement = requirements.find(
    item => item.requirement_id === requirementId
  );

  if (!requirement) {
    showMessage("Requirement wurde nicht gefunden.", "error");
    return;
  }

  const linkedTestCases = testCases.filter(testCase =>
    (testCase.requirement_ids || []).includes(requirementId)
  );

  const fields = [
    ["ID", "requirement_id"],
    ["Titel", "title"],
    ["Beschreibung", "description"],
    ["Nutzen", "rationale"],
    ["Akzeptanzkriterien", "acceptance_criteria"],
    ["Priorität", "priority"],
    ["Verifikationsmethode", "verification_method"],
    ["Status", "status"]
  ];

  renderDetailFields(
    elements.requirementDetailContent,
    fields.map(([label, key]) => [label, requirement[key]])
  );

  const testCaseHtml = linkedTestCases.length
    ? linkedTestCases.map(testCase => `
        <div class="requirement-entry">
          <div class="requirement-info">
            <strong>${escapeHtml(testCase.test_case_id)}</strong>
            <span>${escapeHtml(testCase.definition.title)}</span>
          </div>
          <div class="requirement-actions">
            <small>${escapeHtml(statusLabel(testCase.status))}</small>
            <button
              type="button"
              class="secondary"
              data-linked-test-case="${escapeHtml(testCase.test_case_id)}"
            >
              Details
            </button>
          </div>
        </div>
      `).join("")
    : "<p>Keine Test Cases zugeordnet.</p>";

  elements.requirementDetailContent.insertAdjacentHTML(
    "beforeend",
    `
      <h3>Zugeordnete Test Cases</h3>
      ${testCaseHtml}
    `
  );

  elements.requirementDetails.hidden = false;
  elements.requirementDetails.scrollIntoView({
    behavior: "smooth",
    block: "start"
  });
}


async function showDetails(testCaseId) {
  try {
    const testCase = await api(
      `${apiBase}/${encodeURIComponent(testCaseId)}`
    );

    const definition = testCase.definition;

    const linkedRequirements = (testCase.requirement_ids || [])
      .map(requirementId => requirements.find(
        item => item.requirement_id === requirementId
      ))
      .filter(Boolean);

    const requirementHtml = linkedRequirements.length
      ? linkedRequirements.map(requirement => `
          <div class="requirement-entry">
            <div>
              <strong>${escapeHtml(requirement.requirement_id)}</strong>
              <span>${escapeHtml(requirement.title)}</span>
              <small>${escapeHtml(
                requirement.status === "active" ? "Aktiv" : "Inaktiv"
              )}</small>
            </div>
            <button
              type="button"
              class="secondary"
              data-linked-requirement="${escapeHtml(
                requirement.requirement_id
              )}"
            >
              Details
            </button>
          </div>
        `).join("")
      : "<p>Keine Requirements zugeordnet.</p>";

    const steps = testCase.steps.length
      ? testCase.steps.map((step, index) => `
          <p class="detail-item">
            <strong>Schritt ${index + 1}: </strong>
            ${escapeHtml(step.description)}
          </p>
          <p class="detail-item">
            <strong>Erwartetes Ergebnis: </strong>
            ${escapeHtml(step.expected_result || "–")}
          </p>
        `).join("")
      : "<p>Keine expliziten Testschritte vorhanden.</p>";

    const fields = [
      ["ID", testCase.test_case_id],
      ["Titel", definition.title],
      ["Version", testCase.current_version],
      ["Status", statusLabel(testCase.status)],
      ["Ausführungstyp", typeLabel(definition.execution_type)],
      ["Beschreibung", definition.description],
      ["Testziel", definition.objective],
      ["Vorbedingungen", definition.preconditions || "–"],
      ["Erwartetes Gesamtergebnis", definition.expected_result]
    ];

    renderDetailFields(elements.detailContent, fields);

    elements.detailContent.insertAdjacentHTML(
      "beforeend",
      `
        <h3>Zugeordnete Requirements</h3>
        ${requirementHtml}

        <h3>Testschritte</h3>
        ${steps}
      `
    );

    elements.details.hidden = false;
    elements.details.scrollIntoView({
      behavior: "smooth",
      block: "start"
    });
  } catch (error) {
    showMessage(error.message, "error");
  }
}


function renderDetailFields(container, fields) {
  container.replaceChildren();

  for (const [label, value] of fields) {
    const item = document.createElement("p");
    item.className = "detail-item";

    const strong = document.createElement("strong");
    strong.textContent = `${label}: `;

    item.append(
      strong,
      document.createTextNode(value || "–")
    );

    container.appendChild(item);
  }
}


async function showHistory(testCaseId) {
  try {
    const history = await api(
      `${apiBase}/${encodeURIComponent(testCaseId)}/history`
    );

    if (history.length === 0) {
      elements.historyContent.innerHTML =
        "<p>Keine Versionshistorie vorhanden.</p>";
    } else {
      elements.historyContent.innerHTML = history.map(version => `
        <div class="history-entry">
          <h3>Version ${escapeHtml(version.version)}</h3>
          <p><strong>Titel:</strong>
            ${escapeHtml(version.title)}</p>
          <p><strong>Beschreibung:</strong>
            ${escapeHtml(version.description)}</p>
          <p><strong>Testziel:</strong>
            ${escapeHtml(version.objective)}</p>
          <p><strong>Erwartetes Ergebnis:</strong>
            ${escapeHtml(version.expected_result)}</p>
          <p><strong>Ausführungstyp:</strong>
            ${escapeHtml(typeLabel(version.execution_type))}</p>
          <p><strong>Erstellt am:</strong>
            ${escapeHtml(version.created_at)}</p>
          <p><strong>Erstellt durch:</strong>
            ${escapeHtml(version.created_by)}</p>
          ${version.steps.length
            ? `<strong>Testschritte</strong>
               <ol>
                 ${version.steps.map(step => `
                   <li>
                     ${escapeHtml(step.description)}
                     ${step.expected_result
                       ? `<br>Erwartet: ${escapeHtml(
                           step.expected_result
                         )}`
                       : ""}
                   </li>
                 `).join("")}
               </ol>`
            : "<p>Keine expliziten Testschritte.</p>"}
        </div>
      `).join("");
    }

    elements.history.hidden = false;
    elements.history.scrollIntoView({
      behavior: "smooth",
      block: "start"
    });
  } catch (error) {
    showMessage(error.message, "error");
  }
}


async function toggleStatus(testCaseId) {
  const testCase = testCases.find(
    item => item.test_case_id === testCaseId
  );

  if (!testCase) {
    return;
  }

  const activating = testCase.status === "inactive";

  const action = activating ? "reactivate" : "deactivate";

  if (!confirm(
    `Test Case ${testCaseId} wirklich ${
      activating ? "aktivieren" : "deaktivieren"
    }?`
  )) {
    return;
  }

  try {
    await api(
      `${apiBase}/${encodeURIComponent(testCaseId)}/${action}`,
      {
        method: "POST"
      }
    );

    showMessage(
      `Test Case ${testCaseId} wurde ${
        activating ? "aktiviert" : "deaktiviert"
      }.`
    );

    await loadTestCases();
  } catch (error) {
    showMessage(error.message, "error");
  }
}


// Event-Handler

elements.createButton.addEventListener("click", () => {
  openEditor();
});

elements.addStep.addEventListener("click", () => {
  addStep();
});

elements.cancelButton.addEventListener("click", closeEditor);

elements.form.addEventListener("submit", saveTestCase);

elements.search.addEventListener("input", renderTestCases);
elements.executionType.addEventListener("change", renderTestCases);
elements.status.addEventListener("change", renderTestCases);

elements.list.addEventListener("click", event => {
  const button = event.target.closest("button[data-action]");

  if (!button) {
    return;
  }

  const testCaseId = button.dataset.id;

  switch (button.dataset.action) {
    case "details":
      showDetails(testCaseId);
      break;

    case "edit": {
      const testCase = testCases.find(
        item => item.test_case_id === testCaseId
      );

      if (testCase) {
        openEditor(testCase);
      }
      break;
    }

    case "history":
      showHistory(testCaseId);
      break;

    case "toggle-status":
      toggleStatus(testCaseId);
      break;
  }
});


elements.requirementList.addEventListener("change", event => {
  const checkbox = event.target.closest(
    "input[data-requirement-select]"
  );

  if (!checkbox) {
    return;
  }

  const requirementId = checkbox.dataset.requirementSelect;

  if (checkbox.checked) {
    selectedRequirementIds.add(requirementId);
  } else {
    selectedRequirementIds.delete(requirementId);
  }

  updateRequirementSelectionButton();
});

elements.requirementList.addEventListener("click", event => {
  const button = event.target.closest(
    "button[data-requirement-details]"
  );

  if (button) {
    showRequirementDetails(button.dataset.requirementDetails);
  }
});

elements.inactiveRequirementList.addEventListener("click", event => {
  const button = event.target.closest(
    "button[data-requirement-details]"
  );

  if (button) {
    showRequirementDetails(button.dataset.requirementDetails);
  }
});

elements.requirementSearch.addEventListener("input", () => {
  renderRequirementCoverage();
});

elements.createFromSelectedRequirements.addEventListener("click", () => {
  if (selectedRequirementIds.size === 0) {
    return;
  }

  openEditor(null, [...selectedRequirementIds]);
  selectedRequirementIds.clear();
  updateRequirementSelectionButton();
  renderRequirementCoverage();
});

elements.toggleRequirements.addEventListener("click", () => {
  const container = document.getElementById(
    "requirement-list-container"
  );

  container.hidden = !container.hidden;
  elements.toggleRequirements.textContent = container.hidden
    ? "Requirements anzeigen"
    : "Requirements ausblenden";
});

elements.closeRequirementDetails.addEventListener("click", () => {
  elements.requirementDetails.hidden = true;
});

elements.requirementDetailContent.addEventListener("click", event => {
  const testCaseButton = event.target.closest(
    "button[data-linked-test-case]"
  );

  if (testCaseButton) {
    showDetails(testCaseButton.dataset.linkedTestCase);
  }
});


elements.detailContent.addEventListener("click", event => {
  const button = event.target.closest(
    "button[data-linked-requirement]"
  );

  if (button) {
    showRequirementDetails(button.dataset.linkedRequirement);
  }
});


elements.openRequirementPicker.addEventListener("click", () => {
  elements.requirementPicker.hidden = false;
  elements.editorRequirementSearch.value = "";
  renderRequirementPicker();
  elements.editorRequirementSearch.focus();
});

elements.closeRequirementPicker.addEventListener("click", () => {
  elements.requirementPicker.hidden = true;
});

elements.editorRequirementSearch.addEventListener("input", () => {
  renderRequirementPicker();
});

elements.editorRequirementOptions.addEventListener("click", event => {
  const button = event.target.closest(
    "button[data-add-requirement]"
  );

  if (!button) {
    return;
  }

  assignedRequirementIds.add(button.dataset.addRequirement);

  renderAssignedRequirements();
  renderRequirementPicker();
});

elements.assignedRequirements.addEventListener("click", event => {
  const button = event.target.closest(
    "button[data-remove-assigned-requirement]"
  );

  if (!button) {
    return;
  }

  assignedRequirementIds.delete(
    button.dataset.removeAssignedRequirement
  );

  renderAssignedRequirements();
  renderRequirementPicker();
});


// Initialisierung

Promise.all([
  loadTestCases(),
  loadRequirements()
]);
