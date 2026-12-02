(() => {
  const button = document.getElementById("requirements-ai-analyze");
  const resultContainer = document.getElementById("requirements-ai-result");
  const projectId = document.body.dataset.projectId;
  const csrfToken = document.querySelector(
    'meta[name="csrf-token"]'
  )?.content;

  if (!button || !resultContainer || !projectId) return;

  const fieldLabels = {
    title: "Titel",
    description: "Aufgabenbeschreibung",
    rationale: "Begründung",
    acceptance_criteria: "Akzeptanzkriterien",
    priority: "Priorität",
    verification_method: "Verifikationsmethode",
    verification_reference: "Testreferenz"
  };

  function addText(parent, tag, value) {
    const element = document.createElement(tag);
    element.textContent = value ?? "";
    parent.appendChild(element);
    return element;
  }

  button.addEventListener("click", async () => {
    if (!csrfToken) {
      resultContainer.textContent = "CSRF-Token fehlt.";
      return;
    }

    button.disabled = true;
    button.textContent = "KI-Analyse läuft ...";
    resultContainer.replaceChildren();

    addText(resultContainer, "p", "Anforderungen werden analysiert ...");

    try {
      const response = await fetch(
        `/projects/${encodeURIComponent(projectId)}/requirements-analysis`,
        {
          method: "POST",
          headers: { "X-CSRF-Token": csrfToken }
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.details
            ? data.details.join("\n")
            : data.error || "KI-Analyse fehlgeschlagen."
        );
      }

      resultContainer.replaceChildren();

      const analysis = data.analysis;
      const findings = analysis.findings || [];
      const changes = analysis.proposed_changes || [];

      addText(
        resultContainer,
        "h3",
        `KI-Analyse: ${data.requirement_count} Anforderungen`
      );

      addText(resultContainer, "h4", "Erkannte Auffälligkeiten");

      if (!findings.length) {
        addText(resultContainer, "p", "Keine Auffälligkeiten gefunden.");
      }

      for (const finding of findings) {
        const card = document.createElement("div");
        card.className = "notice";

        addText(
          card,
          "strong",
          `${finding.severity.toUpperCase()} – ` +
          `${finding.requirement_id || "Allgemein"} – ${finding.category}`
        );
        addText(card, "p", finding.finding);
        addText(card, "p", `Vorschlag: ${finding.suggestion}`);

        if (finding.requirement_id) {
          const editButton = document.createElement("button");
          editButton.type = "button";
          editButton.className = "secondary";
          editButton.textContent = "Anforderung bearbeiten";

          editButton.addEventListener("click", () => {
            document.dispatchEvent(
              new CustomEvent("requirements:edit-requirement", {
                detail: {
                  requirement_id: finding.requirement_id
                }
              })
            );
          });

          card.appendChild(editButton);
        }

        resultContainer.appendChild(card);
      }

      addText(resultContainer, "h4", "Konkrete Änderungsvorschläge");

      if (!changes.length) {
        addText(
          resultContainer,
          "p",
          "Die KI hat keine konkreten Feldänderungen vorgeschlagen."
        );
      }

      for (const change of changes) {
        const card = document.createElement("div");
        card.className = "notice";

        addText(
          card,
          "strong",
          `${change.requirement_id} – ${fieldLabels[change.field] || change.field}`
        );

        addText(card, "p", `Bisheriger Wert: ${change.current_value}`);
        addText(card, "p", `Vorgeschlagener Wert: ${change.proposed_value}`);
        addText(card, "p", `Begründung: ${change.reason}`);

        const applyButton = document.createElement("button");
        applyButton.type = "button";
        applyButton.className = "secondary";
        applyButton.textContent = "Vorschlag ins Formular übernehmen";

        applyButton.addEventListener("click", () => {
          document.dispatchEvent(
            new CustomEvent("requirements:apply-proposal", {
              detail: change
            })
          );
        });

        card.appendChild(applyButton);
        resultContainer.appendChild(card);
      }
    } catch (error) {
      resultContainer.replaceChildren();
      addText(resultContainer, "p", `Fehler: ${error.message}`);
    } finally {
      button.disabled = false;
      button.textContent = "Anforderungen mit KI analysieren";
    }
  });
})();