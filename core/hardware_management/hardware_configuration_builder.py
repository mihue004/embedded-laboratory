from copy import deepcopy

from core.hardware_management.hardware_validator import HardwareValidator


class HardwareConfigurationError(ValueError):
    """Invalid or incomplete hardware configuration."""


class HardwareConfigurationBuilder:
    EXPECTED_FIRMWARE = "0.1.0"
    CONFIG_VERSION = 5

    GPIO_COUNT = 30

    PIN_DEFAULTS = {
        "function": 0,
        "peripheral_instance": 0,
        "pio_priority": 0,
        "pull": 0,
        "initial_level": 0,
        "input_filter_us": 0,
    }

    PERIPHERAL_DEFAULTS = {
        "i2c": [
            {"instance": 0, "baudrate": 100000},
            {"instance": 1, "baudrate": 100000},
        ],
        "spi": [
            {
                "instance": 0,
                "baudrate": 1000000,
                "data_bits": 8,
                "cpol": 0,
                "cpha": 0,
                "lsb_first": 0,
            },
            {
                "instance": 1,
                "baudrate": 1000000,
                "data_bits": 8,
                "cpol": 0,
                "cpha": 0,
                "lsb_first": 0,
            },
        ],
        "uart": [
            {
                "instance": 0,
                "baudrate": 115200,
                "data_bits": 8,
                "stop_bits": 1,
                "parity": 0,
            },
            {
                "instance": 1,
                "baudrate": 115200,
                "data_bits": 8,
                "stop_bits": 1,
                "parity": 0,
            },
        ],
    }

    BUS_FIELDS = {
        "i2c": {"baudrate"},
        "spi": {"baudrate", "data_bits", "cpol", "cpha", "lsb_first"},
        "uart": {"baudrate", "data_bits", "stop_bits", "parity"},
    }

    def __init__(self, validator=None):
        self.validator = validator or HardwareValidator()

    @staticmethod
    def _required_int(value, field):
        if isinstance(value, bool) or not isinstance(value, int):
            raise HardwareConfigurationError(
                f"Ungültiger Integerwert für {field}."
            )
        return value

    @staticmethod
    def _required_text(value, field):
        if not isinstance(value, str) or not value.strip():
            raise HardwareConfigurationError(
                f"Fehlender oder ungültiger Wert für {field}."
            )
        return value.strip()

    def _validate_plan(self, plan, assignments):
        if not isinstance(plan, dict):
            raise HardwareConfigurationError("Hardwareplan fehlt.")

        if not isinstance(assignments, list):
            raise HardwareConfigurationError(
                "Physische Pin-Zuordnungen müssen eine Liste sein."
            )

        result = self.validator.validate(plan, assignments)

        if result is False:
            raise HardwareConfigurationError(
                "Der Hardwareplan wurde vom Validator abgelehnt."
            )

        if isinstance(result, dict) and result.get("valid") is False:
            raise HardwareConfigurationError(
                result.get("reason", "Ungültiger Hardwareplan.")
            )

    def _normalize_connections(self, assignments, connections):
        if not isinstance(connections, list):
            raise HardwareConfigurationError(
                "Physische DUT-Verbindungen müssen separat angegeben werden."
            )

        if len(connections) != len(assignments):
            raise HardwareConfigurationError(
                "Für jede Pin-Zuordnung muss eine physische Verbindung "
                "bestätigt sein."
            )

        assignment_map = {
            item["signal_id"]: item for item in assignments
        }

        normalized = []
        seen_signals = set()
        seen_dut_pins = set()

        for item in connections:
            if not isinstance(item, dict):
                raise HardwareConfigurationError(
                    "Ungültiger Verbindungseintrag."
                )

            signal_id = self._required_int(
                item.get("signal_id"), "signal_id"
            )

            if signal_id in seen_signals:
                raise HardwareConfigurationError(
                    "Doppelte Verbindung für ein DUT-Signal."
                )

            assignment = assignment_map.get(signal_id)
            if assignment is None:
                raise HardwareConfigurationError(
                    "Verbindung verweist auf ein unbekanntes Signal."
                )

            device_id = self._required_text(
                item.get("device_id"), "device_id"
            )
            gpio = self._required_int(item.get("gpio"), "gpio")
            dut_pin = self._required_text(item.get("dut_pin"), "dut_pin")

            if (
                device_id != assignment["device_id"]
                or gpio != assignment["gpio"]
            ):
                raise HardwareConfigurationError(
                    "Physische Verbindung stimmt nicht mit der "
                    "Pin-Zuordnung überein."
                )

            planned_dut_pin = assignment.get("dut_pin")
            if planned_dut_pin and planned_dut_pin.strip() != dut_pin:
                raise HardwareConfigurationError(
                    "Bestätigter DUT-Pin weicht vom geplanten DUT-Pin ab."
                )

            pin_key = dut_pin.casefold()
            if pin_key in seen_dut_pins:
                raise HardwareConfigurationError(
                    "Ein DUT-Pin darf nur einmal verbunden werden."
                )

            connection_type = item.get("connection_type", "direct")
            notes = item.get("notes", "")

            if not isinstance(connection_type, str):
                raise HardwareConfigurationError(
                    "Ungültiger Verbindungstyp."
                )
            if not isinstance(notes, str):
                raise HardwareConfigurationError(
                    "Ungültige Verbindungsnotiz."
                )

            normalized.append({
                "signal_id": signal_id,
                "device_id": device_id,
                "gpio": gpio,
                "dut_pin": dut_pin,
                "connection_type": connection_type.strip() or "direct",
                "notes": notes,
            })

            seen_signals.add(signal_id)
            seen_dut_pins.add(pin_key)

        normalized.sort(key=lambda item: item["signal_id"])
        return normalized

    def _apply_bus_configuration(
        self, analysis, assignments, device_configs
    ):
        buses = analysis.get("buses", [])
        if not isinstance(buses, list):
            raise HardwareConfigurationError(
                "Ungültige Busdefinitionen in der Analyse."
            )

        buses_by_id = {
            bus["bus_id"]: bus
            for bus in buses
            if isinstance(bus, dict) and "bus_id" in bus
        }

        assignments_by_bus = {}
        for assignment in assignments:
            bus_id = assignment.get("bus_id")
            if bus_id is not None:
                assignments_by_bus.setdefault(bus_id, []).append(
                    assignment
                )

        for bus_id, bus_assignments in assignments_by_bus.items():
            bus = buses_by_id.get(bus_id)
            if bus is None:
                raise HardwareConfigurationError(
                    f"Bus {bus_id} ist in der Analyse nicht vorhanden."
                )

            bus_type = str(bus.get("bus_type", "")).lower()
            if bus_type not in self.BUS_FIELDS:
                raise HardwareConfigurationError(
                    f"Nicht unterstützter Bustyp: {bus_type}."
                )

            devices = {
                item["device_id"] for item in bus_assignments
            }
            instances = {
                item.get("peripheral_instance")
                for item in bus_assignments
            }

            if len(devices) != 1 or len(instances) != 1:
                raise HardwareConfigurationError(
                    "Ein Bus muss auf genau einem Pico und einer "
                    "Peripherieinstanz liegen."
                )

            device_id = next(iter(devices))
            instance = next(iter(instances))

            if (
                isinstance(instance, bool)
                or not isinstance(instance, int)
                or instance not in (0, 1)
            ):
                raise HardwareConfigurationError(
                    "Ungültige Peripherieinstanz."
                )

            attributes = bus.get("attributes") or {}
            if not isinstance(attributes, dict):
                raise HardwareConfigurationError(
                    "Ungültige Busparameter."
                )

            peripheral = device_configs[device_id]["peripherals"]
            target = next(
                item for item in peripheral[bus_type]
                if item["instance"] == instance
            )

            for field in self.BUS_FIELDS[bus_type]:
                if field not in attributes:
                    continue

                value = attributes[field]

                if field == "lsb_first":
                    if isinstance(value, bool):
                        value = int(value)

                value = self._required_int(value, field)

                current_value = target.get(field)
                default_value = next(
                    item[field]
                    for item in self.PERIPHERAL_DEFAULTS[bus_type]
                    if item["instance"] == instance
                )

                if (
                    current_value != default_value
                    and current_value != value
                ):
                    raise HardwareConfigurationError(
                        f"{bus_type.upper()}-Instanz {instance} auf "
                        f"{device_id} ist bereits mit abweichendem "
                        f"Parameter {field} konfiguriert."
                    )

                if field == "baudrate" and value <= 0:
                    raise HardwareConfigurationError(
                        "Baudrate muss größer als null sein."
                    )

                if field in {"cpol", "cpha", "lsb_first"} and value not in (0, 1):
                    raise HardwareConfigurationError(
                        f"Ungültiger Wert für {field}."
                    )

                if field == "data_bits":
                    minimum = 4 if bus_type == "spi" else 5
                    if not minimum <= value <= 16:
                        raise HardwareConfigurationError(
                            "Ungültige Anzahl Datenbits."
                        )

                if field == "stop_bits" and value not in (1, 2):
                    raise HardwareConfigurationError(
                        "Ungültige Anzahl UART-Stopbits."
                    )

                if field == "parity" and value not in (0, 1, 2):
                    raise HardwareConfigurationError(
                        "Ungültiger UART-Paritätswert."
                    )

                target[field] = value

    def build(
        self,
        analysis,
        plan,
        assignments,
        connections,
        current_device_configs=None,
    ):
        """
        Build complete device configurations and persistence records.

        No database writes and no device communication are performed.
        """
        if not isinstance(analysis, dict):
            raise HardwareConfigurationError("Hardwareanalyse fehlt.")

        analysis_id = self._required_text(
            analysis.get("analysis_id"), "analysis_id"
        )

        self._validate_plan(plan, assignments)

        if plan.get("analysis_id") != analysis_id:
            raise HardwareConfigurationError(
                "Hardwareplan gehört zu einer anderen Analyse."
            )

        normalized_connections = self._normalize_connections(
            assignments, connections
        )

        plan_devices = plan.get("devices")
        if not isinstance(plan_devices, list) or not plan_devices:
            raise HardwareConfigurationError(
                "Der Hardwareplan enthält keine Geräte."
            )

        device_configs = {}

        for item in plan_devices:
            if not isinstance(item, dict):
                raise HardwareConfigurationError(
                    "Ungültiger Geräteeintrag im Hardwareplan."
                )

            device_id = self._required_text(
                item.get("device_id"), "device_id"
            )

            if device_id in device_configs:
                raise HardwareConfigurationError(
                    "Doppeltes Gerät im Hardwareplan."
                )

            if current_device_configs is not None:
                current = current_device_configs.get(device_id)

                if not isinstance(current, dict):
                    raise HardwareConfigurationError(
                        f"Aktuelle Konfiguration für {device_id} fehlt."
                    )

                if current.get("config_version") != self.CONFIG_VERSION:
                    raise HardwareConfigurationError(
                        f"Abweichende Konfigurationsversion bei {device_id}."
                    )

                if (
                    not isinstance(current.get("pins"), list)
                    or len(current["pins"]) != self.GPIO_COUNT
                    or not isinstance(current.get("peripherals"), dict)
                ):
                    raise HardwareConfigurationError(
                        f"Ungültige aktuelle Konfiguration bei {device_id}."
                    )

                device_configs[device_id] = deepcopy(current)
            else:
                pins = []
                for pin_number in range(self.GPIO_COUNT):
                    pins.append({
                        "pin": pin_number,
                        **self.PIN_DEFAULTS,
                    })

                device_configs[device_id] = {
                    "config_version": self.CONFIG_VERSION,
                    "pins": pins,
                    "peripherals": deepcopy(self.PERIPHERAL_DEFAULTS),
                }

        normalized_assignments = []

        for item in assignments:
            device_id = item["device_id"]
            if device_id not in device_configs:
                raise HardwareConfigurationError(
                    "Pin-Zuordnung verweist auf ein nicht geplantes Gerät."
                )

            gpio = self._required_int(item.get("gpio"), "gpio")
            if not 0 <= gpio < self.GPIO_COUNT:
                raise HardwareConfigurationError("Ungültige GPIO-Nummer.")

            peripheral_instance = item.get("peripheral_instance")
            if peripheral_instance is None:
                peripheral_instance = 0

            pin = device_configs[device_id]["pins"][gpio]
            new_function = self._required_int(
                item.get("function"), "function"
            )
            new_instance = self._required_int(
                peripheral_instance, "peripheral_instance"
            )

            if pin.get("function", 0) not in (0, new_function):
                raise HardwareConfigurationError(
                    f"GPIO {gpio} auf {device_id} ist bereits "
                    f"mit Funktion {pin['function']} belegt."
                )

            if (
                pin.get("function", 0) == new_function
                and pin.get("peripheral_instance", 0) != new_instance
            ):
                raise HardwareConfigurationError(
                    f"GPIO {gpio} auf {device_id} verwendet bereits "
                    "eine andere Peripherie-Instanz."
                )

            pin["function"] = new_function
            pin["peripheral_instance"] = new_instance

            normalized_assignments.append({
                "signal_id": item["signal_id"],
                "device_id": device_id,
                "gpio": gpio,
                "function": item["function"],
                "peripheral_instance": item.get("peripheral_instance"),
                "function_name": item.get("function_name"),
                "bus_id": item.get("bus_id"),
            })

        self._apply_bus_configuration(
            analysis, assignments, device_configs
        )

        normalized_assignments.sort(
            key=lambda item: item["signal_id"]
        )

        device_records = [
            {
                "device_id": device_id,
                "device_config": config,
                "firmware_version": self.EXPECTED_FIRMWARE,
                "config_version": self.CONFIG_VERSION,
            }
            for device_id, config in sorted(device_configs.items())
        ]

        changes = []

        for device_record in device_records:
            device_id = device_record["device_id"]
            current = (current_device_configs or {}).get(device_id)

            if current is None:
                continue

            for gpio, new_pin in enumerate(
                device_record["device_config"]["pins"]
            ):
                old_pin = current["pins"][gpio]

                if old_pin != new_pin:
                    changes.append({
                        "device_id": device_id,
                        "gpio": gpio,
                        "before": deepcopy(old_pin),
                        "after": deepcopy(new_pin),
                    })

        config_snapshot = {
            "analysis_id": analysis_id,
            "plan": deepcopy(plan),
            "physical_assignments": deepcopy(normalized_assignments),
            "current_device_configs": deepcopy(
                current_device_configs or {}
            ),
            "changes": changes,
        }

        return {
            "config_snapshot": config_snapshot,
            "device_configs": device_records,
            "pin_assignments": normalized_assignments,
            "connections": normalized_connections,
        }