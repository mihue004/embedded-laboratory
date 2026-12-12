
"""Generate test suite suggestions from existing test cases."""

import json


class TestSuiteGenerationError(Exception):
    """Raised when test suite generation or validation fails."""


class TestSuiteGenerator:
    """Suggest groups of existing test cases as test suites."""

    SUITE_FIELDS = {
        "title",
        "description",
        "rationale",
        "test_case_ids",
    }

    def __init__(self, provider_manager):
        self.provider_manager = provider_manager

    def generate(self, test_cases, existing_suites=None):
        """Generate and validate suite suggestions."""
        if not isinstance(test_cases, list) or not test_cases:
            raise TestSuiteGenerationError(
                "A non-empty test case list is required."
            )

        known_ids = set()
        generator_input = []

        for test_case in test_cases:
            if not isinstance(test_case, dict):
                raise TestSuiteGenerationError(
                    "Every test case must be an object."
                )

            test_case_id = test_case.get("test_case_id")

            if (
                not isinstance(test_case_id, str)
                or not test_case_id.strip()
            ):
                raise TestSuiteGenerationError(
                    "Every test case must have a valid ID."
                )

            if test_case_id in known_ids:
                raise TestSuiteGenerationError(
                    "Duplicate test case IDs are not allowed."
                )

            known_ids.add(test_case_id)

            definition = test_case.get("definition")
            if not isinstance(definition, dict):
                raise TestSuiteGenerationError(
                    f"Test case {test_case_id} has no valid definition."
                )

            generator_input.append({
                "id": test_case_id,
                "title": definition.get("title", ""),
                "description": definition.get("description", ""),
                "objective": definition.get("objective", ""),
                "preconditions": definition.get("preconditions", ""),
                "expected_result": definition.get("expected_result", ""),
                "execution_type": definition.get("execution_type", ""),
                "requirement_ids": test_case.get(
                    "requirement_ids", []
                ),
                "steps": test_case.get("steps", []),
            })

        existing_suites = self._normalize_existing_suites(
            existing_suites or []
        )

        prompt = self._build_prompt(
            generator_input,
            existing_suites,
        )

        try:
            response = self.provider_manager.generate(prompt)
        except Exception as exc:
            raise TestSuiteGenerationError(
                f"LLM test suite generation failed: {exc}"
            ) from exc

        result = self._parse_response(
            response,
            known_ids,
            allow_empty=True,
        )

        existing_groups = {
            frozenset(suite["test_case_ids"])
            for suite in existing_suites
        }

        new_suites = [
            suite
            for suite in result["suites"]
            if frozenset(suite["test_case_ids"]) not in existing_groups
        ]

        assigned_ids = {
            test_case_id
            for suite in new_suites
            for test_case_id in suite["test_case_ids"]
        }

        return {
            "suites": new_suites,
            "unassigned_test_case_ids": sorted(
                known_ids - assigned_ids
            ),
        }

    def _normalize_existing_suites(self, existing_suites):
        """Validate and normalize existing suite information."""
        if not isinstance(existing_suites, list):
            raise TestSuiteGenerationError(
                "Existing suites must be a list."
            )

        normalized = []

        for index, suite in enumerate(existing_suites):
            if not isinstance(suite, dict):
                raise TestSuiteGenerationError(
                    f"Existing suite {index} must be an object."
                )

            suite_id = suite.get("suite_id")
            title = suite.get("title")
            description = suite.get("description", "")
            test_case_ids = suite.get("test_case_ids")

            if not isinstance(suite_id, str) or not suite_id.strip():
                raise TestSuiteGenerationError(
                    f"Existing suite {index} has an invalid ID."
                )

            if not isinstance(title, str) or not title.strip():
                raise TestSuiteGenerationError(
                    f"Existing suite {index} has an invalid title."
                )

            if not isinstance(description, str):
                raise TestSuiteGenerationError(
                    f"Existing suite {index} has an invalid description."
                )

            if (
                not isinstance(test_case_ids, list)
                or any(not isinstance(item, str) for item in test_case_ids)
            ):
                raise TestSuiteGenerationError(
                    f"Existing suite {index} has invalid test case IDs."
                )

            normalized.append({
                "suite_id": suite_id,
                "title": title,
                "description": description,
                "test_case_ids": test_case_ids,
            })

        return normalized

    def _build_prompt(self, test_cases, existing_suites=None):
        test_cases_json = json.dumps(
            test_cases,
            ensure_ascii=False,
            indent=2,
        )

        existing_suites_json = json.dumps(
            existing_suites or [],
            ensure_ascii=False,
            indent=2,
        )

        return f"""
You are an expert test architect for embedded software and hardware.

Organize the supplied existing test cases into multiple meaningful
test suites.

Rules:
- Use exclusively the supplied test case IDs.
- Never invent, modify or rewrite test cases.
- Each test case may belong to at most one newly suggested suite.
- A test case may remain unassigned if no meaningful grouping exists.
- Create multiple suites when the subject matter justifies them.
- Group test cases by functional topic, test objective or meaningful
  test context.
- Do not create artificial suites merely to include every test case.
- Each suite must contain at least one test case.
- Order test cases within each suite in a sensible execution order.
- Consider requirement coverage and execution types.
- Avoid redundant or overly broad suites.
- Provide a concise rationale for each grouping.
- Do not claim that any test has been executed.

Existing test suites:
- These suites already exist and must not be suggested again.
- Do not recreate an existing suite with a different title.
- Compare the actual test case membership, not only the title.
- Only suggest genuinely new groupings.
- Existing suites must not be modified.

{existing_suites_json}

Return only valid JSON in this structure:
{{
  "suites": [
    {{
      "title": "Suite title",
      "description": "Suite description",
      "rationale": "Reason for this grouping",
      "test_case_ids": ["TC-000001", "TC-000002"]
    }}
  ]
}}

Existing test cases:
{test_cases_json}
""".strip()

    def _parse_response(self, response, known_ids, allow_empty=False):
        """Parse and validate suite suggestions."""
        if not isinstance(response, str):
            raise TestSuiteGenerationError(
                "LLM response must be a string."
            )

        try:
            result = json.loads(response)
        except json.JSONDecodeError as exc:
            raise TestSuiteGenerationError(
                "LLM returned invalid JSON."
            ) from exc

        if not isinstance(result, dict):
            raise TestSuiteGenerationError(
                "LLM response must be a JSON object."
            )

        if set(result) != {"suites"}:
            raise TestSuiteGenerationError(
                "LLM response has missing or unsupported fields."
            )

        suites = result["suites"]

        if not isinstance(suites, list) or (
            not allow_empty and not suites
        ):
            raise TestSuiteGenerationError(
                "'suites' must be a non-empty list."
            )

        validated = []
        assigned_ids = set()

        for index, suite in enumerate(suites):
            if not isinstance(suite, dict):
                raise TestSuiteGenerationError(
                    f"Suite {index} must be an object."
                )

            if set(suite) != self.SUITE_FIELDS:
                raise TestSuiteGenerationError(
                    f"Suite {index} has missing or unsupported fields."
                )

            for field in ("title", "description", "rationale"):
                value = suite.get(field)

                if not isinstance(value, str) or not value.strip():
                    raise TestSuiteGenerationError(
                        f"Suite {index} has an invalid '{field}'."
                    )

            test_case_ids = suite.get("test_case_ids")

            if not isinstance(test_case_ids, list) or not test_case_ids:
                raise TestSuiteGenerationError(
                    f"Suite {index} must contain test cases."
                )

            if any(
                not isinstance(test_case_id, str)
                or not test_case_id.strip()
                for test_case_id in test_case_ids
            ):
                raise TestSuiteGenerationError(
                    f"Suite {index} contains an invalid test case ID."
                )

            if len(test_case_ids) != len(set(test_case_ids)):
                raise TestSuiteGenerationError(
                    f"Suite {index} contains duplicate test case IDs."
                )

            for test_case_id in test_case_ids:
                if test_case_id not in known_ids:
                    raise TestSuiteGenerationError(
                        f"Unknown test case ID: {test_case_id}"
                    )

                if test_case_id in assigned_ids:
                    raise TestSuiteGenerationError(
                        f"Test case assigned more than once: {test_case_id}"
                    )

                assigned_ids.add(test_case_id)

            validated.append({
                "title": suite["title"].strip(),
                "description": suite["description"].strip(),
                "rationale": suite["rationale"].strip(),
                "test_case_ids": test_case_ids,
            })

        return {
            "suites": validated,
            "unassigned_test_case_ids": sorted(
                known_ids - assigned_ids
            ),
        }
