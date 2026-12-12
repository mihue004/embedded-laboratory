import pytest

from core.hardware_management.hardware_resource_planner import (
    HardwareResourcePlanner,
)
from core.hardware_management.hardware_validator import HardwareValidator


@pytest.fixture
def validator():
    return HardwareValidator()


@pytest.fixture
def planner():
    return HardwareResourcePlanner()


def device(device_id="pico-1"):
    return {"device_id": device_id, "connected": True}


def signal(signal_id, direction="output", attributes=None):
    return {
        "signal_id": signal_id,
        "analysis_id": "HA-000001",
        "name": signal_id,
        "direction": direction,
        "signal_type": "digital",
        "bus_id": None,
        "dut_pin": None,
        "attributes": attributes or {},
    }


def make_plan(planner, signals, buses=None, devices=None):
    buses = buses or []

    signal_ids = sorted({
        item["signal_id"]
        for item in signals
        if isinstance(item.get("signal_id"), str)
    })
    bus_ids = sorted({
        item["bus_id"]
        for item in [*signals, *buses]
        if isinstance(item.get("bus_id"), str)
    })

    signal_map = {value: index + 1 for index, value in enumerate(signal_ids)}
    bus_map = {value: index + 1 for index, value in enumerate(bus_ids)}

    normalized_signals = []
    for item in signals:
        item = dict(item)
        if item.get("signal_id") in signal_map:
            item["signal_id"] = signal_map[item["signal_id"]]
        if item.get("bus_id") in bus_map:
            item["bus_id"] = bus_map[item["bus_id"]]
        normalized_signals.append(item)

    normalized_buses = []
    for item in buses:
        item = dict(item)
        if item.get("bus_id") in bus_map:
            item["bus_id"] = bus_map[item["bus_id"]]
        normalized_buses.append(item)

    plan = planner.plan(
        "HA-000001",
        normalized_signals,
        normalized_buses,
        devices or [device()],
    )
    plan["_test_signal_ids"] = signal_map
    return plan


def physical(plan, gpio_by_signal):
    signal_map = plan["_test_signal_ids"]
    result = []

    for item in plan["assignments"]:
        signal_name = next(
            name for name, signal_id in signal_map.items()
            if signal_id == item["signal_id"]
        )
        result.append({
            **item,
            "gpio": gpio_by_signal[signal_name],
        })

    return result


def error_codes(result):
    return {item["code"] for item in result["errors"]}


def test_valid_resource_plan(validator, planner):
    result = make_plan(planner, [signal("SIG-1")])

    assert validator.validate_resource_plan(result)["valid"]


def test_resource_plan_rejects_duplicate_signal(validator, planner):
    result = make_plan(planner, [signal("SIG-1")])
    result["assignments"].append(dict(result["assignments"][0]))

    checked = validator.validate_resource_plan(result)

    assert not checked["valid"]
    assert "duplicate_signal" in error_codes(checked)


def test_resource_plan_rejects_function_code_mismatch(validator, planner):
    result = make_plan(planner, [signal("SIG-1")])
    result["assignments"][0]["function"] = 99

    checked = validator.validate_resource_plan(result)

    assert "function_code_mismatch" in error_codes(checked)


def test_resource_plan_rejects_wrong_gpio_count(validator, planner):
    result = make_plan(planner, [signal("SIG-1")])
    result["devices"][0]["required_gpio_count"] = 2

    checked = validator.validate_resource_plan(result)

    assert "gpio_count_mismatch" in error_codes(checked)


def test_resource_plan_rejects_wrong_pio_count(validator, planner):
    result = make_plan(
        planner,
        [signal(
            "SIG-1",
            direction="input",
            attributes={"pico_function": "signal_generator"},
        )],
    )
    result["devices"][0]["resources"]["pio_state_machines"] = 0

    checked = validator.validate_resource_plan(result)

    assert "pio_resource_mismatch" in error_codes(checked)


