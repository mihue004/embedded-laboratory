
"use strict";

const aiProjectId = document.body.dataset.projectId;
const aiCsrfToken = document.querySelector(
  'meta[name="csrf-token"]'
).content;

const aiApiBase =
  `/test-case-generation/api/${encodeURIComponent(aiProjectId)}`;

const aiElements = {
  generateButton: document.getElementById("generate-test-cases-with-ai"),
  manualButton: document.getElementById("create-from-selected-requirements"),
  panel: document.getElementById("ai-test-case-suggestions"),
  closeButton: document.getElementById("close-ai-suggestions"),
  status: document.getElementById("ai-generation-status"),
  list: document.getElementById("ai-suggestion-list"),
};

let aiSuggestions = [];

async function aiApi(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": aiCsrfToken,
    },
    body: JSON.stringify(body),
  });

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    throw new Error(data.error || `Serverfehler (${response.status}).`);
  }

  return data;
}

function getSelectedRequirementIds() {
  return [
    ...document.querySelectorAll(
      '#requirement-list input[data-requirement-select]:checked'
    )
  ].map(input => input.dataset.requirementSelect);
}

function updateAiButton() {
  aiElements.generateButton.disabled =
    getSelectedRequirementIds().length === 0;
}

function setAiStatus(message, isError = false) {
  aiElements.status.textContent = message;
  aiElements.status.classList.toggle("error", isError);
}

function createField(labelText, name, value, multiline = false) {
  const wrapper = document.createElement("div");
  wrapper.className = "ai-suggestion-field";

  const label = document.createElement("label");
  label.textContent = labelText;

  const field = document.createElement(
    multiline ? "textarea" : "input"
  );

  if (!multiline) {
    field.type = "text";
  }

  field.dataset.field = name;
  field.value = value || "";
  label.appendChild(field);
  wrapper.appendChild(label);

  return wrapper;
}

function createExecutionTypeField(value) {
  const wrapper = document.createElement("div");
  wrapper.className = "ai-suggestion-field";

  const label = document.createElement("label");
  label.textContent = "Ausführungstyp";

  const select = document.createElement("select");
  select.dataset.field = "execution_type";

  [
    ["software", "Software"],
    ["hardware", "Hardware"],
    ["manual", "Manuell"],
  ].forEach(([type, text]) => {
    const option = document.createElement("option");
    option.value = type;
    option.textContent = text;
    select.appendChild(option);
  });

  select.value = value;
  label.appendChild(select);
  wrapper.appendChild(label);

  return wrapper;
}

function createStepEditor(step, index) {
  const wrapper = document.createElement("div");
  wrapper.className = "ai-suggestion-step";

  const heading = document.createElement("h4");
  heading.textContent = `Testschritt ${index + 1}`;
  wrapper.appendChild(heading);

  const description = createField(
    "Beschreibung",
    `step-description-${index}`,
    step.description,
    true
  );

  description.querySelector("[data-field]").dataset.stepField =
    "description";

  const expected = createField(
    "Erwartetes Ergebnis",
    `step-expected-${index}`,
    step.expected_result,
    true
  );

  expected.querySelector("[data-field]").dataset.stepField =
    "expected_result";

  wrapper.append(description, expected);
  return wrapper;
}

function renderSuggestion(suggestion, index) {
  const card = document.createElement("article");
  card.className = "ai-suggestion-card";
  card.dataset.index = index;

  const heading = document.createElement("h3");
  heading.textContent = `Vorschlag ${index + 1}`;

  const fields = document.createElement("div");
  fields.className = "ai-suggestion-fields";

  fields.append(
    createField("Titel", "title", suggestion.title),
    createField("Beschreibung", "description", suggestion.description, true),
    createField("Testziel", "objective", suggestion.objective, true),
    createField("Vorbedingungen", "preconditions", suggestion.preconditions, true),
    createField(
      "Erwartetes Gesamtergebnis",
      "expected_result",
      suggestion.expected_result,
      true
    ),
    createExecutionTypeField(suggestion.execution_type)
  );

  const requirementInfo = document.createElement("p");
  requirementInfo.className = "ai-requirement-info";
  requirementInfo.textContent =
    `Zugeordnete Requirements: ${suggestion.requirement_ids.join(", ")}`;

  const stepsHeading = document.createElement("h4");
  stepsHeading.textContent = "Testschritte";

  const steps = document.createElement("div");
  steps.className = "ai-suggestion-steps";

  (suggestion.steps || []).forEach((step, stepIndex) => {
    steps.appendChild(createStepEditor(step, stepIndex));
  });

  const actions = document.createElement("div");
  actions.className = "ai-suggestion-actions";

  const acceptButton = document.createElement("button");
  acceptButton.type = "button";
  acceptButton.dataset.action = "accept";
  acceptButton.textContent = "Vorschlag annehmen";

  const discardButton = document.createElement("button");
  discardButton.type = "button";
  discardButton.dataset.action = "discard";
  discardButton.className = "secondary";
  discardButton.textContent = "Verwerfen";

  actions.append(acceptButton, discardButton);
  card.append(heading, fields, requirementInfo, stepsHeading, steps, actions);

  return card;
}

