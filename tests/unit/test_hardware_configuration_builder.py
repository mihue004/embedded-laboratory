import pytest

from core.hardware_management.hardware_configuration_builder import (
    HardwareConfigurationBuilder,
    HardwareConfigurationError,
)


class AcceptingValidator:
    def validate(self, plan, assignments):
        return True


def make_plan(assignments=None):
    assignments = assignments or []

    return {
        "analysis_id": "HA-000001",
        "devices": [
            {
                "device_id": "pico-1",
                "required_gpio_count": len(assignments),
                "resources": [],
                "pin_requirements": [],
            }
        ],
        "assignments": [
            {key: value for key, value in item.items() if key != "gpio"}
            for item in assignments
        ],
    }


def make_builder():
    return HardwareConfigurationBuilder(
        validator=AcceptingValidator()
    )


def test_build_creates_complete_firmware_configuration():
    assignments = [{
        "signal_id": 1,
        "device_id": "pico-1",
        "gpio": 2,
        "function": 2,
        "function_name": "gpio_output",
        "peripheral_instance": None,
        "bus_id": None,
        "dut_pin": "LED",
    }]

    result = make_builder().build(
        analysis={"analysis_id": "HA-000001", "buses": [], "signals": []},
        plan=make_plan(assignments),
        assignments=assignments,
        connections=[{
            "signal_id": 1,
            "device_id": "pico-1",
            "gpio": 2,
            "dut_pin": "LED",
        }],
    )

    config = result["device_configs"][0]["device_config"]

    assert config["config_version"] == 5
    assert len(config["pins"]) == 30
    assert config["pins"][2] == {
        "pin": 2,
        "function": 2,
        "peripheral_instance": 0,
        "pio_priority": 0,
        "pull": 0,
        "initial_level": 0,
        "input_filter_us": 0,
    }

    assert config["pins"][3]["function"] == 0
    assert len(config["peripherals"]["i2c"]) == 2
    assert len(config["peripherals"]["spi"]) == 2
    assert len(config["peripherals"]["uart"]) == 2

    assert config["peripherals"]["i2c"][0]["baudrate"] == 100000
    assert config["peripherals"]["spi"][0]["baudrate"] == 1000000
    assert config["peripherals"]["uart"][0]["baudrate"] == 115200


def test_build_requires_explicit_physical_connections():
    assignments = [{
        "signal_id": 1,
        "device_id": "pico-1",
        "gpio": 2,
        "function": 2,
        "function_name": "gpio_output",
        "peripheral_instance": None,
        "bus_id": None,
        "dut_pin": "LED",
    }]

    with pytest.raises(
        HardwareConfigurationError,
        match="physische Verbindung",
    ):
        make_builder().build(
            analysis={
                "analysis_id": "HA-000001",
                "buses": [],
                "signals": [],
            },
            plan=make_plan(assignments),
            assignments=assignments,
            connections=[],
        )


def test_build_rejects_duplicate_dut_pin_connections():
    assignments = [
        {
            "signal_id": 1,
            "device_id": "pico-1",
            "gpio": 2,
            "function": 2,
            "function_name": "gpio_output",
            "peripheral_instance": None,
            "bus_id": None,
            "dut_pin": "LED",
        },
        {
            "signal_id": 2,
            "device_id": "pico-1",
            "gpio": 3,
            "function": 2,
            "function_name": "gpio_output",
            "peripheral_instance": None,
            "bus_id": None,
            "dut_pin": "LED",
        },
    ]

    connections = [
        {
            "signal_id": 1,
            "device_id": "pico-1",
            "gpio": 2,
            "dut_pin": "LED",
        },
        {
            "signal_id": 2,
            "device_id": "pico-1",
            "gpio": 3,
            "dut_pin": "led",
        },
    ]

    with pytest.raises(
        HardwareConfigurationError,
        match="DUT-Pin",
    ):
        make_builder().build(
            analysis={
                "analysis_id": "HA-000001",
                "buses": [],
                "signals": [],
            },
            plan=make_plan(assignments),
            assignments=assignments,
            connections=connections,
        )


def test_build_applies_i2c_bus_parameters():
    assignments = [
        {
            "signal_id": 1,
            "device_id": "pico-1",
            "gpio": 0,
            "function": 5,
            "function_name": "i2c_sda",
            "peripheral_instance": 0,
            "bus_id": 1,
            "dut_pin": "SDA",
        },
        {
            "signal_id": 2,
            "device_id": "pico-1",
            "gpio": 1,
            "function": 6,
            "function_name": "i2c_scl",
            "peripheral_instance": 0,
            "bus_id": 1,
            "dut_pin": "SCL",
        },
    ]

    result = make_builder().build(
        analysis={
            "analysis_id": "HA-000001",
            "buses": [{
                "bus_id": 1,
                "name": "I2C-1",
                "bus_type": "i2c",
                "attributes": {"baudrate": 400000},
            }],
            "signals": [],
        },
        plan=make_plan(assignments),
        assignments=assignments,
        connections=[
            {
                "signal_id": 1,
                "device_id": "pico-1",
                "gpio": 0,
                "dut_pin": "SDA",
            },
            {
                "signal_id": 2,
                "device_id": "pico-1",
                "gpio": 1,
                "dut_pin": "SCL",
            },
        ],
    )

    config = result["device_configs"][0]["device_config"]

    assert config["pins"][0]["function"] == 5
    assert config["pins"][1]["function"] == 6
    assert config["peripherals"]["i2c"][0]["baudrate"] == 400000
    assert config["peripherals"]["i2c"][1]["baudrate"] == 100000