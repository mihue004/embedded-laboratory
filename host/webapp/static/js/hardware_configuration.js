
(() => {
  const root = document.getElementById("hardware-configuration");
  if (!root) return;

  const projectId = root.dataset.projectId;
  const startButton = document.getElementById("start-hardware-analysis");
  const status = document.getElementById("hardware-analysis-status");
  const results = document.getElementById("hardware-analysis-results");
  const csrfToken = document.querySelector(
    'meta[name="csrf-token"]'
  )?.content;

  let analysis = null;
  let plan = null;

  async function post(url, payload) {
    if (!csrfToken) {
      throw new Error("CSRF-Token fehlt.");
    }

    const response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: payload === undefined ? undefined : JSON.stringify(payload),
    });

    const contentType = response.headers.get("content-type") || "";
    const data = contentType.includes("application/json")
      ? await response.json()
      : { error: await response.text() };

    if (!response.ok) {
      throw new Error(data.error || `HTTP ${response.status}`);
    }

    return data;
  }

  function element(tag, value, className) {
    const node = document.createElement(tag);
    if (value !== undefined) node.textContent = value;
    if (className) node.className = className;
    return node;
  }

  function addField(parent, labelText, control) {
    const label = element("label");
    label.append(element("span", labelText), control);
    parent.append(label);
  }

  function renderAnalysis(signalResult, planResult) {
    results.replaceChildren();

    const signals = analysis.signals || [];
    const buses = analysis.buses || [];
    const busNames = new Map(
      buses.map(bus => [bus.bus_id, bus.name])
    );

    const findings = element("section");
    findings.append(element("h3", "KI-Analyse"));

    for (const finding of signalResult.findings || []) {
      findings.append(
        element(
          "p",
          `${finding.severity || ""}: ${finding.message || finding.description || JSON.stringify(finding)}`
        )
      );
    }

    findings.append(
      element("p", `${signals.length} Signale, ${buses.length} Busse`)
    );
    results.append(findings);

    const overview = element("section");
    overview.append(element("h3", "Ressourcenplanung"));

    for (const device of plan.devices || []) {
      overview.append(
        element("p", `${device.device_id}: ${device.required_gpio_count} GPIOs`)
      );
    }

    results.append(overview);

    const form = element("form");
    form.id = "hardware-assignment-form";
    form.append(element("h3", "GPIO- und DUT-Zuordnung"));

    const signalMap = new Map(
      signals.map(signal => [signal.signal_id, signal])
    );

    for (const assignment of plan.assignments || []) {
      const signal = signalMap.get(assignment.signal_id) || {};
      const functionName = assignment.function_name || "GPIO";
      const isAdc = functionName === "adc_input";

      const fieldset = element("fieldset");
      fieldset.append(
        element(
          "legend",
          `${signal.name || `Signal ${assignment.signal_id}`} – ${functionName}`
        )
      );

      fieldset.append(
        element(
          "p",
          [
            `Gerät: ${assignment.device_id}`,
            `Richtung: ${signal.direction || "unbekannt"}`,
            `Signaltyp: ${signal.signal_type || "unbekannt"}`,
            `Bus: ${busNames.get(assignment.bus_id) || "–"}`,
          ].join(" | ")
        )
      );

      const gpio = element("select");
      gpio.required = true;
      gpio.name = `gpio-${assignment.signal_id}`;

      const gpioOptions = isAdc
        ? [26, 27, 28]
        : Array.from({ length: 26 }, (_, index) => index);

      for (const number of gpioOptions) {
        const option = element("option", `GPIO ${number}`);
        option.value = String(number);
        gpio.append(option);
      }

      addField(fieldset, "Pico-GPIO", gpio);

      const dutPin = element("input");
      dutPin.type = "text";
      dutPin.required = true;
      dutPin.value = signal.dut_pin || assignment.dut_pin || "";
      dutPin.placeholder = "z. B. J1.3";
      addField(fieldset, "DUT-Pin", dutPin);

      const notes = element("input");
      notes.type = "text";
      notes.placeholder = "Optionale Hinweise";
      addField(fieldset, "Hinweise", notes);

      fieldset.dataset.signalId = String(assignment.signal_id);
      fieldset.dataset.deviceId = assignment.device_id;
      form.append(fieldset);
    }

    const submit = element("button", "Konfigurationsentwurf erstellen");
    submit.type = "submit";
    form.append(submit);

    form.addEventListener("submit", createConfiguration);
    results.append(form);
  }

  function renderConfigurationWorkflow(configId, configuration, release = null) {
    const output = element("section");
    output.append(element("h3", "Konfigurationsentwurf erstellt"));
    output.append(element("p", `Konfiguration: ${configId}`));

    output.append(
      element(
        "p",
        release
          ? `Diese Konfiguration wurde am ${release.approved_at} freigegeben.`
          : "Die Konfiguration ist gespeichert, aber noch nicht freigegeben."
      )
    );

    const assignments = configuration.pin_assignments || [];
    const connections = configuration.connections || [];
    const signals = new Map(
      (analysis.signals || []).map(signal => [
        signal.signal_id,
        signal,
      ])
    );

    const connectionMap = new Map(
      connections.map(connection => [
        connection.signal_id,
        connection,
      ])
    );

    const table = element("table");
    const header = element("thead");
    const headerRow = element("tr");

    for (const heading of [
      "Signal",
      "Pico-Gerät",
      "GPIO",
      "Funktion",
      "DUT-Pin",
    ]) {
      headerRow.append(element("th", heading));
    }

    header.append(headerRow);
    table.append(header);

    const body = element("tbody");

    for (const assignment of assignments) {
      const signal = signals.get(assignment.signal_id) || {};
      const connection = connectionMap.get(assignment.signal_id) || {};

      const row = element("tr");

      row.append(
        element(
          "td",
          signal.name || `Signal ${assignment.signal_id}`
        ),
        element("td", assignment.device_id || "–"),
        element("td", `GPIO ${assignment.gpio}`),
        element(
          "td",
          assignment.function_name ||
            assignment.assignment_config?.function_name ||
            String(assignment.function)
        ),
        element("td", connection.dut_pin || "–")
      );

      body.append(row);
    }

    table.append(body);

    const assignmentOverview = element("section");
    assignmentOverview.append(
      element("h4", "Geplante Hardware-Zuordnung"),
      element(
        "p",
        `${assignments.length} Signalzuordnungen`
      ),
      table
    );

    output.append(assignmentOverview);

    const approveButton = element("button", "Konfiguration freigeben");
    approveButton.type = "button";
    approveButton.disabled = Boolean(release);

    const applyButton = element("button", "Auf Pico übertragen");
    applyButton.type = "button";
    applyButton.disabled = !release;

    const releaseStatus = element(
      "p",
      release
        ? `Freigegeben: ${release.release_id} (${release.approved_at})`
        : "Freigabe steht aus."
    );
    const applyStatus = element("p", "Übertragung muss bei Bedarf erneut bestätigt werden.");

    approveButton.addEventListener("click", async () => {
      const confirmed = window.confirm(
        `Konfiguration ${configId} freigeben?\n\n` +
        "Dabei werden Requirements, Ressourcenplanung und Gerätekonfiguration erneut geprüft."
      );

      if (!confirmed) return;

      approveButton.disabled = true;
      status.textContent = "Konfiguration wird geprüft und freigegeben …";

      try {
        const result = await post(
          `/hardware/api/${encodeURIComponent(projectId)}/configurations/${encodeURIComponent(configId)}/approve`,
          { confirm: true }
        );

        releaseStatus.textContent =
          `Freigabe erfolgreich: ${JSON.stringify(result.release)}`;

        approveButton.disabled = true;
        applyButton.disabled = false;
        status.textContent = "Konfiguration wurde freigegeben.";
      } catch (error) {
        releaseStatus.textContent = `Freigabe fehlgeschlagen: ${error.message}`;
        approveButton.disabled = false;
        status.textContent = "Freigabe fehlgeschlagen.";
      }
    });

    applyButton.addEventListener("click", async () => {
      const confirmed = window.confirm(
        `ACHTUNG: Konfiguration ${configId} jetzt auf die verbundenen Pico-Geräte übertragen?\n\n` +
        "Die vorhandene Gerätekonfiguration wird dabei verändert."
      );

      if (!confirmed) return;

      applyButton.disabled = true;
      status.textContent = "Übertrage Konfiguration auf die Pico-Geräte …";

      try {
        const result = await post(
          `/hardware/api/${encodeURIComponent(projectId)}/configurations/${encodeURIComponent(configId)}/apply`,
          { confirm: true }
        );

        applyStatus.textContent =
          `Übertragung erfolgreich: ${JSON.stringify(result)}`;

        status.textContent = "Konfiguration wurde auf die Pico-Geräte übertragen.";
      } catch (error) {
        applyStatus.textContent = `Übertragung fehlgeschlagen: ${error.message}`;
        applyButton.disabled = false;
        status.textContent = "Übertragung fehlgeschlagen.";
      }
    });

    const details = element("details");
    details.append(element("summary", "Konfigurationsdetails"));
    details.append(
      element("pre", JSON.stringify(configuration, null, 2))
    );

    const reconfigureButton = element(
      "button",
      "Hardware neu konfigurieren"
    );
    reconfigureButton.type = "button";
    reconfigureButton.addEventListener("click", () => {
      startButton.click();
    });

    output.append(
      approveButton,
      releaseStatus,
      applyButton,
      applyStatus,
      reconfigureButton,
      details
    );

    results.append(output);
  }

  async function createConfiguration(event) {
    event.preventDefault();

    const form = event.currentTarget;
    const assignments = [];
    const connections = [];

    for (const fieldset of form.querySelectorAll("fieldset")) {
      const signalId = Number(fieldset.dataset.signalId);
      const gpio = Number(fieldset.querySelector("select").value);
      const dutPin = fieldset.querySelector('input[type="text"]').value.trim();
      const notes = fieldset.querySelectorAll('input[type="text"]')[1].value.trim();

      assignments.push({
        signal_id: signalId,
        gpio,
      });

      connections.push({
        signal_id: signalId,
        device_id: fieldset.dataset.deviceId,
        gpio,
        dut_pin: dutPin,
        connection_type: "direct",
        notes,
      });
    }

    const submitButton = form.querySelector("button[type=submit]");
    submitButton.disabled = true;

    try {
      status.textContent = "Konfigurationsentwurf wird validiert …";

      const result = await post(
        `/hardware/api/${encodeURIComponent(projectId)}/analyses/${analysis.analysis_id}/configurations`,
        { assignments, connections }
      );

      const configId = result.configuration?.config_id;

      if (!configId) {
        throw new Error("Der Server hat keine Konfigurations-ID zurückgegeben.");
      }

      form.remove();
      renderConfigurationWorkflow(configId, result.configuration);
      status.textContent = "Konfigurationsentwurf erfolgreich erstellt.";
    } catch (error) {
      submitButton.disabled = false;
      status.textContent = `Fehler: ${error.message}`;
    }
  }

  async function restoreLatestConfiguration() {
    try {
      const response = await fetch(
        `/hardware/api/${encodeURIComponent(projectId)}/configurations/latest`
      );

      if (response.status === 404) {
        return;
      }

      const contentType = response.headers.get("content-type") || "";
      const data = contentType.includes("application/json")
        ? await response.json()
        : { error: await response.text() };

      if (!response.ok) {
        throw new Error(data.error || `HTTP ${response.status}`);
      }

      analysis = data.analysis;

      renderConfigurationWorkflow(
        data.configuration.config_id,
        data.configuration,
        data.release
      );

      status.textContent = data.release
        ? "Gespeicherte Hardware-Konfiguration und Freigabe geladen."
        : "Gespeicherter Konfigurationsentwurf geladen.";
    } catch (error) {
      status.textContent =
        `Gespeicherte Hardware-Konfiguration konnte nicht geladen werden: ${error.message}`;
    }
  }

  restoreLatestConfiguration();

  startButton.addEventListener("click", async () => {
    startButton.disabled = true;
    results.replaceChildren();

    try {
      status.textContent = "Erstelle Analyse-Snapshot …";

      const created = await post(
        `/hardware/api/${encodeURIComponent(projectId)}/analyses`,
        { scope_type: "all" }
      );

      const parentId = created.analysis.analysis_id;

      status.textContent = "KI analysiert Requirements und Test Cases …";

      const signalResult = await post(
        `/hardware/api/${encodeURIComponent(projectId)}/analyses/${parentId}/signal-analysis`,
        {}
      );

      analysis = signalResult.analysis;

      status.textContent = "Plane Tester-Ressourcen und Pico-Geräte …";

      const planResult = await post(
        `/hardware/api/${encodeURIComponent(projectId)}/analyses/${analysis.analysis_id}/resource-plan`
      );

      plan = planResult.plan;

      renderAnalysis(signalResult, planResult);
      status.textContent = "Analyse und Ressourcenplanung abgeschlossen.";
    } catch (error) {
      status.textContent = `Fehler: ${error.message}`;
    } finally {
      startButton.disabled = false;
    }
  });
})();