function renderSuggestions() {
  aiElements.list.replaceChildren();

  aiSuggestions.forEach((suggestion, index) => {
    aiElements.list.appendChild(
      renderSuggestion(suggestion, index)
    );
  });

  if (aiSuggestions.length === 0) {
    setAiStatus("Keine offenen Vorschläge vorhanden.");
  }
}

async function generateSuggestions() {
  const requirementIds = getSelectedRequirementIds();

  if (requirementIds.length === 0) {
    return;
  }

  aiElements.generateButton.disabled = true;
  aiElements.panel.hidden = false;
  aiElements.list.replaceChildren();
  aiSuggestions = [];

  setAiStatus("Die KI erstellt Test-Case-Vorschläge …");

  try {
    const data = await aiApi(
      `${aiApiBase}/generate`,
      { requirement_ids: requirementIds }
    );

    aiSuggestions = data.test_cases || [];
    renderSuggestions();

    setAiStatus(
      `${aiSuggestions.length} Vorschläge wurden erstellt. ` +
      "Bitte prüfe sie vor der Übernahme."
    );
  } catch (error) {
    setAiStatus(error.message, true);
  } finally {
    updateAiButton();
  }
}

function collectSuggestion(card, original) {
  const suggestion = {
    ...original,
    steps: original.steps.map(step => ({ ...step })),
  };

  card.querySelectorAll("[data-field]").forEach(field => {
    const name = field.dataset.field;

    if (name && !name.startsWith("step-")) {
      suggestion[name] = field.value.trim();
    }
  });

  card.querySelectorAll("[data-step-field]").forEach(field => {
    const stepWrapper = field.closest(".ai-suggestion-step");
    const stepIndex = [
      ...card.querySelectorAll(".ai-suggestion-step")
    ].indexOf(stepWrapper);

    if (stepIndex >= 0 && suggestion.steps[stepIndex]) {
      suggestion.steps[stepIndex][field.dataset.stepField] =
        field.value.trim();
    }
  });

  return suggestion;
}

async function acceptSuggestion(card, index) {
  const original = aiSuggestions[index];

  if (!original) {
    return;
  }

  const suggestion = collectSuggestion(card, original);

  if (
    !suggestion.title ||
    !suggestion.description ||
    !suggestion.objective ||
    !suggestion.expected_result ||
    suggestion.steps.some(
      step => !step.description || !step.expected_result
    )
  ) {
    setAiStatus(
      "Bitte fülle alle Pflichtfelder und Testschritte aus.",
      true
    );
    return;
  }

  const button = card.querySelector('[data-action="accept"]');
  button.disabled = true;
  setAiStatus("Test Case wird gespeichert …");

  try {
    await aiApi(`${aiApiBase}/accept`, {
        selected_requirement_ids: original.requirement_ids,
        suggestion,
    });

    aiSuggestions.splice(index, 1);
    renderSuggestions();

    setAiStatus("Test Case wurde übernommen.");

    // Die normale Test-Case-Liste mit dem neuen Eintrag laden.
    window.location.reload();
  } catch (error) {
    setAiStatus(error.message, true);
    button.disabled = false;
  }
}

aiElements.generateButton.addEventListener(
  "click",
  generateSuggestions
);

aiElements.closeButton.addEventListener("click", () => {
  aiElements.panel.hidden = true;
});

document.getElementById("requirement-list").addEventListener(
  "change",
  updateAiButton
);

aiElements.list.addEventListener("click", event => {
  const button = event.target.closest("button[data-action]");

  if (!button) {
    return;
  }

  const card = button.closest(".ai-suggestion-card");
  const index = Number(card.dataset.index);

  if (button.dataset.action === "accept") {
    acceptSuggestion(card, index);
  }

  if (button.dataset.action === "discard") {
    aiSuggestions.splice(index, 1);
    renderSuggestions();
  }
});

updateAiButton();
