
"""Generate structured test case suggestions using an LLM."""

import json


class TestCaseGenerationError(Exception):
    """Raised when test case generation fails."""

    __test__ = False


class TestCaseGenerator:
    """Generate and validate test case suggestions without persistence."""

    __test__ = False

    EXECUTION_TYPES = {"software", "hardware", "manual"}

    TEST_CASE_FIELDS = {
        "title",
        "description",
        "objective",
        "preconditions",
        "expected_result",
        "execution_type",
        "requirement_ids",
        "steps",
    }

    STEP_FIELDS = {
        "description",
        "expected_result",
        "parameters",
    }

    def __init__(self, provider_manager):
        self.provider_manager = provider_manager

    def generate(self, requirements):
        """Generate test case suggestions for the supplied requirements."""
        if not isinstance(requirements, list) or not requirements:
            raise TestCaseGenerationError(
                "A non-empty requirements list is required."
            )

        known_ids = set()

        for requirement in requirements:
            if (
                not isinstance(requirement, dict)
                or not isinstance(requirement.get("id"), str)
                or not requirement["id"].strip()
            ):
                raise TestCaseGenerationError(
                    "Every requirement must have a valid ID."
                )

            if requirement["id"] in known_ids:
                raise TestCaseGenerationError(
                    "Duplicate requirement IDs are not allowed."
                )

            known_ids.add(requirement["id"])

        prompt = self._build_prompt(requirements)

        try:
            response = self.provider_manager.generate(prompt)
        except Exception as exc:
            raise TestCaseGenerationError(
                f"LLM test case generation failed: {exc}"
            ) from exc

        return self._parse_response(response, known_ids)

    def _build_prompt(self, requirements):
        requirements_json = json.dumps(
            requirements,
            ensure_ascii=False,
            indent=2,
        )

        return f"""
You are an expert test engineer for embedded software and hardware.

Generate useful, concrete test case suggestions based exclusively on
the supplied project requirements.

Rules:
- Do not modify or persist requirements.
- Do not invent hardware, interfaces, signals, pins or capabilities.
- Do not assume technical details that are not specified.
- Identify missing information through explicit preconditions or
  descriptions instead of inventing values.
- Generate test cases that are independently understandable.
- Avoid redundant test cases.
- Link every test case to one or more supplied requirement IDs.
- Only use the supplied requirement IDs.
- Use software, hardware or manual as execution_type.
- Prefer hardware for tests that require physical DUT measurements.
- Include at least one concrete test step per test case.
- Each step must have a description and expected result.
- Use parameters as a JSON object for structured measurement data.
- Only provide measurement parameters when they can be derived
  from the requirements.
- Do not generate fictional measurement limits or tolerances.
- Empty preconditions and expected step results are allowed when
  appropriate.
- Return suggestions only. Do not claim that tests have been executed.

Return only valid JSON in this structure:
{{
  "test_cases": [
    {{
      "title": "Test case title",
      "description": "Description",
      "objective": "Test objective",
      "preconditions": "Required preconditions",
      "expected_result": "Expected overall result",
      "execution_type": "software|hardware|manual",
      "requirement_ids": ["REQ-ID"],
      "steps": [
        {{
          "description": "Test action",
          "expected_result": "Expected step result",
          "parameters": {{}}
        }}
      ]
    }}
  ]
}}

Requirements:
{requirements_json}
""".strip()

    def _parse_response(self, response, known_ids):
        """Parse and validate the generated suggestions."""
        if not isinstance(response, str):
            raise TestCaseGenerationError(
                "LLM response must be a string."
            )

        try:
            result = json.loads(response)
        except json.JSONDecodeError as exc:
            raise TestCaseGenerationError(
                "LLM returned invalid JSON."
            ) from exc

        if not isinstance(result, dict):
            raise TestCaseGenerationError(
                "LLM response must be a JSON object."
            )

        suggestions = result.get("test_cases")

        if not isinstance(suggestions, list) or not suggestions:
            raise TestCaseGenerationError(
                "'test_cases' must be a non-empty list."
            )

        validated = []

        for index, suggestion in enumerate(suggestions):
            if not isinstance(suggestion, dict):
                raise TestCaseGenerationError(
                    f"Test case {index} must be an object."
                )

            if set(suggestion) != self.TEST_CASE_FIELDS:
                raise TestCaseGenerationError(
                    f"Test case {index} has missing or unsupported fields."
                )

            for field in (
                "title",
                "description",
                "objective",
                "expected_result",
            ):
                value = suggestion.get(field)

                if not isinstance(value, str) or not value.strip():
                    raise TestCaseGenerationError(
                        f"Test case {index} has an invalid '{field}'."
                    )

            preconditions = suggestion.get("preconditions")

            if not isinstance(preconditions, str):
                raise TestCaseGenerationError(
                    f"Test case {index} has invalid preconditions."
                )

            if suggestion.get("execution_type") not in self.EXECUTION_TYPES:
                raise TestCaseGenerationError(
                    f"Test case {index} has an invalid execution type."
                )

            requirement_ids = suggestion.get("requirement_ids")

            if (
                not isinstance(requirement_ids, list)
                or not requirement_ids
                or any(
                    not isinstance(item, str) or item not in known_ids
                    for item in requirement_ids
                )
                or len(requirement_ids) != len(set(requirement_ids))
            ):
                raise TestCaseGenerationError(
                    f"Test case {index} has invalid requirement IDs."
                )

            steps = suggestion.get("steps")

            if not isinstance(steps, list) or not steps:
                raise TestCaseGenerationError(
                    f"Test case {index} must contain at least one step."
                )

            validated_steps = []

            for step_index, step in enumerate(steps):
                if (
                    not isinstance(step, dict)
                    or set(step) != self.STEP_FIELDS
                ):
                    raise TestCaseGenerationError(
                        f"Step {step_index} in test case {index} "
                        "has missing or unsupported fields."
                    )

                description = step.get("description")
                expected = step.get("expected_result")
                parameters = step.get("parameters")

                if not isinstance(description, str) or not description.strip():
                    raise TestCaseGenerationError(
                        f"Step {step_index} has an invalid description."
                    )

                if not isinstance(expected, str):
                    raise TestCaseGenerationError(
                        f"Step {step_index} has an invalid expected result."
                    )

                if not isinstance(parameters, dict):
                    raise TestCaseGenerationError(
                        f"Step {step_index} has invalid parameters."
                    )

                validated_steps.append({
                    "description": description.strip(),
                    "expected_result": expected.strip(),
                    "parameters": parameters,
                })

            validated.append({
                "title": suggestion["title"].strip(),
                "description": suggestion["description"].strip(),
                "objective": suggestion["objective"].strip(),
                "preconditions": preconditions.strip(),
                "expected_result": suggestion["expected_result"].strip(),
                "execution_type": suggestion["execution_type"],
                "requirement_ids": list(requirement_ids),
                "steps": validated_steps,
            })

        return {"test_cases": validated}