def test_valid_gpio_assignment(validator, planner):
    result = make_plan(planner, [signal("SIG-1")])

    checked = validator.validate_pin_assignments(
        result, physical(result, {"SIG-1": 4})
    )

    assert checked["valid"]


@pytest.mark.parametrize("gpio", [23, 24, 25, 29, -1, 30])
def test_rejects_invalid_gpio_numbers(validator, planner, gpio):
    result = make_plan(planner, [signal("SIG-1")])

    checked = validator.validate_pin_assignments(
        result, physical(result, {"SIG-1": gpio})
    )

    assert "invalid_gpio" in error_codes(checked)


def test_rejects_boolean_gpio(validator, planner):
    result = make_plan(planner, [signal("SIG-1")])
    assignments = physical(result, {"SIG-1": True})

    checked = validator.validate_pin_assignments(result, assignments)

    assert "invalid_gpio" in error_codes(checked)


def test_rejects_duplicate_gpio_on_same_device(validator, planner):
    result = make_plan(
        planner,
        [signal("SIG-1"), signal("SIG-2")],
    )

    checked = validator.validate_pin_assignments(
        result,
        physical(result, {"SIG-1": 4, "SIG-2": 4}),
    )

    assert "duplicate_gpio" in error_codes(checked)


def test_same_gpio_is_allowed_on_different_devices(validator, planner):
    result = make_plan(
        planner,
        [signal("SIG-1"), signal("SIG-2")],
        devices=[device("pico-1"), device("pico-2")],
    )

    assignments = physical(result, {"SIG-1": 4, "SIG-2": 4})

    assert validator.validate_pin_assignments(result, assignments)["valid"]


def test_rejects_missing_physical_assignment(validator, planner):
    result = make_plan(planner, [signal("SIG-1")])

    checked = validator.validate_pin_assignments(result, [])

    assert "missing_signal" in error_codes(checked)


def test_rejects_unplanned_signal(validator, planner):
    result = make_plan(planner, [signal("SIG-1")])
    assignments = physical(result, {"SIG-1": 4})
    assignments.append({
        **assignments[0],
        "signal_id": 999,
        "gpio": 5,
    })

    checked = validator.validate_pin_assignments(result, assignments)

    assert "unexpected_signal" in error_codes(checked)


def test_rejects_wrong_device_assignment(validator, planner):
    result = make_plan(planner, [signal("SIG-1")])
    assignments = physical(result, {"SIG-1": 4})
    assignments[0]["device_id"] = "pico-2"

    checked = validator.validate_pin_assignments(result, assignments)

    assert "device_mismatch" in error_codes(checked)


@pytest.mark.parametrize("gpio", [0, 1, 2, 3, 4, 5])
def test_adc_accepts_only_adc_gpios(validator, planner, gpio):
    result = make_plan(
        planner,
        [signal("SIG-1", attributes={})],
    )
    item = result["assignments"][0]
    item["function"] = 13
    item["function_name"] = "adc_input"
    result["devices"][0]["pin_requirements"][0]["function"] = 13
    result["devices"][0]["pin_requirements"][0]["function_name"] = "adc_input"
    result["devices"][0]["resources"]["adc_channels"] = 1

    checked = validator.validate_pin_assignments(
        result, physical(result, {"SIG-1": gpio})
    )

    assert "invalid_adc_gpio" in error_codes(checked)


@pytest.mark.parametrize(
    "function_name,instance,gpio,valid",
    [
        ("spi_rx", 0, 0, True),
        ("spi_rx", 0, 1, False),
        ("spi_tx", 0, 3, True),
        ("spi_tx", 0, 23, False),
        ("spi_sck", 1, 26, True),
        ("spi_cs", 1, 25, False),
        ("i2c_sda", 0, 28, True),
        ("i2c_scl", 0, 28, False),
        ("uart_tx", 1, 26, True),
        ("uart_rx", 1, 26, False),
    ],
)
def test_peripheral_gpio_mapping(
    validator, function_name, instance, gpio, valid
):
    assert validator.PERIPHERAL_PINS[function_name][instance].__contains__(
        gpio
    ) is valid


