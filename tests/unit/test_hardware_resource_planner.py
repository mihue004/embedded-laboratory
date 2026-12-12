import pytest

from core.hardware_management.hardware_resource_planner import (
    HardwarePlanningError,
    HardwareResourcePlanner,
)


@pytest.fixture
def planner():
    return HardwareResourcePlanner()


def device(device_id="pico-1", connected=True):
    return {
        "device_id": device_id,
        "connected": connected,
    }


def signal(
    signal_id,
    direction="output",
    signal_type="digital",
    bus_id=None,
    attributes=None,
):
    return {
        "signal_id": signal_id,
        "analysis_id": "HA-000001",
        "name": f"SIG-{signal_id}",
        "direction": direction,
        "signal_type": signal_type,
        "bus_id": bus_id,
        "dut_pin": None,
        "attributes": attributes or {},
    }


def bus(bus_id, bus_type):
    return {
        "bus_id": bus_id,
        "analysis_id": "HA-000001",
        "name": f"BUS-{bus_id}",
        "bus_type": bus_type,
        "attributes": {},
    }


def plan(planner, signals, buses=None, devices=None):
    return planner.plan(
        "HA-000001",
        signals,
        buses or [],
        devices or [device()],
    )


def assignment(result, signal_id):
    return next(
        item for item in result["assignments"]
        if item["signal_id"] == signal_id
    )


def test_dut_output_becomes_pico_gpio_input(planner):
    result = plan(
        planner,
        [signal(1, direction="output")],
    )

    item = assignment(result, 1)

    assert item["function_name"] == "gpio_input"
    assert item["function"] == 1


def test_dut_input_becomes_pico_gpio_output(planner):
    result = plan(
        planner,
        [signal(1, direction="input")],
    )

    item = assignment(result, 1)

    assert item["function_name"] == "gpio_output"
    assert item["function"] == 2


def test_analog_dut_output_uses_adc(planner):
    result = plan(
        planner,
        [signal(1, direction="output", signal_type="analog")],
    )

    item = assignment(result, 1)

    assert item["function_name"] == "adc_input"
    assert result["devices"][0]["resources"]["adc_channels"] == 1


def test_analyzer_does_not_consume_pio(planner):
    result = plan(
        planner,
        [
            signal(
                1,
                direction="output",
                attributes={"pico_function": "signal_analyzer"},
            )
        ],
    )

    resources = result["devices"][0]["resources"]

    assert resources["pio_state_machines"] == 0
    assert assignment(result, 1)["function"] == 4


def test_generator_consumes_one_pio_state_machine(planner):
    result = plan(
        planner,
        [
            signal(
                1,
                direction="input",
                attributes={
                    "pico_function": "signal_generator",
                    "frequency_hz": 1000,
                    "duty_percent": 50,
                },
            )
        ],
    )

    assert result["devices"][0]["resources"]["pio_state_machines"] == 1


def test_generators_are_distributed_across_multiple_devices(planner):
    signals = [
        signal(
            index + 1,
            direction="input",
            attributes={"pico_function": "signal_generator"},
        )
        for index in range(13)
    ]

    result = plan(
        planner,
        signals,
        devices=[device("pico-1"), device("pico-2")],
    )

    assert result["summary"]["device_count"] == 2
    assert sum(
        item["resources"]["pio_state_machines"]
        for item in result["devices"]
    ) == 13

    assert all(
        item["resources"]["pio_state_machines"] <= 12
        for item in result["devices"]
    )


def test_generator_capacity_is_enforced(planner):
    signals = [
        signal(
            index + 1,
            direction="input",
            attributes={"pico_function": "signal_generator"},
        )
        for index in range(13)
    ]

    with pytest.raises(HardwarePlanningError, match="Ressourcen"):
        plan(planner, signals)


def test_i2c_bus_is_allocated_as_one_resource_group(planner):
    signals = [
        signal(
            1,
            direction="bidirectional",
            bus_id=1,
            attributes={"bus_role": "sda"},
        ),
        signal(
            2,
            direction="bidirectional",
            bus_id=1,
            attributes={"bus_role": "scl"},
        ),
    ]

    result = plan(
        planner,
        signals,
        buses=[bus(1, "I2C")],
    )

    assert {
        assignment(result, 1)["function_name"],
        assignment(result, 2)["function_name"],
    } == {"i2c_sda", "i2c_scl"}

    assert assignment(result, 1)["device_id"] == (
        assignment(result, 2)["device_id"]
    )

    assert assignment(result, 1)["peripheral_instance"] == (
        assignment(result, 2)["peripheral_instance"]
    )


def test_spi_bus_maps_data_directions_from_dut_perspective(planner):
    signals = [
        signal(
            1,
            direction="output",
            bus_id=1,
            attributes={"bus_role": "mosi"},
        ),
        signal(
            2,
            direction="input",
            bus_id=1,
            attributes={"bus_role": "miso"},
        ),
        signal(
            3,
            direction="output",
            bus_id=1,
            attributes={"bus_role": "sck"},
        ),
    ]

    result = plan(
        planner,
        signals,
        buses=[bus(1, "SPI")],
    )

    assert assignment(result, 1)["function_name"] == "spi_rx"
    assert assignment(result, 2)["function_name"] == "spi_tx"
    assert assignment(result, 3)["function_name"] == "spi_sck"


def test_uart_direction_is_reversed_for_pico(planner):
    signals = [
        signal(
            1,
            direction="output",
            bus_id=1,
            attributes={"bus_role": "tx"},
        ),
        signal(
            2,
            direction="input",
            bus_id=1,
            attributes={"bus_role": "rx"},
        ),
    ]

    result = plan(
        planner,
        signals,
        buses=[bus(1, "UART")],
    )

    assert assignment(result, 1)["function_name"] == "uart_rx"
    assert assignment(result, 2)["function_name"] == "uart_tx"


def test_spi_bus_without_clock_is_rejected(planner):
    signals = [
        signal(
            1,
            direction="output",
            bus_id=1,
            attributes={"bus_role": "mosi"},
        )
    ]

    with pytest.raises(HardwarePlanningError, match="SCK"):
        plan(
            planner,
            signals,
            buses=[bus(1, "SPI")],
        )


def test_bus_signal_requires_explicit_role(planner):
    signals = [
        signal(1, direction="bidirectional", bus_id=1),
        signal(
            2,
            direction="bidirectional",
            bus_id=1,
            attributes={"bus_role": "scl"},
        ),
    ]

    with pytest.raises(HardwarePlanningError, match="bus_role"):
        plan(
            planner,
            signals,
            buses=[bus(1, "I2C")],
        )


def test_analog_dut_input_is_rejected(planner):
    with pytest.raises(HardwarePlanningError, match="Analogsignal"):
        plan(
            planner,
            [signal(1, direction="input", signal_type="analog")],
        )


def test_disconnected_devices_are_not_used(planner):
    result = plan(
        planner,
        [signal(1)],
        devices=[
            device("pico-offline", connected=False),
            device("pico-online", connected=True),
        ],
    )

    assert result["devices"][0]["device_id"] == "pico-online"


def test_no_connected_device_is_rejected(planner):
    with pytest.raises(HardwarePlanningError, match="Keine verbundenen"):
        plan(
            planner,
            [signal(1)],
            devices=[device("pico-offline", connected=False)],
        )


def test_gpio_numbers_are_not_assigned(planner):
    result = plan(
        planner,
        [signal(1)],
    )

    assert assignment(result, 1)["gpio"] is None
