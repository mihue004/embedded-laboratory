"""Live safety checks for universal Pico devices."""


class DeviceSafetyError(RuntimeError):
    """Raised when a Pico cannot be safely used."""


class DeviceSafety:
    EXPECTED_FIRMWARE = "0.1.0"
    EXPECTED_PROTOCOL = 1
    EXPECTED_CONFIG = 5

    def __init__(self, device_manager, communication):
        self.device_manager = device_manager
        self.communication = communication

    def connect_and_verify(self, device_id):
        overview = self.device_manager.get_device_overview()

        device = next(
            (
                item for item in overview["devices"]
                if item.get("device_id") == device_id
            ),
            None,
        )

        if device is None:
            raise ValueError("Unknown device")

        if not device.get("connected") or not device.get("port"):
            raise DeviceSafetyError("Device is not connected")

        if not self.communication.connect(device_id, device["port"]):
            raise DeviceSafetyError("Device connection failed")

        if not self.communication.is_connected(device_id):
            raise DeviceSafetyError("Device communication is not active")

        version = self.communication.get_version(device_id)

        expected = {
            "firmware_version": self.EXPECTED_FIRMWARE,
            "protocol_version": self.EXPECTED_PROTOCOL,
            "config_version": self.EXPECTED_CONFIG,
        }

        if version != expected:
            raise DeviceSafetyError(
                f"Incompatible Pico firmware: {version!r}; "
                f"expected {expected!r}"
            )

        return version

    def read_configuration(self, device_id):
        self.connect_and_verify(device_id)
        configuration = self.communication.get_config(device_id)

        if (
            not isinstance(configuration, dict)
            or configuration.get("config_version") != self.EXPECTED_CONFIG
        ):
            raise DeviceSafetyError(
                "Device returned an incompatible configuration"
            )

        return configuration

    def apply_configuration(self, device_id, desired_configuration):
        if not isinstance(desired_configuration, dict):
            raise ValueError("Configuration must be an object")

        desired = dict(desired_configuration)
        requested_version = desired.setdefault(
            "config_version", self.EXPECTED_CONFIG
        )

        if requested_version != self.EXPECTED_CONFIG:
            raise DeviceSafetyError(
                "Requested configuration version is not supported"
            )

        self.connect_and_verify(device_id)

        self.communication.set_config(device_id, desired)
        actual = self.communication.get_config(device_id)

        if actual != desired:
            raise DeviceSafetyError(
                "Configuration readback does not match the requested "
                "configuration. Device state is not verified."
            )

        return actual
