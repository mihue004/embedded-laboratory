"""AI-based extraction of logical hardware signals from test snapshots."""

import json
import re
import math


class HardwareSignalAnalysisError(ValueError):
    """Raised when an AI hardware signal proposal is invalid."""


class HardwareSignalAnalyzer:
    BUS_TYPES = {"i2c", "spi", "uart"}
    DIRECTIONS = {"input", "output", "bidirectional", "passive"}
    SIGNAL_TYPES = {"digital", "analog"}
    BUS_ROLES = {
        "i2c": {
            "sda": "bidirectional",
            "scl": "bidirectional",
        },
        "spi": {
            "mosi": "input",
            "miso": "output",
            "sck": "input",
            "cs": "input",
        },
        "uart": {
            "tx": "output",
            "rx": "input",
        },
    }

    def __init__(self, provider_manager):
        self.provider_manager = provider_manager

    def analyze(self, input_snapshot):
        if not isinstance(input_snapshot, dict):
            raise HardwareSignalAnalysisError("Invalid input snapshot.")

        test_cases = input_snapshot.get("test_cases")
        requirements = input_snapshot.get("requirements")
        suites = input_snapshot.get("suites")

        if not all(isinstance(value, list) for value in (
            test_cases, requirements, suites
        )):
            raise HardwareSignalAnalysisError(
                "Snapshot is missing test cases, requirements or suites."
            )

        prompt = self._build_prompt(input_snapshot)

        try:
            response = self.provider_manager.generate(prompt)
        except Exception as exc:
            raise HardwareSignalAnalysisError(
                f"LLM request failed: {exc}"
            ) from exc

        result = self._parse_response(response)
        return self._validate(result, input_snapshot)

    @staticmethod
    def _build_prompt(snapshot):
        return f"""
Du analysierst Hardware-Anforderungen für eine universelle
Mikrocontroller-Testplattform.

Analysiere ausschließlich die folgenden gespeicherten Daten:
{json.dumps(snapshot, ensure_ascii=False, indent=2)}

Ermittle die logisch benötigten DUT-Signale und Busse.

Regeln:
- Fasse dasselbe logische DUT-Signal aus mehreren Testfällen zusammen.
- Jedes Signal darf nur einmal vorkommen.
- Ein Bus wird einmal angelegt; seine Leitungen sind einzelne Signale.
- Unterstützte Bus-Typen: i2c, spi, uart.
- Unterstützte Signaltypen: digital, analog.
- direction beschreibt immer die Richtung aus Sicht des DUT:
  input = Eingang am DUT, output = Ausgang am DUT.
- Erfinde keine DUT-Pin-Bezeichnungen. Wenn keine explizite Bezeichnung
  in den Quelldaten steht, verwende einen leeren String.
- Erfinde keine Spannungswerte oder elektrischen Eigenschaften.
- Ordne jedem Signal mindestens eine tatsächliche Quelle zu.
- Verwende ausschließlich IDs aus dem Snapshot.
- Wenn keine Hardware-Signale benötigt werden, gib leere Listen zurück.
- Die KI darf keine GPIOs oder Pico-Geräte zuordnen.
- Bestimme für jedes Standalone-Signal die benötigte Tester-Ressource
  in attributes.pico_function.
- Erlaubte Werte:
  gpio_input, gpio_output, signal_generator, signal_analyzer, adc_input.
- DUT input: gpio_output oder signal_generator.
- DUT output digital: gpio_input oder signal_analyzer.
- DUT output analog: adc_input oder signal_analyzer.
- Verwende signal_generator bei Anforderungen an gezielte Signalerzeugung,
  Frequenz oder PWM.
- Verwende signal_analyzer bei Anforderungen an Frequenz-, Puls- oder
  Signalverlaufsmessungen.
- Verwende adc_input für analoge Spannungsmessungen.
- Wähle GPIO-Ein-/Ausgänge, wenn keine spezielle Mess- oder
  Erzeugungsfunktion benötigt wird.
- Begründe die Ressourcenauswahl kurz in description.
- Bei Bus-Signalen wird pico_function nicht gesetzt; die Bus-Rolle
  bestimmt die benötigte Ressource.
- Gib ausschließlich gültiges JSON zurück, ohne Markdown.
- Verwende ausschließlich diese Bus-Rollen:
  I2C: sda, scl
  SPI: mosi, miso, sck, cs
  UART: tx, rx
- Die Richtung muss zur Bus-Rolle passen:
  I2C SDA/SCL = bidirectional
  SPI MOSI = input, MISO = output, SCK/CS = input
  UART TX = output, RX = input
- Bei Bus-Signalen muss signal_type digital sein.
- Jedes Bus-Signal benötigt attributes.bus_role.
- Standalone-Signale dürfen keine bus_role besitzen.

Erwartetes JSON-Format:
{{
  "buses": [
    {{
      "name": "SPI1",
      "bus_type": "spi",
      "attributes": {{}}
    }}
  ],
  "signals": [
    {{
      "name": "MOSI",
      "description": "Datenleitung vom DUT-Eingang",
      "dut_pin": "",
      "signal_type": "digital",
      "direction": "input",
      "voltage_min": null,
      "voltage_max": null,
      "bus_name": "SPI1",
      "attributes": {{"bus_role": "mosi"}},
      "sources": [
        {{
          "suite_id": "TS-000001",
          "test_case_id": "TC-000001",
          "requirement_id": "REQ-000001"
        }}
      ]
    }}
  ],
  "findings": []
}}

Jedes Feld muss vorhanden sein. Nicht verwendete Referenzen als leeren
String angeben, nicht als null.
"""

    @staticmethod
    def _parse_response(response):
        if isinstance(response, dict):
            result = response
        elif isinstance(response, str):
            content = response.strip()
            content = re.sub(
                r"^```(?:json)?\s*|\s*```$",
                "",
                content,
                flags=re.IGNORECASE,
            )
            try:
                result = json.loads(content)
            except json.JSONDecodeError as exc:
                raise HardwareSignalAnalysisError(
                    "LLM response is not valid JSON."
                ) from exc
        else:
            raise HardwareSignalAnalysisError(
                "LLM response has an unsupported format."
            )

        if not isinstance(result, dict):
            raise HardwareSignalAnalysisError(
                "LLM response must be a JSON object."
            )

        if set(result) != {"buses", "signals", "findings"}:
            raise HardwareSignalAnalysisError(
                "LLM response contains missing or unknown top-level fields."
            )

        for field in ("buses", "signals", "findings"):
            if not isinstance(result[field], list):
                raise HardwareSignalAnalysisError(
                    f"{field} must be a list."
                )

        return result

    def _validate(self, result, snapshot):
        suite_ids = {
            item["suite_id"] for item in snapshot["suites"]
        }
        cases = {
            item["test_case_id"]: item
            for item in snapshot["test_cases"]
        }
        requirements = {
            item["requirement_id"]
            for item in snapshot["requirements"]
        }

        bus_names = set()
        buses = []

        for bus in result["buses"]:
            if not isinstance(bus, dict) or set(bus) != {
                "name", "bus_type", "attributes"
            }:
                raise HardwareSignalAnalysisError("Invalid bus definition.")

            name = self._text(bus["name"], "Bus name")
            bus_type = bus["bus_type"]

            if bus_type not in self.BUS_TYPES:
                raise HardwareSignalAnalysisError(
                    f"Unsupported bus type: {bus_type}"
                )

            if name.casefold() in bus_names:
                raise HardwareSignalAnalysisError(
                    f"Duplicate bus name: {name}"
                )

            if not isinstance(bus["attributes"], dict):
                raise HardwareSignalAnalysisError(
                    "Bus attributes must be an object."
                )

            bus_names.add(name.casefold())
            buses.append({
                "name": name,
                "bus_type": bus_type,
                "attributes": bus["attributes"],
            })

        signal_names = set()
        signals = []

        for signal in result["signals"]:
            required = {
                "name", "description", "dut_pin", "signal_type",
                "direction", "voltage_min", "voltage_max",
                "bus_name", "attributes", "sources",
            }

            if not isinstance(signal, dict) or set(signal) != required:
                raise HardwareSignalAnalysisError(
                    "Invalid signal definition."
                )

            name = self._text(signal["name"], "Signal name")
            if name.casefold() in signal_names:
                raise HardwareSignalAnalysisError(
                    f"Duplicate signal name: {name}"
                )
            signal_names.add(name.casefold())

            if signal["signal_type"] not in self.SIGNAL_TYPES:
                raise HardwareSignalAnalysisError(
                    f"Invalid signal type for {name}."
                )

            if signal["direction"] not in self.DIRECTIONS:
                raise HardwareSignalAnalysisError(
                    f"Invalid direction for {name}."
                )

            description = signal["description"]
            dut_pin = signal["dut_pin"]
            bus_name = signal["bus_name"]

            if not isinstance(description, str):
                raise HardwareSignalAnalysisError(
                    "Signal description must be text."
                )
            if not isinstance(dut_pin, str):
                raise HardwareSignalAnalysisError(
                    "DUT pin must be text."
                )
            if not isinstance(bus_name, str):
                raise HardwareSignalAnalysisError(
                    "Bus name must be text."
                )
            if bus_name and bus_name.casefold() not in bus_names:
                raise HardwareSignalAnalysisError(
                    f"Unknown bus '{bus_name}' for signal '{name}'."
                )
            if not isinstance(signal["attributes"], dict):
                raise HardwareSignalAnalysisError(
                    "Signal attributes must be an object."
                )

            attributes = signal["attributes"]
            bus_role = attributes.get("bus_role")

            if bus_name:
                bus = next(
                    item for item in buses
                    if item["name"].casefold() == bus_name.casefold()
                )
                bus_type = bus["bus_type"]

                if signal["signal_type"] != "digital":
                    raise HardwareSignalAnalysisError(
                        f"Bus signal '{name}' must be digital."
                    )

                if not isinstance(bus_role, str):
                    raise HardwareSignalAnalysisError(
                        f"Bus signal '{name}' requires attributes.bus_role."
                    )

                bus_role = bus_role.strip().lower()
                expected_direction = self.BUS_ROLES[bus_type].get(bus_role)

                if expected_direction is None:
                    raise HardwareSignalAnalysisError(
                        f"Invalid role '{bus_role}' for {bus_type.upper()}."
                    )

                if signal["direction"] != expected_direction:
                    raise HardwareSignalAnalysisError(
                        f"Invalid direction for {bus_type.upper()} "
                        f"{bus_role}: expected {expected_direction}."
                    )

                attributes["bus_role"] = bus_role

            elif bus_role is not None:
                raise HardwareSignalAnalysisError(
                    f"Standalone signal '{name}' must not have bus_role."
                )

            pico_function = attributes.get("pico_function")

            if bus_name:
                if pico_function is not None:
                    raise HardwareSignalAnalysisError(
                        f"Bus signal '{name}' must not define pico_function."
                    )
            else:
                allowed_functions = {
                    "gpio_input",
                    "gpio_output",
                    "signal_generator",
                    "signal_analyzer",
                    "adc_input",
                }

                if pico_function not in allowed_functions:
                    raise HardwareSignalAnalysisError(
                        f"Standalone signal '{name}' requires a valid "
                        "attributes.pico_function."
                    )

                if (
                    pico_function in {"gpio_output", "signal_generator"}
                    and signal["direction"] != "input"
                ):
                    raise HardwareSignalAnalysisError(
                        f"Resource '{pico_function}' is incompatible "
                        f"with DUT direction of '{name}'."
                    )

                if (
                    pico_function in {"gpio_input", "signal_analyzer"}
                    and signal["direction"] != "output"
                ):
                    raise HardwareSignalAnalysisError(
                        f"Resource '{pico_function}' is incompatible "
                        f"with DUT direction of '{name}'."
                    )

                if (
                    pico_function == "adc_input"
                    and (
                        signal["direction"] != "output"
                        or signal["signal_type"] != "analog"
                    )
                ):
                    raise HardwareSignalAnalysisError(
                        f"ADC input requires an analog DUT output: '{name}'."
                    )

            sources = signal["sources"]
            if not isinstance(sources, list) or not sources:
                raise HardwareSignalAnalysisError(
                    f"Signal '{name}' has no source references."
                )

            validated_sources = []
            seen_sources = set()

            for source in sources:
                if not isinstance(source, dict) or set(source) != {
                    "suite_id", "test_case_id", "requirement_id"
                }:
                    raise HardwareSignalAnalysisError(
                        f"Invalid source reference for '{name}'."
                    )

                if any(not isinstance(value, str) for value in source.values()):
                    raise HardwareSignalAnalysisError(
                        "Source references must be text."
                    )

                suite_id = source["suite_id"].strip()
                case_id = source["test_case_id"].strip()
                requirement_id = source["requirement_id"].strip()

                if not any((suite_id, case_id, requirement_id)):
                    raise HardwareSignalAnalysisError(
                        f"Empty source reference for '{name}'."
                    )

                if suite_id and suite_id not in suite_ids:
                    raise HardwareSignalAnalysisError(
                        f"Unknown suite reference: {suite_id}"
                    )

                if case_id and case_id not in cases:
                    raise HardwareSignalAnalysisError(
                        f"Unknown test case reference: {case_id}"
                    )

                if requirement_id and requirement_id not in requirements:
                    raise HardwareSignalAnalysisError(
                        f"Unknown requirement reference: {requirement_id}"
                    )

                if case_id:
                    case = cases[case_id]
                    if suite_id and suite_id not in case["suite_ids"]:
                        raise HardwareSignalAnalysisError(
                            "Test case does not belong to referenced suite."
                        )
                    if (
                        requirement_id
                        and requirement_id not in case["requirement_ids"]
                    ):
                        raise HardwareSignalAnalysisError(
                            "Requirement is not linked to referenced test case."
                        )

                key = (suite_id, case_id, requirement_id)
                if key in seen_sources:
                    raise HardwareSignalAnalysisError(
                        f"Duplicate source reference for '{name}'."
                    )
                seen_sources.add(key)

                validated_sources.append({
                    "suite_id": suite_id,
                    "test_case_id": case_id,
                    "requirement_id": requirement_id,
                })

            low = self._optional_number(signal["voltage_min"])
            high = self._optional_number(signal["voltage_max"])

            if low is not None and high is not None and low > high:
                raise HardwareSignalAnalysisError(
                    f"Invalid voltage range for '{name}'."
                )

            signals.append({
                "name": name,
                "description": description.strip(),
                "dut_pin": dut_pin.strip(),
                "signal_type": signal["signal_type"],
                "direction": signal["direction"],
                "voltage_min": low,
                "voltage_max": high,
                "bus_name": bus_name.strip(),
                "attributes": signal["attributes"],
                "sources": validated_sources,
            })

        return {
            "buses": buses,
            "signals": signals,
            "findings": result["findings"],
        }

    @staticmethod
    def _text(value, label):
        if not isinstance(value, str) or not value.strip():
            raise HardwareSignalAnalysisError(
                f"{label} must be non-empty text."
            )
        return value.strip()

    @staticmethod
    def _optional_number(value):
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise HardwareSignalAnalysisError(
                "Voltage values must be numbers or null."
            )
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise HardwareSignalAnalysisError(
                "Voltage values must be finite numbers or null."
            )
        return float(value)
