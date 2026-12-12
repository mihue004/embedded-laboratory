from unittest.mock import Mock

import pytest

from host.testbench.device_safety import (
    DeviceSafety,
    DeviceSafetyError,
)


DEVICE_ID = "usb:2e8a:0009:ABC123"

DEVICE = {
    "device_id": DEVICE_ID,
    "connected": True,
    "port": "/dev/ttyACM0",
}

VERSION = {
    "firmware_version": "0.1.0",
    "protocol_version": 1,
    "config_version": 5,
}

CONFIG = {
    "config_version": 5,
    "pins": [],
    "peripherals": {},
}


@pytest.fixture
def safety():
    manager = Mock()
    manager.get_device_overview.return_value = {"devices": [DEVICE]}

    communication = Mock()
    communication.connect.return_value = True
    communication.is_connected.return_value = True
    communication.get_version.return_value = VERSION

    return DeviceSafety(manager, communication), communication


def test_accepts_connected_compatible_device(safety):
    service, communication = safety

    result = service.connect_and_verify(DEVICE_ID)

    assert result == VERSION
    communication.connect.assert_called_once_with(
        DEVICE_ID, "/dev/ttyACM0"
    )
    communication.get_version.assert_called_once_with(DEVICE_ID)


def test_rejects_unknown_device(safety):
    service, _ = safety
    service.device_manager.get_device_overview.return_value = {
        "devices": []
    }

    with pytest.raises(ValueError, match="Unknown device"):
        service.connect_and_verify(DEVICE_ID)


def test_rejects_disconnected_device(safety):
    service, communication = safety
    service.device_manager.get_device_overview.return_value = {
        "devices": [{**DEVICE, "connected": False, "port": None}]
    }

    with pytest.raises(DeviceSafetyError, match="not connected"):
        service.connect_and_verify(DEVICE_ID)

    communication.connect.assert_not_called()


@pytest.mark.parametrize(
    "version",
    [
        {**VERSION, "firmware_version": "0.2.0"},
        {**VERSION, "protocol_version": 2},
        {**VERSION, "config_version": 4},
    ],
)
def test_rejects_incompatible_firmware(safety, version):
    service, communication = safety
    communication.get_version.return_value = version

    with pytest.raises(DeviceSafetyError, match="Incompatible"):
        service.connect_and_verify(DEVICE_ID)


def test_rejects_inactive_communication(safety):
    service, communication = safety
    communication.is_connected.return_value = False

    with pytest.raises(DeviceSafetyError, match="not active"):
        service.connect_and_verify(DEVICE_ID)

    communication.get_version.assert_not_called()


def test_reads_configuration_only_after_firmware_check(safety):
    service, communication = safety
    communication.get_config.return_value = CONFIG

    assert service.read_configuration(DEVICE_ID) == CONFIG
    communication.get_config.assert_called_once_with(DEVICE_ID)


def test_rejects_wrong_readback_version(safety):
    service, communication = safety
    communication.get_config.return_value = {
        **CONFIG,
        "config_version": 4,
    }

    with pytest.raises(DeviceSafetyError, match="incompatible configuration"):
        service.read_configuration(DEVICE_ID)


def test_applies_and_verifies_exact_configuration(safety):
    service, communication = safety
    communication.get_config.return_value = CONFIG

    result = service.apply_configuration(DEVICE_ID, {
        "pins": [],
        "peripherals": {},
    })

    communication.set_config.assert_called_once_with(
        DEVICE_ID, CONFIG
    )
    assert result == CONFIG


def test_rejects_mismatching_readback(safety):
    service, communication = safety
    communication.get_config.return_value = {
        **CONFIG,
        "pins": [{"pin": 0, "function": 2}],
    }

    with pytest.raises(DeviceSafetyError, match="does not match"):
        service.apply_configuration(
            DEVICE_ID,
            {"pins": [], "peripherals": {}},
        )


def test_rejects_unsupported_requested_config_version(safety):
    service, communication = safety

    with pytest.raises(DeviceSafetyError, match="not supported"):
        service.apply_configuration(
            DEVICE_ID,
            {
                "config_version": 4,
                "pins": [],
                "peripherals": {},
            },
        )

    communication.set_config.assert_not_called()


def test_rejects_failed_readback_after_configuration_write(safety):
    service, communication = safety
    communication.get_config.side_effect = TimeoutError(
        "Timeout waiting for Pico response"
    )

    with pytest.raises(TimeoutError, match="Timeout"):
        service.apply_configuration(
            DEVICE_ID,
            {"pins": [], "peripherals": {}},
        )

    communication.set_config.assert_called_once_with(
        DEVICE_ID,
        CONFIG,
    )
    communication.get_config.assert_called_once_with(DEVICE_ID)