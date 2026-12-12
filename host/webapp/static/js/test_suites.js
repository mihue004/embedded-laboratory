"use strict";

const projectId = document.body.dataset.projectId;
const csrfToken = document.querySelector(
  'meta[name="csrf-token"]'
).content;

const suitesApi = `/test-suites/api/${encodeURIComponent(projectId)}`;
const testCasesApi = `/test-cases/api/${encodeURIComponent(projectId)}`;

const elements = {
  list: document.getElementById("test-suite-list"),
  search: document.getElementById("suite-search"),
  statusFilter: document.getElementById("filter-suite-status"),
  statusMessage: document.getElementById("status-message"),

  createButton: document.getElementById("create-test-suite"),
  editor: document.getElementById("test-suite-editor"),
  editorTitle: document.getElementById("editor-title"),
  form: document.getElementById("test-suite-form"),
  suiteId: document.getElementById("test-suite-id"),
  title: document.getElementById("test-suite-title"),
  description: document.getElementById("test-suite-description"),
  cancelButton: document.getElementById("cancel-test-suite"),

  availableTestCases: document.getElementById("available-test-cases"),
  addTestCase: document.getElementById("add-test-case"),
  assignedTestCases: document.getElementById("assigned-test-cases")
};

let testSuites = [];
let testCases = [];
let currentSuite = null;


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


function createCell(value) {
  const cell = document.createElement("td");
  cell.textContent = value ?? "";
  return cell;
}


function createButton(label, callback, className = "secondary") {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.className = className;
  button.addEventListener("click", callback);
  return button;
}


function suiteUrl(suiteId, action = "") {
  const base = `${suitesApi}/${encodeURIComponent(suiteId)}`;
  return action ? `${base}/${action}` : base;
}


async function loadData() {
  const [suiteData, testCaseData] = await Promise.all([
    api(suitesApi),
    api(`${testCasesApi}?include_inactive=true`)
  ]);

  testSuites = suiteData.test_suites || [];
  testCases = (testCaseData.test_cases || []).map(testCase => ({
    ...testCase,
    title: testCase.definition?.title || "Ohne Titel"
  }));

  renderSuites();
  renderAvailableTestCases();
}


function renderSuites() {
  const search = elements.search.value.trim().toLowerCase();
  const status = elements.statusFilter.value;

  const filtered = testSuites.filter(suite => {
    const matchesSearch = [
      suite.suite_id,
      suite.title,
      suite.description
    ].some(value =>
      String(value ?? "").toLowerCase().includes(search)
    );

    const matchesStatus =
      status === "all" || suite.status === status;

    return matchesSearch && matchesStatus;
  });

  elements.list.replaceChildren();

  if (filtered.length === 0) {
    const row = document.createElement("tr");
    const cell = createCell("Keine Test Suites gefunden.");
    cell.colSpan = 6;
    row.append(cell);
    elements.list.append(row);
    return;
  }

  filtered.forEach(suite => {
    const row = document.createElement("tr");

    row.append(
      createCell(suite.suite_id),
      createCell(suite.title),
      createCell(String((suite.test_cases || []).length)),
      createCell(suite.status === "active" ? "Aktiv" : "Inaktiv"),
      createCell(suite.created_by === "ai" ? "KI" : "Manuell")
    );

    const actions = document.createElement("td");

    actions.append(
      createButton("Bearbeiten", () => {
        openEditor(suite);
      })
    );

    if (suite.status === "active") {
      actions.append(
        createButton("Deaktivieren", () => {
          changeSuiteStatus(suite, "deactivate");
        })
      );
    } else {
      actions.append(
        createButton("Reaktivieren", () => {
          changeSuiteStatus(suite, "reactivate");
        })
      );
    }

    row.append(actions);
    elements.list.append(row);
  });
}


function renderAvailableTestCases() {
  const assignedIds = new Set(
    (currentSuite?.test_cases || []).map(
      testCase => testCase.test_case_id
    )
  );

  elements.availableTestCases.replaceChildren();

  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = "Test Case auswählen …";
  elements.availableTestCases.append(placeholder);

  testCases
    .filter(testCase => !assignedIds.has(testCase.test_case_id))
    .forEach(testCase => {
      const option = document.createElement("option");
      option.value = testCase.test_case_id;

      const statusLabel =
        testCase.status === "inactive" ? " (Inaktiv)" : "";

      option.textContent =
        `${testCase.test_case_id} – ${testCase.title}${statusLabel}`;

      elements.availableTestCases.append(option);
    });

  elements.addTestCase.disabled = !currentSuite;
}


function renderAssignedTestCases() {
  elements.assignedTestCases.replaceChildren();

  const assigned = currentSuite?.test_cases || [];

  if (assigned.length === 0) {
    const row = document.createElement("tr");
    const cell = createCell("Keine Test Cases zugeordnet.");
    cell.colSpan = 5;
    row.append(cell);
    elements.assignedTestCases.append(row);
    return;
  }

  assigned.forEach((testCase, index) => {
    const row = document.createElement("tr");

    row.append(
      createCell(String(testCase.position)),
      createCell(testCase.test_case_id),
      createCell(testCase.title),
      createCell(
        testCase.status === "active" ? "Aktiv" : "Inaktiv"
      )
    );

    const actions = document.createElement("td");

    const upButton = createButton("↑", () => {
      moveTestCase(index, -1);
    });
    upButton.disabled = index === 0;
    upButton.title = "Nach oben verschieben";

    const downButton = createButton("↓", () => {
      moveTestCase(index, 1);
    });
    downButton.disabled = index === assigned.length - 1;
    downButton.title = "Nach unten verschieben";

    actions.append(
      upButton,
      downButton,
      createButton("Entfernen", () => {
        removeTestCase(testCase.test_case_id);
      })
    );

    row.append(actions);
    elements.assignedTestCases.append(row);
  });
}