def test_rejects_unsupported_spi_gpio(validator, planner):
    signals = [
        {
            **signal("SIG-SCK", attributes={"bus_role": "sck"}),
            "bus_id": "BUS-1",
        },
        {
            **signal("SIG-MOSI", attributes={"bus_role": "mosi"}),
            "bus_id": "BUS-1",
        },
    ]
    buses = [{
        "bus_id": "BUS-1",
        "analysis_id": "HA-000001",
        "name": "SPI",
        "bus_type": "SPI",
        "attributes": {},
    }]

    result = make_plan(planner, signals, buses=buses)

    assignments = physical(
        result,
        {
            "SIG-SCK": 3,
            "SIG-MOSI": 0,
        },
    )

    checked = validator.validate_pin_assignments(result, assignments)

    assert not checked["valid"]
    assert "unsupported_peripheral_gpio" in error_codes(checked)


def test_rejects_missing_i2c_line(validator, planner):
    signals = [
        signal(
            1,
            attributes={"bus_role": "sda"},
        )
    ]
    buses = [{
        "bus_id": 1,
        "analysis_id": "HA-000001",
        "name": "I2C",
        "bus_type": "I2C",
        "attributes": {},
    }]

    # Planner itself rejects incomplete buses; this test verifies that
    # tampered planner output is rejected by the validator.
    result = {
        "assignments": [{
            "signal_id": 1,
            "device_id": "pico-1",
            "gpio": None,
            "function": 5,
            "function_name": "i2c_sda",
            "peripheral_instance": 0,
            "bus_id": 1,
            "dut_pin": None,
        }],
        "devices": [{
            "device_id": "pico-1",
            "required_gpio_count": 1,
            "resources": {
                "pio_state_machines": 0,
                "adc_channels": 0,
                "i2c_instances": [0],
                "spi_instances": [],
                "uart_instances": [],
            },
            "pin_requirements": [{
                "signal_id": 1,
                "device_id": "pico-1",
                "gpio": None,
                "function": 5,
                "function_name": "i2c_sda",
                "peripheral_instance": 0,
                "bus_id": 1,
                "dut_pin": None,
            }],
        }],
        "summary": {
            "signal_count": 1,
            "bus_count": 1,
            "device_count": 1,
        },
    }

    checked = validator.validate_resource_plan(result)

    assert "incomplete_i2c" in error_codes(checked)


def test_validate_combines_plan_and_gpio_checks(validator, planner):
    result = make_plan(planner, [signal("SIG-1")])

    checked = validator.validate(
        result, physical(result, {"SIG-1": 24})
    )

    assert not checked["valid"]
    assert "invalid_gpio" in error_codes(checked)


def test_rejects_duplicate_i2c_bus_function(validator, planner):
    signals = [
        {**signal("SIG-SDA", attributes={"bus_role": "sda"}), "bus_id": "BUS-1"},
        {**signal("SIG-SCL", attributes={"bus_role": "scl"}), "bus_id": "BUS-1"},
    ]
    buses = [{
        "bus_id": "BUS-1",
        "analysis_id": "HA-000001",
        "name": "I2C",
        "bus_type": "I2C",
        "attributes": {},
    }]

    result = make_plan(planner, signals, buses=buses)
    device_plan = result["devices"][0]

    duplicate = dict(result["assignments"][0])
    duplicate["signal_id"] = 999
    result["assignments"].append(duplicate)

    duplicate_pin = dict(device_plan["pin_requirements"][0])
    duplicate_pin["signal_id"] = 999
    device_plan["pin_requirements"].append(duplicate_pin)

    device_plan["required_gpio_count"] += 1
    result["summary"]["signal_count"] += 1

    checked = validator.validate_resource_plan(result)

    assert not checked["valid"]
    assert "duplicate_bus_function" in error_codes(checked)


