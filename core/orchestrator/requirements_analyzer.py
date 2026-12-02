
"""Semantic analysis of project requirements using an LLM."""

import json


class RequirementsAnalysisError(Exception):
    """Raised when requirement analysis fails."""


class RequirementsAnalyzer:
    """Analyze requirements semantically using an LLM provider."""

    SEVERITIES = {"info", "warning", "error"}
    CATEGORIES = {
        "clarity",
        "completeness",
        "testability",
        "technical_plausibility",
        "consistency",
        "verification",
    }
    EDITABLE_FIELDS = {
        "title",
        "description",
        "rationale",
        "acceptance_criteria",
        "priority",
        "verification_method",
        "verification_reference",
    }

    def __init__(self, provider_manager):
        self.provider_manager = provider_manager

    def analyze(self, requirements):
        """Analyze a list of requirements semantically."""
        if not isinstance(requirements, list) or not requirements:
            raise RequirementsAnalysisError(
                "A non-empty requirements list is required."
            )

        prompt = self._build_prompt(requirements)

        try:
            response = self.provider_manager.generate(prompt)
        except Exception as exc:
            raise RequirementsAnalysisError(
                f"LLM requirement analysis failed: {exc}"
            ) from exc

        return self._parse_response(response, requirements)

    def _build_prompt(self, requirements):
        """Build a prompt requesting structured semantic findings."""
        requirements_json = json.dumps(
            requirements,
            ensure_ascii=False,
            indent=2,
        )

        return f"""
You are analyzing requirements for an embedded software project.

Analyze each requirement individually and assess the project requirements
as a whole.

For every requirement, identify:
- what is already clearly specified
- what information is missing
- whether the requirement is unambiguous
- whether it is measurable and testable
- whether its technical content is plausible
- whether its verification method is suitable

Also check:
- contradictions between requirements
- missing technical context
- dependencies between requirements
- information needed before implementation can begin

Important rules:
- Never modify or save requirements directly.
- You may suggest concrete field changes using proposed_changes.
- All suggested changes require explicit review and approval by the project owner.
- Do not invent project information.
- Do not assume missing technical details.
- Distinguish explicitly between known information and assumptions.
- Ask concrete questions when information is missing.
- Do not ask questions that are already answered by the requirements.
- For every concrete improvement, create a proposed_changes entry.
- Only propose changes to the seven editable fields listed below.
- Include the exact current value from the supplied requirement.
- Never invent missing technical information.
- Do not propose changes when clarification from the project owner is needed.
- Keep proposed values consistent with the existing requirement context.
- Do not create duplicate changes for the same requirement field.

Editable fields:
title, description, rationale, acceptance_criteria,
priority, verification_method, verification_reference

Return only valid JSON in this exact structure:
{{
  "requirements": [
    {{
      "requirement_id": "REQ-ID",
      "assessment": "Short overall assessment",
      "known_information": ["Information explicitly specified"],
      "missing_information": ["Information needed but not specified"],
      "questions": ["Concrete question for the project owner"]
    }}
  ],
  "findings": [
    {{
      "requirement_id": "REQ-ID",
      "severity": "info|warning|error",
      "category": "clarity|completeness|testability|technical_plausibility|consistency|verification",
      "finding": "Description of the issue",
      "suggestion": "Suggested improvement"
    }}
  ],
  "proposed_changes": [
    {{
      "requirement_id": "REQ-ID",
      "field": "acceptance_criteria",
      "current_value": "Existing value",
      "proposed_value": "Improved value",
      "reason": "Why this change improves the requirement"
    }}
  ]
}}

Requirements:
{requirements_json}
""".strip()

    def _parse_response(self, response, requirements):
        """Parse and validate the structured LLM response."""
        if not isinstance(response, str):
            raise RequirementsAnalysisError(
                "LLM response must be a string."
            )

        try:
            result = json.loads(response)
        except json.JSONDecodeError as exc:
            raise RequirementsAnalysisError(
                "LLM returned invalid JSON."
            ) from exc

        if not isinstance(result, dict):
            raise RequirementsAnalysisError(
                "LLM response must be a JSON object."
            )

        known_ids = {
            item["id"]
            for item in requirements
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }

        assessments = result.get("requirements")
        findings = result.get("findings")

        if not isinstance(assessments, list):
            raise RequirementsAnalysisError(
                "'requirements' must be a list."
            )

        if not isinstance(findings, list):
            raise RequirementsAnalysisError(
                "'findings' must be a list."
            )

        assessment_ids = set()

        for index, assessment in enumerate(assessments):
            if not isinstance(assessment, dict):
                raise RequirementsAnalysisError(
                    f"Requirement assessment {index} must be an object."
                )

            requirement_id = assessment.get("requirement_id")

            if requirement_id not in known_ids:
                raise RequirementsAnalysisError(
                    f"Requirement assessment {index} references an unknown requirement."
                )

            if requirement_id in assessment_ids:
                raise RequirementsAnalysisError(
                    f"Duplicate assessment for requirement '{requirement_id}'."
                )

            assessment_ids.add(requirement_id)

            for field in ("assessment",):
                value = assessment.get(field)
                if not isinstance(value, str) or not value.strip():
                    raise RequirementsAnalysisError(
                        f"Requirement assessment {index} has an invalid '{field}'."
                    )

            for field in (
                "known_information",
                "missing_information",
                "questions",
            ):
                values = assessment.get(field)
                if (
                    not isinstance(values, list)
                    or any(
                        not isinstance(value, str) or not value.strip()
                        for value in values
                    )
                ):
                    raise RequirementsAnalysisError(
                        f"Requirement assessment {index} has an invalid '{field}'."
                    )

        if assessment_ids != known_ids:
            raise RequirementsAnalysisError(
                "LLM response must contain exactly one assessment per requirement."
            )

        for index, finding in enumerate(findings):
            if not isinstance(finding, dict):
                raise RequirementsAnalysisError(
                    f"Finding {index} must be an object."
                )

            requirement_id = finding.get("requirement_id")

            if requirement_id is not None and requirement_id not in known_ids:
                raise RequirementsAnalysisError(
                    f"Finding {index} references an unknown requirement."
                )

            if finding.get("severity") not in self.SEVERITIES:
                raise RequirementsAnalysisError(
                    f"Finding {index} has an invalid severity."
                )

            if finding.get("category") not in self.CATEGORIES:
                raise RequirementsAnalysisError(
                    f"Finding {index} has an invalid category."
                )

            for field in ("finding", "suggestion"):
                value = finding.get(field)
                if not isinstance(value, str) or not value.strip():
                    raise RequirementsAnalysisError(
                        f"Finding {index} has an invalid '{field}'."
                    )

        proposed_changes = result.get("proposed_changes")

        if not isinstance(proposed_changes, list):
            raise RequirementsAnalysisError(
                "'proposed_changes' must be a list."
            )

        requirements_by_id = {
            item["id"]: item
            for item in requirements
        }

        seen_changes = set()

        for index, change in enumerate(proposed_changes):
            if not isinstance(change, dict):
                raise RequirementsAnalysisError(
                    f"Proposed change {index} must be an object."
                )

            requirement_id = change.get("requirement_id")
            field = change.get("field")

            if requirement_id not in known_ids:
                raise RequirementsAnalysisError(
                    f"Proposed change {index} references an unknown requirement."
                )

            if field not in self.EDITABLE_FIELDS:
                raise RequirementsAnalysisError(
                    f"Proposed change {index} has an invalid field."
                )

            if (requirement_id, field) in seen_changes:
                raise RequirementsAnalysisError(
                    f"Duplicate proposed change for '{requirement_id}.{field}'."
                )

            seen_changes.add((requirement_id, field))

            current_value = change.get("current_value")
            proposed_value = change.get("proposed_value")
            reason = change.get("reason")

            if not all(
                isinstance(value, str)
                for value in (current_value, proposed_value, reason)
            ):
                raise RequirementsAnalysisError(
                    f"Proposed change {index} contains invalid values."
                )

            if not proposed_value.strip() or not reason.strip():
                raise RequirementsAnalysisError(
                    f"Proposed change {index} contains empty values."
                )

            original_value = requirements_by_id[requirement_id].get(field, "")

            if current_value != original_value:
                raise RequirementsAnalysisError(
                    f"Proposed change {index} has an incorrect current value."
                )

            if field == "priority" and proposed_value not in {
                "critical", "high", "medium", "low"
            }:
                raise RequirementsAnalysisError(
                    f"Proposed change {index} has an invalid priority."
                )

            if field == "verification_method" and proposed_value not in {
                "test", "inspection", "analysis", "demonstration"
            }:
                raise RequirementsAnalysisError(
                    f"Proposed change {index} has an invalid verification method."
                )

        return {
            "requirements": assessments,
            "findings": findings,
            "proposed_changes": proposed_changes,
        }