function openEditor(suite = null) {
  currentSuite = suite
    ? structuredClone(suite)
    : null;

  elements.suiteId.value = suite?.suite_id || "";
  elements.title.value = suite?.title || "";
  elements.description.value = suite?.description || "";

  elements.editorTitle.textContent = suite
    ? `Test Suite bearbeiten: ${suite.suite_id}`
    : "Test Suite erstellen";

  elements.editor.hidden = false;

  renderAssignedTestCases();
  renderAvailableTestCases();

  elements.editor.scrollIntoView({
    behavior: "smooth",
    block: "start"
  });
}


function closeEditor() {
  currentSuite = null;
  elements.form.reset();
  elements.suiteId.value = "";
  elements.editor.hidden = true;

  renderAssignedTestCases();
  renderAvailableTestCases();
}


async function saveSuite(event) {
  event.preventDefault();
  clearMessage();

  const title = elements.title.value.trim();
  const description = elements.description.value.trim();

  try {
    let suite;

    if (currentSuite) {
      suite = await api(
        suiteUrl(currentSuite.suite_id, "update"),
        {
          method: "POST",
          body: JSON.stringify({
            changes: { title, description }
          })
        }
      );

      showMessage("Test Suite wurde gespeichert.");
    } else {
      suite = await api(suitesApi, {
        method: "POST",
        body: JSON.stringify({ title, description })
      });

      showMessage(
        "Test Suite wurde erstellt. Jetzt können Test Cases zugeordnet werden."
      );
    }

    await loadData();

    const updatedSuite = testSuites.find(
      item => item.suite_id === suite.suite_id
    );

    openEditor(updatedSuite || suite);
  } catch (error) {
    showMessage(error.message, "error");
  }
}


async function addTestCase() {
  if (!currentSuite) {
    return;
  }

  const testCaseId = elements.availableTestCases.value;

  if (!testCaseId) {
    showMessage("Bitte zuerst einen Test Case auswählen.", "error");
    return;
  }

  try {
    currentSuite = await api(
      suiteUrl(currentSuite.suite_id, "test-cases"),
      {
        method: "POST",
        body: JSON.stringify({
          test_case_id: testCaseId
        })
      }
    );

    await loadData();
    openEditor(currentSuite);
    showMessage("Test Case wurde zugeordnet.");
  } catch (error) {
    showMessage(error.message, "error");
  }
}


async function removeTestCase(testCaseId) {
  if (!currentSuite) {
    return;
  }

  try {
    currentSuite = await api(
      suiteUrl(
        currentSuite.suite_id,
        "test-cases/remove"
      ),
      {
        method: "POST",
        body: JSON.stringify({
          test_case_id: testCaseId
        })
      }
    );

    await loadData();
    openEditor(currentSuite);
    showMessage("Test Case wurde entfernt.");
  } catch (error) {
    showMessage(error.message, "error");
  }
}


async function moveTestCase(index, direction) {
  if (!currentSuite) {
    return;
  }

  const assigned = [...currentSuite.test_cases];
  const targetIndex = index + direction;

  if (targetIndex < 0 || targetIndex >= assigned.length) {
    return;
  }

  [
    assigned[index],
    assigned[targetIndex]
  ] = [
    assigned[targetIndex],
    assigned[index]
  ];

  try {
    currentSuite = await api(
      suiteUrl(currentSuite.suite_id, "reorder"),
      {
        method: "POST",
        body: JSON.stringify({
          test_case_ids: assigned.map(
            testCase => testCase.test_case_id
          )
        })
      }
    );

    await loadData();
    openEditor(currentSuite);
    showMessage("Reihenfolge wurde gespeichert.");
  } catch (error) {
    showMessage(error.message, "error");
  }
}


async function changeSuiteStatus(suite, action) {
  const question = action === "deactivate"
    ? "Test Suite wirklich deaktivieren?"
    : "Test Suite wieder aktivieren?";

  if (!window.confirm(question)) {
    return;
  }

  try {
    await api(suiteUrl(suite.suite_id, action), {
      method: "POST"
    });

    await loadData();

    showMessage(
      action === "deactivate"
        ? "Test Suite wurde deaktiviert."
        : "Test Suite wurde reaktiviert."
    );

    if (currentSuite?.suite_id === suite.suite_id) {
      closeEditor();
    }
  } catch (error) {
    showMessage(error.message, "error");
  }
}


elements.createButton.addEventListener("click", () => {
  clearMessage();
  openEditor();
});

elements.cancelButton.addEventListener("click", () => {
  closeEditor();
  clearMessage();
});

elements.form.addEventListener("submit", saveSuite);
elements.addTestCase.addEventListener("click", addTestCase);

elements.search.addEventListener("input", renderSuites);
elements.statusFilter.addEventListener("change", renderSuites);


loadData().catch(error => {
  showMessage(error.message, "error");
});