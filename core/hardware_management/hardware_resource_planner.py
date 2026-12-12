"""Deterministic resource planning for universal Pico devices."""

from copy import deepcopy


class HardwarePlanningError(ValueError):
    """Raised when a hardware resource plan cannot be created."""


class HardwareResourcePlanner:
    """Assign logical hardware requirements to connected Pico devices.

    GPIO numbers are deliberately not assigned here. The planner only
    determines the required pin functions and peripheral resources.
    """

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

    GENERATOR_MIN_FREQUENCY = 1
    GENERATOR_MAX_FREQUENCY = 10_000
    GENERATOR_MIN_DUTY = 1
    GENERATOR_MAX_DUTY = 99

    def plan(self, analysis_id, signals, buses, devices):
        """Create a deterministic resource plan.

        Args:
            analysis_id: ID of the hardware analysis.
            signals: Result of HardwareManager.list_signals().
            buses: Result of HardwareManager.list_buses().
            devices: Connected device records containing device_id and
                optionally connected.

        Returns:
            A dictionary containing per-device resource allocations and
            logical pin requirements. No GPIO numbers are assigned.
        """
        if not isinstance(analysis_id, str) or not analysis_id.strip():
            raise HardwarePlanningError("Ungültige Analyse-ID.")

        if not isinstance(signals, list) or not isinstance(buses, list):
            raise HardwarePlanningError(
                "Signale und Busse müssen als Listen übergeben werden."
            )

        if not isinstance(devices, list):
            raise HardwarePlanningError(
                "Die Geräteliste muss eine Liste sein."
            )

        device_states = self._prepare_devices(devices)
        signal_map = self._prepare_signals(analysis_id, signals)
        bus_map = self._prepare_buses(analysis_id, buses)

        if not device_states:
            raise HardwarePlanningError(
                "Keine verbundenen Pico-Geräte verfügbar."
            )

        bus_signals = {bus_id: [] for bus_id in bus_map}
        standalone_signals = []

        for signal in signal_map.values():
            bus_id = signal.get("bus_id")

            if bus_id is None:
                standalone_signals.append(signal)
                continue

            if bus_id not in bus_map:
                raise HardwarePlanningError(
                    f"Signal {signal['signal_id']} verweist auf "
                    f"einen unbekannten Bus {bus_id}."
                )

            bus_signals[bus_id].append(signal)

        assignments = []

        # Buses are allocated first because their signals must remain
        # together on one device and consume a peripheral instance.
        for bus_id in sorted(bus_map):
            bus = bus_map[bus_id]
            members = bus_signals[bus_id]

            if not members:
                raise HardwarePlanningError(
                    f"Bus {bus_id} enthält keine Signale."
                )

            requirements = self._plan_bus(bus, members)
            state = self._select_device(
                device_states,
                gpio_count=len(requirements),
                peripheral_type=bus["bus_type"],
            )

            instance = self._allocate_peripheral(
                state, bus["bus_type"]
            )

            for requirement in requirements:
                assignment = self._make_assignment(
                    requirement["signal"],
                    state["device_id"],
                    requirement["function"],
                    bus_id=bus_id,
                    peripheral_instance=instance,
                )
                state["pin_requirements"].append(assignment)
                assignments.append(assignment)

            state["required_gpio_count"] += len(requirements)

        for signal in sorted(
            standalone_signals,
            key=lambda item: item["signal_id"],
        ):
            function = self._plan_standalone_signal(signal)

            state = self._select_device(
                device_states,
                gpio_count=1,
                needs_pio=function == "signal_generator",
                needs_adc=function == "adc_input",
            )

            if function == "signal_generator":
                state["pio_state_machines"] += 1

            if function == "adc_input":
                state["adc_channels"] += 1

            assignment = self._make_assignment(
                signal,
                state["device_id"],
                function,
            )
            state["pin_requirements"].append(assignment)
            assignments.append(assignment)
            state["required_gpio_count"] += 1

        planned_devices = []

        for state in sorted(
            device_states,
            key=lambda item: item["device_id"],
        ):
            if not state["pin_requirements"]:
                continue

            planned_devices.append({
                "device_id": state["device_id"],
                "required_gpio_count": state["required_gpio_count"],
                "resources": {
                    "pio_state_machines": state["pio_state_machines"],
                    "adc_channels": state["adc_channels"],
                    "i2c_instances": sorted(state["i2c_instances"]),
                    "spi_instances": sorted(state["spi_instances"]),
                    "uart_instances": sorted(state["uart_instances"]),
                },
                "pin_requirements": sorted(
                    state["pin_requirements"],
                    key=lambda item: item["signal_id"],
                ),
            })

        return {
            "planner_version": 1,
            "analysis_id": analysis_id,
            "devices": planned_devices,
            "assignments": sorted(
                assignments,
                key=lambda item: (
                    item["device_id"],
                    item["signal_id"],
                ),
            ),
            "summary": {
                "signal_count": len(signal_map),
                "bus_count": len(bus_map),
                "device_count": len(planned_devices),
            },
        }

    def _prepare_devices(self, devices):
        states = []

        for device in devices:
            if not isinstance(device, dict):
                raise HardwarePlanningError(
                    "Ungültiger Geräteeintrag."
                )

            device_id = device.get("device_id")

            if not isinstance(device_id, str) or not device_id.strip():
                raise HardwarePlanningError(
                    "Ein Gerät besitzt keine gültige device_id."
                )

            if device.get("connected", True) is False:
                continue

            states.append({
                "device_id": device_id,
                "required_gpio_count": 0,
                "pio_state_machines": 0,
                "adc_channels": 0,
                "i2c_instances": set(),
                "spi_instances": set(),
                "uart_instances": set(),
                "pin_requirements": [],
            })

        ids = [state["device_id"] for state in states]
        if len(ids) != len(set(ids)):
            raise HardwarePlanningError(
                "Die Geräteliste enthält doppelte device_id-Werte."
            )

        return sorted(states, key=lambda item: item["device_id"])

    def _prepare_signals(self, analysis_id, signals):
        result = {}

        for signal in signals:
            if not isinstance(signal, dict):
                raise HardwarePlanningError(
                    "Ungültiger Signaleintrag."
                )

            signal_id = signal.get("signal_id")
            if (
                not isinstance(signal_id, int)
                or isinstance(signal_id, bool)
                or signal_id <= 0
            ):
                raise HardwarePlanningError(
                    "Ein Signal besitzt keine gültige signal_id."
                )

            if signal_id in result:
                raise HardwarePlanningError(
                    f"Signal-ID {signal_id} ist mehrfach vorhanden."
                )

            if signal.get("analysis_id") != analysis_id:
                raise HardwarePlanningError(
                    f"Signal {signal_id} gehört nicht zur Analyse "
                    f"{analysis_id}."
                )

            attributes = signal.get("attributes", {})
            if not isinstance(attributes, dict):
                raise HardwarePlanningError(
                    f"Ungültige Attribute für Signal {signal_id}."
                )

            normalized = deepcopy(signal)
            normalized["attributes"] = attributes
            result[signal_id] = normalized

        return result

    def _prepare_buses(self, analysis_id, buses):
        result = {}

        for bus in buses:
            if not isinstance(bus, dict):
                raise HardwarePlanningError("Ungültiger Busseintrag.")

            bus_id = bus.get("bus_id")
            bus_type = str(bus.get("bus_type", "")).upper()

            if (
                not isinstance(bus_id, int)
                or isinstance(bus_id, bool)
                or bus_id <= 0
            ):
                raise HardwarePlanningError(
                    "Ein Bus besitzt keine gültige bus_id."
                )

            if bus_id in result:
                raise HardwarePlanningError(
                    f"Bus-ID {bus_id} ist mehrfach vorhanden."
                )

            if bus.get("analysis_id") != analysis_id:
                raise HardwarePlanningError(
                    f"Bus {bus_id} gehört nicht zur Analyse "
                    f"{analysis_id}."
                )

            if bus_type not in {"I2C", "SPI", "UART"}:
                raise HardwarePlanningError(
                    f"Nicht unterstützter Bustyp: {bus_type}."
                )

            result[bus_id] = {
                **deepcopy(bus),
                "bus_type": bus_type,
            }

        return result

    def _plan_bus(self, bus, signals):
        bus_type = bus["bus_type"]
        roles = {}

        for signal in signals:
            role = signal["attributes"].get("bus_role")

            if not isinstance(role, str) or not role.strip():
                raise HardwarePlanningError(
                    f"Signal {signal['signal_id']} am Bus "
                    f"{bus['bus_id']} benötigt attributes.bus_role."
                )

            role = role.strip().lower()

            if role in roles:
                raise HardwarePlanningError(
                    f"Bus {bus['bus_id']} enthält die Rolle "
                    f"{role} mehrfach."
                )

            roles[role] = signal

        if bus_type == "I2C":
            if set(roles) != {"sda", "scl"}:
                raise HardwarePlanningError(
                    f"I2C-Bus {bus['bus_id']} benötigt genau "
                    "SDA und SCL."
                )

            mapping = {
                "sda": "i2c_sda",
                "scl": "i2c_scl",
            }

        elif bus_type == "SPI":
            allowed = {"mosi", "miso", "sck", "cs"}

            if set(roles) - allowed:
                raise HardwarePlanningError(
                    f"Unbekannte SPI-Rolle an Bus {bus['bus_id']}."
                )

            if "sck" not in roles or not (
                {"mosi", "miso"} & set(roles)
            ):
                raise HardwarePlanningError(
                    f"SPI-Bus {bus['bus_id']} benötigt SCK "
                    "und mindestens eine Datenleitung."
                )

            mapping = {
                "sck": "spi_sck",
            }

            if "cs" in roles:
                mapping["cs"] = "spi_cs"

            for role in ("mosi", "miso"):
                if role not in roles:
                    continue

                direction = roles[role]["direction"]
                if direction == "output":
                    mapping[role] = "spi_rx"
                elif direction == "input":
                    mapping[role] = "spi_tx"
                else:
                    raise HardwarePlanningError(
                        f"SPI-Datenleitung {roles[role]['signal_id']} "
                        "muss aus DUT-Sicht input oder output sein."
                    )

        else:  # UART
            if set(roles) - {"tx", "rx"} or not roles:
                raise HardwarePlanningError(
                    f"UART-Bus {bus['bus_id']} benötigt TX und/oder RX."
                )

            mapping = {}

            for role, signal in roles.items():
                direction = signal["direction"]

                if role == "tx" and direction != "output":
                    raise HardwarePlanningError(
                        f"UART-TX {signal['signal_id']} muss "
                        "ein DUT-Ausgang sein."
                    )

                if role == "rx" and direction != "input":
                    raise HardwarePlanningError(
                        f"UART-RX {signal['signal_id']} muss "
                        "ein DUT-Eingang sein."
                    )

                mapping[role] = (
                    "uart_rx" if role == "tx" else "uart_tx"
                )

        return [
            {
                "signal": roles[role],
                "function": function,
            }
            for role, function in sorted(mapping.items())
        ]

    def _plan_standalone_signal(self, signal):
        signal_id = signal["signal_id"]
        signal_type = str(signal.get("signal_type", "")).lower()
        direction = signal.get("direction")

        if direction not in {
            "input", "output", "bidirectional", "passive"
        }:
            raise HardwarePlanningError(
                f"Ungültige Richtung für Signal {signal_id}."
            )

        requested = signal["attributes"].get("pico_function")

        if requested is not None:
            if requested not in {
                "gpio_input",
                "gpio_output",
                "signal_generator",
                "signal_analyzer",
                "adc_input",
            }:
                raise HardwarePlanningError(
                    f"Nicht unterstützte Pico-Funktion "
                    f"{requested} für Signal {signal_id}."
                )

            function = requested
        elif signal_type in {"analog", "analogue"}:
            if direction != "output":
                raise HardwarePlanningError(
                    f"Analogsignal {signal_id}: Der Pico unterstützt "
                    "hier nur das Einlesen eines DUT-Ausgangs."
                )
            function = "adc_input"
        elif signal_type in {"digital", "pwm"}:
            if direction == "input":
                function = "gpio_output"
            elif direction in {"output", "passive"}:
                function = "gpio_input"
            else:
                raise HardwarePlanningError(
                    f"Bidirektionales Einzelsignal {signal_id} "
                    "wird nicht automatisch geplant."
                )
        else:
            raise HardwarePlanningError(
                f"Unbekannter Signaltyp {signal_type!r} "
                f"bei {signal_id}."
            )

        input_functions = {
            "gpio_input", "signal_analyzer", "adc_input"
        }
        output_functions = {
            "gpio_output", "signal_generator"
        }

        if function in input_functions and direction == "input":
            raise HardwarePlanningError(
                f"Pico-Eingang {function} widerspricht der "
                f"DUT-Richtung von Signal {signal_id}."
            )

        if function in output_functions and direction != "input":
            raise HardwarePlanningError(
                f"Pico-Ausgang {function} widerspricht der "
                f"DUT-Richtung von Signal {signal_id}."
            )

        if function == "adc_input" and signal_type not in {
            "analog", "analogue"
        }:
            raise HardwarePlanningError(
                f"ADC-Funktion für nicht-analoges Signal {signal_id}."
            )

        if function == "signal_generator":
            self._validate_generator_parameters(signal)

        return function

    def _validate_generator_parameters(self, signal):
        attributes = signal["attributes"]

        frequency = attributes.get("frequency_hz")
        duty = attributes.get("duty_percent")

        if frequency is not None:
            if (
                not isinstance(frequency, (int, float))
                or isinstance(frequency, bool)
                or not self.GENERATOR_MIN_FREQUENCY
                <= frequency
                <= self.GENERATOR_MAX_FREQUENCY
            ):
                raise HardwarePlanningError(
                    f"Ungültige Generatorfrequenz bei "
                    f"{signal['signal_id']}."
                )

        if duty is not None:
            if (
                not isinstance(duty, (int, float))
                or isinstance(duty, bool)
                or not self.GENERATOR_MIN_DUTY
                <= duty
                <= self.GENERATOR_MAX_DUTY
            ):
                raise HardwarePlanningError(
                    f"Ungültiger Tastgrad bei {signal['signal_id']}."
                )

    def _select_device(
        self,
        states,
        gpio_count,
        needs_pio=False,
        needs_adc=False,
        peripheral_type=None,
    ):
        candidates = []

        for state in states:
            if (
                state["required_gpio_count"] + gpio_count
                > self.GPIO_LIMIT
            ):
                continue

            if (
                needs_pio
                and state["pio_state_machines"] >= self.PIO_SM_LIMIT
            ):
                continue

            if (
                needs_adc
                and state["adc_channels"] >= self.ADC_GPIO_LIMIT
            ):
                continue

            if peripheral_type:
                key = peripheral_type.lower() + "_instances"
                if len(state[key]) >= self.PERIPHERAL_INSTANCE_LIMIT:
                    continue

            candidates.append(state)

        if not candidates:
            raise HardwarePlanningError(
                "Die verfügbaren Pico-Geräte haben nicht genügend "
                "freie Ressourcen für die Anforderungen."
            )

        return min(
            candidates,
            key=lambda state: (
                state["required_gpio_count"],
                state["pio_state_machines"],
                state["device_id"],
            ),
        )

    def _allocate_peripheral(self, state, bus_type):
        key = bus_type.lower() + "_instances"

        for instance in range(self.PERIPHERAL_INSTANCE_LIMIT):
            if instance not in state[key]:
                state[key].add(instance)
                return instance

        raise HardwarePlanningError(
            f"Keine freie {bus_type}-Peripherieinstanz verfügbar."
        )

    def _make_assignment(
        self,
        signal,
        device_id,
        function,
        bus_id=None,
        peripheral_instance=None,
    ):
        return {
            "signal_id": signal["signal_id"],
            "device_id": device_id,
            "gpio": None,
            "function": self.FUNCTIONS[function],
            "function_name": function,
            "peripheral_instance": peripheral_instance,
            "bus_id": bus_id,
            "dut_pin": signal.get("dut_pin"),
        }