def test_rejects_two_spi_buses_on_same_instance(validator, planner):
    signals = []
    buses = []

    for number in (1, 2):
        bus_id = f"BUS-{number}"
        buses.append({
            "bus_id": bus_id,
            "analysis_id": "HA-000001",
            "name": f"SPI {number}",
            "bus_type": "SPI",
            "attributes": {},
        })
        signals.extend([
            {
                **signal(f"SIG-SCK-{number}", attributes={"bus_role": "sck"}),
                "bus_id": bus_id,
            },
            {
                **signal(f"SIG-MOSI-{number}", attributes={"bus_role": "mosi"}),
                "bus_id": bus_id,
            },
        ])

    result = make_plan(planner, signals, buses=buses)
    device_plan = result["devices"][0]

    # Beide Busse werden absichtlich auf SPI0 gelegt.
    for item in result["assignments"]:
        if item["bus_id"] == 2:
            item["peripheral_instance"] = 0

    for item in device_plan["pin_requirements"]:
        if item["bus_id"] == 2:
            item["peripheral_instance"] = 0

    device_plan["resources"]["spi_instances"] = [0]

    checked = validator.validate_resource_plan(result)

    assert not checked["valid"]
    assert "duplicate_peripheral_instance" in error_codes(checked)


def test_rejects_missing_physical_bus_id(validator, planner):
    signals = [
        {
            **signal("SIG-SCK", attributes={"bus_role": "sck"}),
            "bus_id": "BUS-1",
        },
        {
            **signal("SIG-MOSI", attributes={"bus_role": "mosi"}),
            "bus_id": "BUS-1",
        },
    ]
    buses = [{
        "bus_id": "BUS-1",
        "analysis_id": "HA-000001",
        "name": "SPI",
        "bus_type": "SPI",
        "attributes": {},
    }]

    result = make_plan(planner, signals, buses=buses)
    assignments = physical(
        result,
        {"SIG-SCK": 2, "SIG-MOSI": 0},
    )
    assignments[0].pop("bus_id")

    checked = validator.validate_pin_assignments(result, assignments)

    assert not checked["valid"]
    assert "bus_mismatch" in error_codes(checked)

def make_spi_plan(planner):
    signals = [
        {
            **signal("SIG-SCK", attributes={"bus_role": "sck"}),
            "bus_id": "BUS-1",
        },
        {
            **signal("SIG-MOSI", attributes={"bus_role": "mosi"}),
            "bus_id": "BUS-1",
        },
    ]
    buses = [{
        "bus_id": "BUS-1",
        "analysis_id": "HA-000001",
        "name": "SPI",
        "bus_type": "SPI",
        "attributes": {},
    }]
    return make_plan(planner, signals, buses=buses)


def test_rejects_unhashable_bus_peripheral_instance(validator, planner):
    result = make_spi_plan(planner)

    for item in result["assignments"]:
        item["peripheral_instance"] = []

    for item in result["devices"][0]["pin_requirements"]:
        item["peripheral_instance"] = []

    checked = validator.validate_resource_plan(result)

    assert not checked["valid"]
    assert "bus_instance_mismatch" in error_codes(checked)


def test_rejects_unhashable_bus_device_id(validator, planner):
    result = make_spi_plan(planner)

    for item in result["assignments"]:
        item["device_id"] = []

    checked = validator.validate_resource_plan(result)

    assert not checked["valid"]
    assert "unknown_device" in error_codes(checked)


def test_rejects_unhashable_physical_device_id(validator, planner):
    result = make_plan(planner, [signal("SIG-1")])
    assignments = physical(result, {"SIG-1": 4})
    assignments[0]["device_id"] = []

    checked = validator.validate_pin_assignments(result, assignments)

    assert not checked["valid"]
    assert "device_mismatch" in error_codes(checked)