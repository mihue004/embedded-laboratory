import sys
import tempfile
import unittest
from pathlib import Path

from flask import Flask

ROOT = Path(__file__).resolve().parents[3]
WEBAPP_ROOT = ROOT / "host" / "webapp"

sys.path.insert(0, str(WEBAPP_ROOT))
sys.path.insert(0, str(ROOT))

from hardware_routes import hardware_bp
from test_management.test_case_routes import test_cases_bp
from test_management.test_suite_routes import test_suites_bp
from unittest.mock import patch


class TestHardwareRoutes(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.projects_root = Path(self.temp_dir.name)

        project = self.projects_root / "test-project"
        project.mkdir()
        (project / "project.yaml").write_text(
            "id: test-project\n",
            encoding="utf-8",
        )

        app = Flask(__name__)
        app.config["TESTING"] = True
        app.config["PROJECTS_ROOT"] = self.projects_root

        app.register_blueprint(test_cases_bp, url_prefix="/test-cases")
        app.register_blueprint(test_suites_bp, url_prefix="/test-suites")
        app.register_blueprint(hardware_bp, url_prefix="/hardware")

        self.client = app.test_client()
        self.case_url = "/test-cases/api/test-project"
        self.suite_url = "/test-suites/api/test-project"
        self.analysis_url = "/hardware/api/test-project/analyses"

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_case(self):
        response = self.client.post(
            self.case_url,
            json={
                "title": "GPIO output test",
                "description": "Check GPIO behavior.",
                "objective": "Verify GPIO output.",
                "preconditions": "",
                "expected_result": "GPIO output is correct.",
                "execution_type": "hardware",
            },
        )
        self.assertEqual(response.status_code, 201)
        return response.get_json()["test_case_id"]

    def create_suite(self, test_case_id=None):
        response = self.client.post(
            self.suite_url,
            json={
                "title": "GPIO test suite",
                "description": "GPIO related tests.",
            },
        )
        self.assertEqual(response.status_code, 201)
        suite_id = response.get_json()["suite_id"]

        if test_case_id:
            response = self.client.post(
                f"{self.suite_url}/{suite_id}/test-cases",
                json={"test_case_id": test_case_id},
            )
            self.assertIn(response.status_code, (200, 201))

        return suite_id

    def test_selected_suite_creates_analysis_snapshot(self):
        case_id = self.create_case()
        suite_id = self.create_suite(case_id)

        response = self.client.post(
            self.analysis_url,
            json={
                "scope_type": "selected",
                "suite_ids": [suite_id],
            },
        )

        self.assertEqual(response.status_code, 201)
        result = response.get_json()

        self.assertEqual(result["analysis"]["status"], "draft")
        self.assertEqual(result["summary"]["suite_count"], 1)
        self.assertEqual(result["summary"]["test_case_count"], 1)
        self.assertEqual(result["summary"]["requirement_count"], 0)

        snapshot = result["analysis"]["input_snapshot"]
        self.assertEqual(
            snapshot["test_cases"][0]["test_case_id"],
            case_id,
        )

    def test_all_scope_uses_active_suites(self):
        case_id = self.create_case()
        self.create_suite(case_id)

        response = self.client.post(
            self.analysis_url,
            json={"scope_type": "all"},
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.get_json()["summary"]["suite_count"],
            1,
        )

    def test_selected_scope_rejects_unknown_suite(self):
        response = self.client.post(
            self.analysis_url,
            json={
                "scope_type": "selected",
                "suite_ids": ["TS-999999"],
            },
        )

        self.assertEqual(response.status_code, 404)

    def test_selected_scope_requires_suite_ids(self):
        response = self.client.post(
            self.analysis_url,
            json={"scope_type": "selected", "suite_ids": []},
        )

        self.assertEqual(response.status_code, 400)

    def test_all_scope_rejects_suite_ids(self):
        response = self.client.post(
            self.analysis_url,
            json={
                "scope_type": "all",
                "suite_ids": ["TS-000001"],
            },
        )

        self.assertEqual(response.status_code, 400)

    def test_empty_project_has_no_analysis_scope(self):
        response = self.client.post(
            self.analysis_url,
            json={"scope_type": "all"},
        )

        self.assertEqual(response.status_code, 400)

    @patch("hardware_routes.LLMProviderManager")
    def test_signal_analysis_creates_new_immutable_version(
        self, provider_manager_class
    ):
        case_id = self.create_case()
        suite_id = self.create_suite(case_id)

        response = self.client.post(
            self.analysis_url,
            json={
                "scope_type": "selected",
                "suite_ids": [suite_id],
            },
        )
        self.assertEqual(response.status_code, 201)
        parent = response.get_json()["analysis"]

        provider_manager_class.return_value.generate.return_value = {
            "buses": [{
                "name": "SPI1",
                "bus_type": "spi",
                "attributes": {},
            }],
            "signals": [{
                "name": "MOSI",
                "description": "SPI data",
                "dut_pin": "",
                "signal_type": "digital",
                "direction": "input",
                "voltage_min": None,
                "voltage_max": None,
                "bus_name": "SPI1",
                "attributes": {"bus_role": "mosi"},
                "sources": [{
                    "suite_id": suite_id,
                    "test_case_id": case_id,
                    "requirement_id": "",
                }],
            }],
            "findings": [],
        }

        response = self.client.post(
            f"{self.analysis_url}/{parent['analysis_id']}/signal-analysis"
        )

        self.assertEqual(response.status_code, 201)
        result = response.get_json()
        analysis = result["analysis"]

        self.assertNotEqual(
            analysis["analysis_id"],
            parent["analysis_id"],
        )
        self.assertEqual(
            analysis["scope_snapshot"]["derived_from_analysis_id"],
            parent["analysis_id"],
        )
        self.assertEqual(len(analysis["buses"]), 1)
        self.assertEqual(len(analysis["signals"]), 1)
        self.assertEqual(
            analysis["signals"][0]["sources"][0]["test_case_id"],
            case_id,
        )

        # Die Ausgangsanalyse bleibt unverändert.
        self.assertEqual(parent["signals"], [])
        self.assertEqual(parent["buses"], [])

    def test_signal_analysis_rejects_analysis_with_existing_signals(self):
        case_id = self.create_case()
        suite_id = self.create_suite(case_id)

        response = self.client.post(
            self.analysis_url,
            json={
                "scope_type": "selected",
                "suite_ids": [suite_id],
            },
        )
        parent = response.get_json()["analysis"]

        from core.hardware_management.hardware_manager import HardwareManager

        hardware_database = (
            self.projects_root
            / "test-project"
            / "hardware_management"
            / "hardware.db"
        )
        manager = HardwareManager(hardware_database)
        manager.create_signal(
            analysis_id=parent["analysis_id"],
            name="Existing",
            signal_type="digital",
            direction="input",
        )

        response = self.client.post(
            f"{self.analysis_url}/{parent['analysis_id']}/signal-analysis"
        )

        self.assertEqual(response.status_code, 409)

    @patch("hardware_routes.LLMProviderManager")
    def test_hardware_configuration_can_be_approved(
        self, provider_manager_class
    ):
        case_id = self.create_case()
        suite_id = self.create_suite(case_id)

        response = self.client.post(
            self.analysis_url,
            json={
                "scope_type": "selected",
                "suite_ids": [suite_id],
            },
        )
        self.assertEqual(response.status_code, 201)
        parent = response.get_json()["analysis"]

        provider_manager_class.return_value.generate.return_value = {
            "buses": [],
            "signals": [{
                "name": "GPIO_IN",
                "description": "Digital input",
                "dut_pin": "",
                "signal_type": "digital",
                "direction": "input",
                "voltage_min": None,
                "voltage_max": None,
                "bus_name": "",
                "attributes": {},
                "sources": [{
                    "suite_id": suite_id,
                    "test_case_id": case_id,
                    "requirement_id": "",
                }],
            }],
            "findings": [],
        }

        response = self.client.post(
            f"{self.analysis_url}/{parent['analysis_id']}/signal-analysis"
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        analysis = response.get_json()["analysis"]
        signal_id = analysis["signals"][0]["signal_id"]

        with (
            patch(
                "hardware_routes.device_manager.get_device_overview",
                return_value={
                    "devices": [{
                        "device_id": "pico-1",
                        "connected": True,
                        "assignable": True,
                    }]
                },
            ),
            patch(
                "hardware_routes.device_safety.connect_and_verify",
                return_value={
                    "firmware_version": "0.1.0",
                    "protocol_version": 1,
                    "config_version": 5,
                },
            ),
            patch(
                "hardware_routes.device_safety.read_configuration"
            ) as read_configuration,
        ):
            response = self.client.post(
                f"/hardware/api/test-project/analyses/"
                f"{analysis['analysis_id']}/configurations",
                json={
                    "assignments": [{
                        "signal_id": signal_id,
                        "gpio": 2,
                    }],
                    "connections": [{
                        "signal_id": signal_id,
                        "device_id": "pico-1",
                        "gpio": 2,
                        "dut_pin": "DUT-1",
                    }],
                },
            )

            self.assertEqual(response.status_code, 201)
            configuration = response.get_json()["configuration"]
            read_configuration.return_value = (
                configuration["device_configs"][0]["device_config"]
            )

            response = self.client.post(
                f"/hardware/api/test-project/configurations/"
                f"{configuration['config_id']}/approve"
            )

        self.assertEqual(response.status_code, 201, response.get_json())
        release = response.get_json()["release"]
        self.assertTrue(release["release_id"].startswith("HR-"))
        self.assertEqual(
            release["config_id"],
            configuration["config_id"],
        )

if __name__ == "__main__":
    unittest.main()
