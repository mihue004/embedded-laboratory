"""Deterministic validation of hardware resource plans and GPIO assignments."""

from collections import Counter, defaultdict


class HardwareValidator:
    """Validate plans and physical GPIO assignments against Pico firmware rules."""

    PIO_SM_LIMIT = 12
    ADC_GPIO_LIMIT = 3
    GPIO_LIMIT = 26
    PERIPHERAL_INSTANCE_LIMIT = 2

    FUNCTIONS = {
        "gpio_input": 1,
        "gpio_output": 2,
        "signal_generator": 3,
        "signal_analyzer": 4,
        "i2c_sda": 5,
        "i2c_scl": 6,
        "spi_rx": 7,
        "spi_tx": 8,
        "spi_sck": 9,
        "spi_cs": 10,
        "uart_tx": 11,
        "uart_rx": 12,
        "adc_input": 13,
    }

    VALID_GPIOS = frozenset(
        list(range(23)) + [26, 27, 28]
    )

    # Pin lists are the firmware pin tables intersected with valid_gpio().
    PERIPHERAL_PINS = {
        "i2c_sda": {
            0: {0, 4, 8, 12, 16, 20, 28},
            1: {2, 6, 10, 14, 18, 22, 26},
        },
        "i2c_scl": {
            0: {1, 5, 9, 13, 17, 21},
            1: {3, 7, 11, 15, 19, 27},
        },
        "spi_rx": {
            0: {0, 4, 16, 20},
            1: {8, 12, 28},
        },
        "spi_cs": {
            0: {1, 5, 17, 21},
            1: {9, 13},
        },
        "spi_sck": {
            0: {2, 6, 18, 22},
            1: {10, 14, 26},
        },
        "spi_tx": {
            0: {3, 7, 19},
            1: {11, 15, 27},
        },
        "uart_tx": {
            0: {0, 2, 12, 14, 16, 18, 28},
            1: {4, 6, 8, 10, 20, 22, 26},
        },
        "uart_rx": {
            0: {1, 3, 13, 15, 17, 19},
            1: {5, 7, 9, 11, 21, 27},
        },
    }

    PERIPHERAL_FUNCTIONS = frozenset(PERIPHERAL_PINS)

    BUS_FUNCTIONS = {
        "i2c": {"i2c_sda", "i2c_scl"},
        "spi": {"spi_rx", "spi_tx", "spi_sck", "spi_cs"},
        "uart": {"uart_tx", "uart_rx"},
    }

    def validate_resource_plan(self, plan):
        """Validate planner output without requiring physical GPIO numbers."""
        errors = []

        if not isinstance(plan, dict):
            return self._result([self._error(
                "invalid_plan", "Der Ressourcenplan muss ein Dictionary sein."
            )])

        assignments = plan.get("assignments")
        devices = plan.get("devices")
        summary = plan.get("summary")

        if not isinstance(assignments, list):
            errors.append(self._error(
                "invalid_assignments", "assignments muss eine Liste sein."
            ))
            assignments = []

        if not isinstance(devices, list):
            errors.append(self._error(
                "invalid_devices", "devices muss eine Liste sein."
            ))
            devices = []

        if not isinstance(summary, dict):
            errors.append(self._error(
                "invalid_summary", "summary muss ein Dictionary sein."
            ))
            summary = {}

        device_map = {}
        for device in devices:
            if not isinstance(device, dict):
                errors.append(self._error(
                    "invalid_device", "Ungültiger Geräteeintrag."
                ))
                continue

            device_id = device.get("device_id")
            if not isinstance(device_id, str) or not device_id.strip():
                errors.append(self._error(
                    "invalid_device_id", "Ein Gerät besitzt keine gültige ID."
                ))
                continue

            if device_id in device_map:
                errors.append(self._error(
                    "duplicate_device", f"Gerät {device_id} ist mehrfach enthalten.",
                    device_id=device_id,
                ))
                continue

            device_map[device_id] = device

        signal_ids = set()
        assignments_by_device = defaultdict(list)
        assignments_by_bus = defaultdict(list)

        for item in assignments:
            if not isinstance(item, dict):
                errors.append(self._error(
                    "invalid_assignment", "Ungültiger Eintrag in assignments."
                ))
                continue

            signal_id = item.get("signal_id")
            device_id = item.get("device_id")
            function_name = item.get("function_name")
            function = item.get("function")

            if (
                not isinstance(signal_id, int)
                or isinstance(signal_id, bool)
                or signal_id <= 0
            ):
                errors.append(self._error(
                    "invalid_signal_id", "Eine Zuordnung besitzt keine Signal-ID."
                ))
                continue

            if signal_id in signal_ids:
                errors.append(self._error(
                    "duplicate_signal", f"Signal {signal_id} ist mehrfach zugeordnet.",
                    signal_id=signal_id,
                ))
            signal_ids.add(signal_id)

            if not isinstance(device_id, str) or device_id not in device_map:
                errors.append(self._error(
                    "unknown_device",
                    f"Signal {signal_id} verweist auf ein nicht geplantes Gerät.",
                    signal_id=signal_id,
                    device_id=device_id,
                ))
                continue

            if (
                not isinstance(function_name, str)
                or function_name not in self.FUNCTIONS
            ):
                errors.append(self._error(
                    "unknown_function",
                    f"Unbekannte Pico-Funktion bei Signal {signal_id}.",
                    signal_id=signal_id,
                ))
                continue

            if function != self.FUNCTIONS[function_name]:
                errors.append(self._error(
                    "function_code_mismatch",
                    f"Funktionscode und Funktionsname stimmen bei "
                    f"{signal_id} nicht überein.",
                    signal_id=signal_id,
                    device_id=device_id,
                ))

            assignments_by_device[device_id].append(item)

            bus_id = item.get("bus_id")
            if bus_id is not None:
                if (
                    not isinstance(bus_id, int)
                    or isinstance(bus_id, bool)
                    or bus_id <= 0
                ):
                    errors.append(self._error(
                        "invalid_bus_id",
                        f"Ungültige Bus-ID bei Signal {signal_id}.",
                        signal_id=signal_id,
                        device_id=device_id,
                    ))
                else:
                    assignments_by_bus[bus_id].append(item)
            elif function_name in self.PERIPHERAL_FUNCTIONS:
                errors.append(self._error(
                    "peripheral_without_bus",
                    f"Peripheriefunktion {function_name} bei {signal_id} "
                    "ist keinem Bus zugeordnet.",
                    signal_id=signal_id,
                    device_id=device_id,
                ))

            instance = item.get("peripheral_instance")
            if function_name in self.PERIPHERAL_FUNCTIONS:
                if (
                    not isinstance(instance, int)
                    or isinstance(instance, bool)
                    or not 0 <= instance < self.PERIPHERAL_INSTANCE_LIMIT
                ):
                    errors.append(self._error(
                        "invalid_peripheral_instance",
                        f"Ungültige Peripherieinstanz bei Signal {signal_id}.",
                        signal_id=signal_id,
                        device_id=device_id,
                    ))
            elif instance not in (None, 0):
                errors.append(self._error(
                    "unexpected_peripheral_instance",
                    f"Signal {signal_id} verwendet unerwartet eine "
                    "Peripherieinstanz.",
                    signal_id=signal_id,
                    device_id=device_id,
                ))

        for device_id, device in device_map.items():
            device_assignments = assignments_by_device[device_id]
            required_count = device.get("required_gpio_count")

            if (
                not isinstance(required_count, int)
                or isinstance(required_count, bool)
                or required_count != len(device_assignments)
            ):
                errors.append(self._error(
                    "gpio_count_mismatch",
                    f"GPIO-Bedarf von {device_id} stimmt nicht mit "
                    "der Anzahl der Zuordnungen überein.",
                    device_id=device_id,
                ))

            if len(device_assignments) > self.GPIO_LIMIT:
                errors.append(self._error(
                    "gpio_capacity_exceeded",
                    f"Gerät {device_id} benötigt mehr als "
                    f"{self.GPIO_LIMIT} GPIOs.",
                    device_id=device_id,
                ))

            resources = device.get("resources")
            if not isinstance(resources, dict):
                errors.append(self._error(
                    "invalid_resources",
                    f"Ressourcenangaben von {device_id} fehlen.",
                    device_id=device_id,
                ))
                continue

            function_names = [
                item.get("function_name") for item in device_assignments
            ]
            expected_pio = function_names.count("signal_generator")
            expected_adc = function_names.count("adc_input")

            if expected_pio > self.PIO_SM_LIMIT:
                errors.append(self._error(
                    "pio_capacity_exceeded",
                    f"Gerät {device_id} überschreitet die PIO-Kapazität.",
                    device_id=device_id,
                ))

            if expected_adc > self.ADC_GPIO_LIMIT:
                errors.append(self._error(
                    "adc_capacity_exceeded",
                    f"Gerät {device_id} überschreitet die ADC-Kapazität.",
                    device_id=device_id,
                ))

            if resources.get("pio_state_machines") != expected_pio:
                errors.append(self._error(
                    "pio_resource_mismatch",
                    f"PIO-Ressourcenangabe von {device_id} ist inkonsistent.",
                    device_id=device_id,
                ))

            if resources.get("adc_channels") != expected_adc:
                errors.append(self._error(
                    "adc_resource_mismatch",
                    f"ADC-Ressourcenangabe von {device_id} ist inkonsistent.",
                    device_id=device_id,
                ))

            for bus_type in ("i2c", "spi", "uart"):
                key = bus_type + "_instances"
                expected_instances = sorted({
                    item.get("peripheral_instance")
                    for item in device_assignments
                    if (
                        item.get("function_name") in self.BUS_FUNCTIONS[bus_type]
                        and isinstance(item.get("peripheral_instance"), int)
                        and not isinstance(item.get("peripheral_instance"), bool)
                    )
                })

                actual_instances = resources.get(key)
                valid_actual_instances = (
                    isinstance(actual_instances, list)
                    and all(
                        isinstance(value, int) and not isinstance(value, bool)
                        for value in actual_instances
                    )
                )
                if (
                    not valid_actual_instances
                    or sorted(actual_instances) != expected_instances
                ):
                    errors.append(self._error(
                        "peripheral_resource_mismatch",
                        f"Ressourcenangabe {key} von {device_id} ist inkonsistent.",
                        device_id=device_id,
                    ))

                if len(expected_instances) > self.PERIPHERAL_INSTANCE_LIMIT:
                    errors.append(self._error(
                        "peripheral_capacity_exceeded",
                        f"Gerät {device_id} überschreitet die Anzahl "
                        f"der {bus_type.upper()}-Instanzen.",
                        device_id=device_id,
                    ))

            planned_pins = device.get("pin_requirements")
            if not isinstance(planned_pins, list):
                errors.append(self._error(
                    "invalid_pin_requirements",
                    f"pin_requirements von {device_id} fehlen.",
                    device_id=device_id,
                ))
            else:
                planned_ids = []
                for pin in planned_pins:
                    if (
                        not isinstance(pin, dict)
                        or not isinstance(pin.get("signal_id"), int)
                        or isinstance(pin.get("signal_id"), bool)
                        or pin["signal_id"] <= 0
                    ):
                        errors.append(self._error(
                            "invalid_pin_requirement",
                            f"Ungültige Pin-Anforderung bei Gerät {device_id}.",
                            device_id=device_id,
                        ))
                        continue
                    planned_ids.append(pin["signal_id"])

                assignment_ids = [
                    item["signal_id"] for item in device_assignments
                ]
                if sorted(planned_ids) != sorted(assignment_ids):
                    errors.append(self._error(
                        "device_assignment_mismatch",
                        f"pin_requirements und assignments von "
                        f"{device_id} unterscheiden sich.",
                        device_id=device_id,
                    ))

        peripheral_owners = {}

        for bus_id, members in assignments_by_bus.items():
            functions = {item.get("function_name") for item in members}
            counts = Counter(item.get("function_name") for item in members)

            matching_types = [
                bus_type for bus_type, bus_functions in self.BUS_FUNCTIONS.items()
                if functions & bus_functions
            ]

            if len(matching_types) != 1:
                errors.append(self._error(
                    "invalid_bus_functions",
                    f"Bus {bus_id} enthält unvereinbare Funktionen.",
                ))
                continue

            bus_type = matching_types[0]

            if any(count > 1 for count in counts.values()):
                errors.append(self._error(
                    "duplicate_bus_function",
                    f"Bus {bus_id} enthält eine Busfunktion mehrfach.",
                ))

            if bus_type == "i2c":
                if (
                    counts["i2c_sda"] != 1
                    or counts["i2c_scl"] != 1
                ):
                    errors.append(self._error(
                        "incomplete_i2c",
                        f"I2C-Bus {bus_id} benötigt genau eine SDA- "
                        "und eine SCL-Leitung.",
                    ))

            if bus_type == "spi":
                if (
                    counts["spi_sck"] != 1
                    or not (counts["spi_rx"] or counts["spi_tx"])
                ):
                    errors.append(self._error(
                        "incomplete_spi",
                        f"SPI-Bus {bus_id} benötigt genau eine SCK- "
                        "und mindestens eine Datenleitung.",
                    ))

            if bus_type == "uart":
                if not functions or (
                    counts["uart_tx"] > 1 or counts["uart_rx"] > 1
                ):
                    errors.append(self._error(
                        "invalid_uart",
                        f"UART-Bus {bus_id} enthält ungültige Leitungen.",
                    ))

            bus_devices = [
                item.get("device_id") for item in members
            ]
            if (
                not all(isinstance(value, str) for value in bus_devices)
                or len(set(bus_devices)) != 1
            ):
                errors.append(self._error(
                    "bus_split_across_devices",
                    f"Bus {bus_id} ist auf mehrere oder ungültige Geräte verteilt.",
                ))
                continue

            bus_instances = [
                item.get("peripheral_instance") for item in members
            ]
            if not all(
                isinstance(value, int) and not isinstance(value, bool)
                for value in bus_instances
            ) or len(set(bus_instances)) != 1:
                errors.append(self._error(
                    "bus_instance_mismatch",
                    f"Bus {bus_id} verwendet mehrere oder ungültige "
                    "Peripherieinstanzen.",
                ))
                continue

            device_id = bus_devices[0]
            instance = bus_instances[0]

            if (
                isinstance(device_id, str)
                and isinstance(instance, int)
                and not isinstance(instance, bool)
            ):
                owner_key = (device_id, bus_type, instance)
                previous_bus = peripheral_owners.get(owner_key)

                if previous_bus is not None and previous_bus != bus_id:
                    errors.append(self._error(
                        "duplicate_peripheral_instance",
                        f"{bus_type.upper()}{instance} auf {device_id} "
                        f"wird von Bus {previous_bus} und {bus_id} verwendet.",
                        device_id=device_id,
                    ))
                else:
                    peripheral_owners[owner_key] = bus_id

        if summary.get("signal_count") != len(signal_ids):
            errors.append(self._error(
                "summary_signal_mismatch",
                "summary.signal_count stimmt nicht mit den Zuordnungen überein.",
            ))

        if summary.get("device_count") != len(device_map):
            errors.append(self._error(
                "summary_device_mismatch",
                "summary.device_count stimmt nicht mit den Geräten überein.",
            ))

        if summary.get("bus_count") != len(assignments_by_bus):
            errors.append(self._error(
                "summary_bus_mismatch",
                "summary.bus_count stimmt nicht mit den Buszuordnungen überein.",
            ))

        return self._result(errors)

    def validate_pin_assignments(self, plan, assignments):
        """Validate concrete GPIO assignments against a resource plan."""
        plan_result = self.validate_resource_plan(plan)
        if not plan_result["valid"]:
            return plan_result

        errors = []

        if not isinstance(assignments, list):
            return self._result([self._error(
                "invalid_assignments",
                "Die GPIO-Zuordnungen müssen als Liste übergeben werden.",
            )])

        expected = {
            item["signal_id"]: item for item in plan["assignments"]
        }
        seen_signals = set()
        used_gpios = set()

        for item in assignments:
            if not isinstance(item, dict):
                errors.append(self._error(
                    "invalid_assignment", "Ungültiger GPIO-Zuordnungseintrag."
                ))
                continue

            signal_id = item.get("signal_id")
            if (
                not isinstance(signal_id, int)
                or isinstance(signal_id, bool)
                or signal_id <= 0
            ):
                errors.append(self._error(
                    "invalid_signal_id", "Eine GPIO-Zuordnung besitzt keine Signal-ID."
                ))
                continue

            if signal_id in seen_signals:
                errors.append(self._error(
                    "duplicate_signal",
                    f"Signal {signal_id} ist mehrfach physisch zugeordnet.",
                    signal_id=signal_id,
                ))
                continue
            seen_signals.add(signal_id)

            requirement = expected.get(signal_id)
            if requirement is None:
                errors.append(self._error(
                    "unexpected_signal",
                    f"Signal {signal_id} ist im Ressourcenplan nicht enthalten.",
                    signal_id=signal_id,
                ))
                continue

            device_id = item.get("device_id")
            if (
                not isinstance(device_id, str)
                or device_id != requirement["device_id"]
            ):
                errors.append(self._error(
                    "device_mismatch",
                    f"Signal {signal_id} ist einem ungültigen oder "
                    "falschen Pico zugeordnet.",
                    signal_id=signal_id,
                    device_id=device_id,
                ))
                continue

            function_name = requirement["function_name"]
            if item.get("function") != requirement["function"]:
                errors.append(self._error(
                    "function_mismatch",
                    f"Funktionscode für Signal {signal_id} weicht vom "
                    "Ressourcenplan ab.",
                    signal_id=signal_id,
                    device_id=device_id,
                ))

            if (
                "function_name" in item
                and item["function_name"] != function_name
            ):
                errors.append(self._error(
                    "function_name_mismatch",
                    f"Funktionsname für Signal {signal_id} weicht "
                    "vom Ressourcenplan ab.",
                    signal_id=signal_id,
                    device_id=device_id,
                ))

            instance = item.get("peripheral_instance")
            expected_instance = requirement.get("peripheral_instance")
            if function_name in self.PERIPHERAL_FUNCTIONS:
                if instance != expected_instance:
                    errors.append(self._error(
                        "peripheral_instance_mismatch",
                        f"Peripherieinstanz für Signal {signal_id} "
                        "weicht vom Ressourcenplan ab.",
                        signal_id=signal_id,
                        device_id=device_id,
                    ))
            elif instance not in (None, 0):
                errors.append(self._error(
                    "unexpected_peripheral_instance",
                    f"Signal {signal_id} darf keine Peripherieinstanz verwenden.",
                    signal_id=signal_id,
                    device_id=device_id,
                ))

            if item.get("bus_id") != requirement.get("bus_id"):
                errors.append(self._error(
                    "bus_mismatch",
                    f"Buszuordnung für Signal {signal_id} weicht ab.",
                    signal_id=signal_id,
                    device_id=device_id,
                ))

            gpio = item.get("gpio")
            if (
                not isinstance(gpio, int)
                or isinstance(gpio, bool)
                or gpio not in self.VALID_GPIOS
            ):
                errors.append(self._error(
                    "invalid_gpio",
                    f"GPIO {gpio!r} ist nicht als Pico-GPIO verwendbar.",
                    signal_id=signal_id,
                    device_id=device_id,
                    gpio=gpio,
                ))
                continue

            gpio_key = (device_id, gpio)
            if gpio_key in used_gpios:
                errors.append(self._error(
                    "duplicate_gpio",
                    f"GPIO {gpio} auf Gerät {device_id} ist mehrfach belegt.",
                    signal_id=signal_id,
                    device_id=device_id,
                    gpio=gpio,
                ))
            used_gpios.add(gpio_key)

            if function_name == "adc_input" and gpio not in {26, 27, 28}:
                errors.append(self._error(
                    "invalid_adc_gpio",
                    f"ADC-Signal {signal_id} muss GPIO 26, 27 oder 28 verwenden.",
                    signal_id=signal_id,
                    device_id=device_id,
                    gpio=gpio,
                ))

            if function_name in self.PERIPHERAL_FUNCTIONS:
                if (
                    not isinstance(instance, int)
                    or isinstance(instance, bool)
                    or gpio not in self.PERIPHERAL_PINS[function_name].get(
                        instance, set()
                    )
                ):
                    errors.append(self._error(
                        "unsupported_peripheral_gpio",
                        f"GPIO {gpio} unterstützt {function_name} "
                        f"für Instanz {instance} nicht.",
                        signal_id=signal_id,
                        device_id=device_id,
                        gpio=gpio,
                    ))

        missing = sorted(set(expected) - seen_signals)
        for signal_id in missing:
            errors.append(self._error(
                "missing_signal",
                f"Für Signal {signal_id} fehlt eine physische GPIO-Zuordnung.",
                signal_id=signal_id,
                device_id=expected[signal_id]["device_id"],
            ))

        return self._result(errors)

    def validate_configuration(self, plan, assignments):
        """Alias for validating a complete physical configuration."""
        return self.validate_pin_assignments(plan, assignments)

    def validate(self, plan, assignments=None):
        """Validate a plan and, optionally, its physical GPIO assignments."""
        result = self.validate_resource_plan(plan)
        if not result["valid"] or assignments is None:
            return result
        return self.validate_pin_assignments(plan, assignments)

    @staticmethod
    def _error(code, message, **context):
        return {
            "code": code,
            "message": message,
            **{key: value for key, value in context.items() if value is not None},
        }

    @staticmethod
    def _result(errors):
        return {
            "valid": not errors,
            "errors": errors,
            "warnings": [],
        }
