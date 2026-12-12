
"use strict";

const suiteGenerationProjectId = document.body.dataset.projectId;
const suiteGenerationCsrfToken = document.querySelector(
  'meta[name="csrf-token"]'
).content;

const suiteGenerationApi =
  `/test-suite-generation/api/${encodeURIComponent(suiteGenerationProjectId)}`;

const suiteGenerationTestCasesApi =
  `/test-cases/api/${encodeURIComponent(suiteGenerationProjectId)}`;

const suiteGenerationElements = {
  generate: document.getElementById("generate-test-suites"),
  status: document.getElementById("ai-suite-status"),
  results: document.getElementById("ai-suite-results"),
  suggestions: document.getElementById("ai-suite-suggestions"),
  unassigned: document.getElementById("ai-suite-unassigned"),
  unassignedList: document.getElementById("ai-suite-unassigned-list"),
  accept: document.getElementById("accept-test-suites"),
  discard: document.getElementById("discard-test-suggestions")
};

let suiteSuggestions = [];
let unassignedTestCaseIds = [];
let suiteGenerationTestCaseLookup = new Map();


async function suiteGenerationRequest(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: {
      ...(options.body ? {
        "Content-Type": "application/json"
      } : {}),
      ...(options.method ? {
        "X-CSRF-Token": suiteGenerationCsrfToken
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


function showSuiteGenerationStatus(message, type = "success") {
  suiteGenerationElements.status.textContent = message;
  suiteGenerationElements.status.className = type;
}


function clearSuiteGenerationStatus() {
  suiteGenerationElements.status.textContent = "";
  suiteGenerationElements.status.className = "";
}


function getTestCaseLabel(testCaseId) {
  const testCase = suiteGenerationTestCaseLookup.get(testCaseId);

  if (!testCase) {
    return testCaseId;
  }

  return `${testCaseId} – ${testCase.definition?.title || "Ohne Titel"}`;
}


async function loadSuiteGenerationTestCases() {
  const data = await suiteGenerationRequest(
    `${suiteGenerationTestCasesApi}?include_inactive=true`
  );

  suiteGenerationTestCaseLookup = new Map(
    (data.test_cases || []).map(testCase => [
      testCase.test_case_id,
      testCase
    ])
  );
}


function renderSuiteSuggestions() {
  const container = suiteGenerationElements.suggestions;
  container.replaceChildren();

  suiteSuggestions.forEach((suite, index) => {
    const card = document.createElement("article");
    card.className = "ai-suite-card";

    const header = document.createElement("div");
    header.className = "ai-suite-card-header";

    const label = document.createElement("label");
    label.className = "ai-suite-selection";

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = true;
    checkbox.dataset.suiteIndex = String(index);

    const title = document.createElement("strong");
    title.textContent = suite.title;

    label.append(checkbox, title);
    header.append(label);

    const description = document.createElement("p");
    description.textContent = suite.description;

    const rationale = document.createElement("p");
    rationale.className = "ai-suite-rationale";
    rationale.textContent = `Begründung: ${suite.rationale}`;

    const caseHeading = document.createElement("h4");
    caseHeading.textContent =
      `Enthaltene Test Cases (${suite.test_case_ids.length})`;

    const caseList = document.createElement("ul");

    suite.test_case_ids.forEach(testCaseId => {
      const item = document.createElement("li");
      item.textContent = getTestCaseLabel(testCaseId);
      caseList.append(item);
    });

    card.append(
      header,
      description,
      rationale,
      caseHeading,
      caseList
    );

    container.append(card);
  });

  renderUnassignedTestCases();
  updateAcceptButton();
}


function renderUnassignedTestCases() {
  const container = suiteGenerationElements.unassignedList;
  container.replaceChildren();

  const section = suiteGenerationElements.unassigned;

  section.hidden = unassignedTestCaseIds.length === 0;

  unassignedTestCaseIds.forEach(testCaseId => {
    const item = document.createElement("li");
    item.textContent = getTestCaseLabel(testCaseId);
    container.append(item);
  });
}


function getSelectedSuiteSuggestions() {
  const selected = suiteGenerationElements.suggestions.querySelectorAll(
    'input[data-suite-index]:checked'
  );

  return Array.from(selected)
    .map(checkbox => suiteSuggestions[Number(checkbox.dataset.suiteIndex)])
    .filter(Boolean);
}


function updateAcceptButton() {
  suiteGenerationElements.accept.disabled =
    getSelectedSuiteSuggestions().length === 0;
}


async function generateSuiteSuggestions() {
  clearSuiteGenerationStatus();

  suiteGenerationElements.generate.disabled = true;
  suiteGenerationElements.results.hidden = true;

  try {
    await loadSuiteGenerationTestCases();

    const result = await suiteGenerationRequest(
      `${suiteGenerationApi}/generate`,
      {
        method: "POST",
        body: JSON.stringify({})
      }
    );

    suiteSuggestions = result.suites || [];
    unassignedTestCaseIds =
      result.unassigned_test_case_ids || [];

    if (suiteSuggestions.length === 0) {
      showSuiteGenerationStatus(
        "Die KI hat keine sinnvollen Test Suite Gruppierungen vorgeschlagen.",
        "error"
      );
      return;
    }

    renderSuiteSuggestions();

    suiteGenerationElements.results.hidden = false;

    showSuiteGenerationStatus(
      `${suiteSuggestions.length} Test Suite Vorschläge aus ${result.test_case_count} aktiven Test Cases erstellt.`
    );

  } catch (error) {
    showSuiteGenerationStatus(error.message, "error");
  } finally {
    suiteGenerationElements.generate.disabled = false;
  }
}


async function acceptSuiteSuggestions() {
  const selectedSuites = getSelectedSuiteSuggestions();

  if (selectedSuites.length === 0) {
    return;
  }

  const confirmed = window.confirm(
    `${selectedSuites.length} vorgeschlagene Test Suites übernehmen?`
  );

  if (!confirmed) {
    return;
  }

  suiteGenerationElements.accept.disabled = true;

  try {
    const result = await suiteGenerationRequest(
      `${suiteGenerationApi}/accept`,
      {
        method: "POST",
        body: JSON.stringify({
          suites: selectedSuites
        })
      }
    );

    showSuiteGenerationStatus(
      `${result.created_count} Test Suites wurden übernommen.`
    );

    suiteSuggestions = [];
    unassignedTestCaseIds = [];
    suiteGenerationElements.results.hidden = true;

    // Aktualisiert auch die bestehende Suite-Liste.
    window.location.reload();

  } catch (error) {
    showSuiteGenerationStatus(error.message, "error");
    updateAcceptButton();
  }
}


function discardSuiteSuggestions() {
  suiteSuggestions = [];
  unassignedTestCaseIds = [];

  suiteGenerationElements.suggestions.replaceChildren();
  suiteGenerationElements.unassignedList.replaceChildren();
  suiteGenerationElements.results.hidden = true;

  clearSuiteGenerationStatus();
}


suiteGenerationElements.generate.addEventListener(
  "click",
  generateSuiteSuggestions
);

suiteGenerationElements.accept.addEventListener(
  "click",
  acceptSuiteSuggestions
);

suiteGenerationElements.discard.addEventListener(
  "click",
  discardSuiteSuggestions
);

suiteGenerationElements.suggestions.addEventListener(
  "change",
  updateAcceptButton
);
