"""Serial fault injection, firmware profiles, discovery and diagnostic tests."""

import contextlib
import io
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from volpe.config import load_config
from volpe.core import BrainCore
from volpe.eyes import (COMMANDS, DIRECTIONS, EXPRESSIONS, EyesConnectionError,
                        EyesController, EyesDependencyError, EyesFirmwareError,
                        EyesPortSelectionError, EyesProtocolError, EyesResetError,
                        EyesResponse, EyesTimeoutError, SimulatedSerial)
from volpe.eyes_diagnostic import main as diagnostic


ROOT = Path(__file__).resolve().parents[1]


class FaultySerial(SimulatedSerial):
    def __init__(self, version="0.4"):
        super().__init__(version)
        self.fault = None
        self.partial_reads = False

    def write(self, data):
        if self.fault is None:
            return super().write(data)
        fault, self.fault = self.fault, None
        if isinstance(fault, Exception):
            self.writes.append(data)
            raise fault
        super().write(data)  # The command may have executed even without its ACK.
        self._pending = bytearray(fault if isinstance(fault, bytes) else b"")
        return 1 if fault == "partial_write" else len(data)

    def read_until(self, expected=b"\n", size=64):
        return super().read_until(expected, min(size, 2) if self.partial_reads else size)


class ControllerTests(unittest.TestCase):
    def controller(self, version="0.4", **kwargs):
        wire = FaultySerial(version)
        factory = Mock(return_value=wire)
        sleep = Mock()
        eyes = EyesController("/dev/test", firmware_version=version, factory=factory,
                              sleep=sleep, **kwargs)
        self.addCleanup(eyes.close)
        return eyes, wire, factory, sleep

    def test_connect_verifies_boot_and_status_without_start(self):
        eyes, wire, factory, sleep = self.controller()
        self.assertEqual(wire.writes, [])
        self.assertTrue(eyes.connect())
        self.assertEqual(wire.writes, [b"STATUS\n"])
        self.assertEqual(eyes.firmware_mode, "STOP")
        self.assertEqual(eyes.status, "connected")
        self.assertEqual(eyes.connected_port, "/dev/test")
        factory.assert_called_once_with("/dev/test", 9600, 0.5)
        sleep.assert_called_once_with(2.0)
        eyes.connect()
        factory.assert_called_once()

    def test_firmware_profiles_and_all_simple_methods(self):
        for version in ("0.3", "0.4"):
            with self.subTest(version=version):
                eyes, wire, _, _ = self.controller(version)
                self.assertEqual(eyes.start(), "OK:IDLE")
                for name in EXPRESSIONS:
                    result = getattr(eyes, name.lower())()
                    self.assertEqual(result, "OK:EXPR" if version == "0.4" else "OK:EXPR:" + name)
                    self.assertEqual(wire.writes[-1], ("EXPR:" + name + "\n").encode())
                self.assertEqual(eyes.blink(), "OK:BLINK")
                self.assertEqual(eyes.idle(), "OK:IDLE")
                self.assertEqual(eyes.interaction(), "OK:INTERACTION")
                self.assertEqual(eyes.get_status(), "STATUS:INTERACTION")
                self.assertEqual(eyes.stop(), "OK:STOP")

    def test_v04_look_intents_and_v03_rejection(self):
        eyes, wire, _, _ = self.controller()
        eyes.start()
        for direction in DIRECTIONS:
            self.assertEqual(getattr(eyes, "look_" + direction.lower())(), "OK:LOOK")
            self.assertEqual(wire.writes[-1], ("LOOK:" + direction + "\n").encode())
        v03, wire03, _, _ = self.controller("0.3")
        with self.assertRaises(ValueError):
            v03.look_left()
        self.assertEqual(wire03.writes, [])

    def test_err_not_started_is_typed_and_does_not_disconnect(self):
        eyes, wire, factory, _ = self.controller()
        with self.assertRaises(EyesFirmwareError) as error:
            eyes.happy()
        self.assertEqual(error.exception.code, "NOT_STARTED")
        self.assertEqual(error.exception.response.kind, "ERR")
        self.assertEqual(eyes.status, "connected")
        self.assertTrue(wire.is_open)
        eyes.start()
        self.assertEqual(eyes.happy(), "OK:EXPR")
        self.assertEqual(eyes.last_error, "")
        factory.assert_called_once()

    def test_lost_ack_not_replayed_and_next_call_reconnects_without_start(self):
        eyes, wire, factory, _ = self.controller()
        eyes.start()
        wire.fault = b""
        with self.assertRaises(EyesTimeoutError):
            eyes.blink()
        self.assertEqual(wire.writes.count(b"BLINK\n"), 1)
        self.assertEqual(eyes.status, "disconnected")
        self.assertFalse(wire.is_open)
        replacement = FaultySerial()
        factory.return_value = replacement
        self.assertEqual(eyes.get_status(), "STATUS:STOP")
        self.assertEqual(replacement.writes, [b"STATUS\n", b"STATUS\n"])
        with self.assertRaises(EyesFirmwareError):
            eyes.blink()
        self.assertNotIn(b"START\n", replacement.writes)

    def test_disconnect_during_write_is_not_retried(self):
        eyes, wire, factory, _ = self.controller()
        eyes.start()
        wire.fault = OSError("USB removed")
        with self.assertRaises(EyesConnectionError):
            eyes.surprised()
        self.assertEqual(wire.writes.count(b"EXPR:SURPRISED\n"), 1)
        self.assertEqual(factory.call_count, 1)
        self.assertIsNone(eyes.firmware_mode)

    def test_disconnect_during_read_closes_link(self):
        eyes, wire, factory, _ = self.controller()
        eyes.start()
        wire.read_until = Mock(side_effect=OSError("USB removed during read"))
        with self.assertRaises(EyesConnectionError):
            eyes.blink()
        self.assertFalse(wire.is_open)
        self.assertEqual(wire.writes.count(b"BLINK\n"), 1)
        factory.assert_called_once()

    def test_boot_timeout_reopens_before_sending_intent(self):
        eyes, wire, factory, _ = self.controller()
        bad_boot = FaultySerial()
        bad_boot.fault = b""
        factory.side_effect = [bad_boot, wire]
        self.assertEqual(eyes.start(), "OK:IDLE")
        self.assertEqual(bad_boot.writes, [b"STATUS\n"])
        self.assertEqual(wire.writes, [b"STATUS\n", b"START\n"])

    def test_unsolicited_lines_are_bounded(self):
        eyes, wire, _, _ = self.controller()
        eyes.start()
        wire.fault = b"\n" * 17 + b"OK:BLINK\n"
        with self.assertRaises(EyesProtocolError):
            eyes.blink()

    def test_close_waits_for_inflight_command(self):
        eyes, wire, _, _ = self.controller()
        eyes.start()
        entered, release, closed = threading.Event(), threading.Event(), threading.Event()
        write = wire.write
        def delayed(data):
            entered.set()
            release.wait(2)
            return write(data)
        wire.write = delayed
        with ThreadPoolExecutor(max_workers=2) as pool:
            command = pool.submit(eyes.blink)
            self.assertTrue(entered.wait(1))
            closing = pool.submit(lambda: (eyes.close(), closed.set()))
            try:
                self.assertFalse(closed.wait(0.02))
            finally:
                release.set()
            self.assertEqual(command.result(2), "OK:BLINK")
            closing.result(2)
        self.assertFalse(wire.is_open)

    def test_open_failure_retries_before_intent(self):
        eyes, wire, factory, sleep = self.controller()
        factory.side_effect = [OSError("absent"), OSError("absent"), wire]
        self.assertEqual(eyes.start(), "OK:IDLE")
        self.assertEqual(factory.call_count, 3)
        self.assertEqual(wire.writes, [b"STATUS\n", b"START\n"])
        self.assertEqual(sleep.call_args_list[0].args, (1.0,))

    def test_retries_bounded_and_later_call_can_recover(self):
        eyes, wire, factory, _ = self.controller(connect_attempts=2)
        factory.side_effect = OSError("absent")
        with self.assertRaises(EyesConnectionError):
            eyes.connect()
        self.assertEqual(factory.call_count, 2)
        self.assertEqual(eyes.status, "disconnected")
        factory.side_effect = None
        self.assertTrue(eyes.connect())

    def test_dependency_failure_not_retried(self):
        eyes, _, factory, _ = self.controller()
        factory.side_effect = EyesDependencyError("missing")
        with self.assertRaises(EyesDependencyError):
            eyes.connect()
        factory.assert_called_once()

    def test_wrong_banner_or_missing_banner_blocks_start(self):
        for banner in (b"VOLP-E EYES V0.3\n", b""):
            with self.subTest(banner=banner):
                eyes, wire, factory, _ = self.controller()
                wire._pending = bytearray(banner)
                with self.assertRaises(EyesProtocolError):
                    eyes.start()
                self.assertNotIn(b"START\n", wire.writes)
                self.assertFalse(wire.is_open)
                factory.assert_called_once()

    def test_reset_during_expression_invalidates_link(self):
        eyes, wire, _, _ = self.controller()
        eyes.start()
        wire.fault = b"VOLP-E EYES V0.4\nAUTONOMOUS LIFE ENGINE\n"
        with self.assertRaises(EyesResetError):
            eyes.curious()
        self.assertEqual(eyes.status, "disconnected")
        self.assertIsNone(eyes.firmware_mode)

    def test_fragmented_response_is_assembled(self):
        eyes, wire, _, _ = self.controller()
        wire.partial_reads = True
        self.assertEqual(eyes.start(), "OK:IDLE")
        self.assertEqual(eyes.send_command("EXPR:HAPPY").kind, "OK")

    def test_invalid_partial_stale_and_oversized_replies_close_link(self):
        for reply in (b"OK:BLINK", b"x" * 64, b"\xff\n", b"OK:IDLE\n", b"STATUS:ALIEN\n", b"garbage\n"):
            with self.subTest(reply=reply):
                eyes, wire, _, _ = self.controller()
                eyes.start()
                wire.fault = reply
                with self.assertRaises((EyesProtocolError, EyesTimeoutError)):
                    eyes.blink()
                self.assertFalse(wire.is_open)

    def test_partial_write_closes_link(self):
        eyes, wire, _, _ = self.controller()
        eyes.start()
        wire.fault = "partial_write"
        with self.assertRaises(EyesConnectionError):
            eyes.stop()
        self.assertEqual(wire.writes.count(b"STOP\n"), 1)

    def test_allowlist_rejects_raw_servo_values_and_newlines_before_io(self):
        eyes, wire, _, _ = self.controller()
        for command in ("PWM:0:1500", "SERVO:3:1400", "BLINK\nSTART", "blink", "", [], None):
            with self.subTest(command=command), self.assertRaises(ValueError):
                eyes.command(command)
        self.assertEqual(wire.writes, [])

    def test_disabled_and_simulation_never_import_or_open_hardware(self):
        factory = Mock(side_effect=AssertionError("hardware used"))
        with patch.dict("sys.modules", {"serial": None}):
            disabled = EyesController(factory=factory)
            self.assertEqual(disabled.command("STATUS"), "disabled")
            self.assertFalse(disabled.connect())
            with EyesController(simulate=True, factory=factory) as simulated:
                self.assertEqual(simulated.status, "simulated")
                self.assertEqual(simulated.start(), "OK:IDLE")
                self.assertEqual(simulated.happy(), "OK:EXPR")
                self.assertEqual(simulated.stop(), "OK:STOP")
        factory.assert_not_called()

    def test_simulation_reopen_resets_without_start(self):
        eyes = EyesController(simulate=True)
        self.addCleanup(eyes.close)
        eyes.start()
        eyes.close()
        self.assertEqual(eyes.get_status(), "STATUS:STOP")

    def test_concurrent_requests_keep_command_reply_pairs(self):
        eyes, wire, factory, _ = self.controller()
        eyes.start()
        with ThreadPoolExecutor(max_workers=8) as pool:
            replies = list(pool.map(lambda _: eyes.blink(), range(40)))
        self.assertEqual(replies, ["OK:BLINK"] * 40)
        self.assertEqual(wire.writes.count(b"BLINK\n"), 40)
        factory.assert_called_once()

    def test_close_does_not_send_stop_or_mask_close_failure(self):
        eyes, wire, _, _ = self.controller()
        eyes.start()
        wire.close = Mock(side_effect=OSError("unplugged"))
        eyes.close()
        eyes.close()
        self.assertNotIn(b"STOP\n", wire.writes)
        self.assertEqual(eyes.status, "disconnected")


class DiscoveryTests(unittest.TestCase):
    def test_auto_filters_and_usb_reenumeration(self):
        a = {"device": "/dev/ttyACM0", "vid": 0x2341, "pid": 0x0043, "serial_number": "UNO"}
        b = {"device": "/dev/ttyUSB0", "vid": 0x1234, "pid": 1, "serial_number": "OTHER"}
        provider = Mock(side_effect=[[a, b], [{**a, "device": "/dev/ttyACM1"}, b]])
        factory = Mock(side_effect=[FaultySerial(), FaultySerial()])
        with EyesController("auto", usb_vid=0x2341, usb_pid=0x0043, usb_serial_number="UNO",
                            ports_provider=provider, factory=factory, sleep=lambda _: None) as eyes:
            self.assertEqual(eyes.connected_port, "/dev/ttyACM0")
            eyes.close()
            eyes.connect()
            self.assertEqual(eyes.connected_port, "/dev/ttyACM1")

    def test_ambiguous_selection_opens_no_device(self):
        provider = Mock(return_value=[{"device": name, "vid": 1, "pid": 2} for name in ("A", "B")])
        factory = Mock()
        eyes = EyesController("auto", ports_provider=provider, factory=factory)
        with self.assertRaises(EyesPortSelectionError):
            eyes.connect()
        factory.assert_not_called()

    def test_no_candidate_then_device_appears(self):
        provider = Mock(side_effect=[[], [{"device": "UNO", "vid": 1, "pid": 2}]])
        factory = Mock(return_value=FaultySerial())
        with EyesController("auto", ports_provider=provider, factory=factory, sleep=lambda _: None) as eyes:
            self.assertEqual(eyes.connected_port, "UNO")
        self.assertEqual(provider.call_count, 2)


class ConfigDiagnosticTests(unittest.TestCase):
    def test_brain_core_uses_central_simulation_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = replace(load_config(ROOT / "config/pi-core.json"),
                             memory_path=Path(tmp) / "memory.sqlite3",
                             eyes_simulation=True, eyes_firmware="0.3")
            core = BrainCore.from_config(config)
            try:
                self.assertEqual(core.eyes.start(), "OK:IDLE")
                self.assertEqual(core.eyes.happy(), "OK:EXPR:HAPPY")
                self.assertEqual(core.health()["eyes"], "simulated")
            finally:
                core.close()

    def test_config_and_controller_validate_settings(self):
        config = load_config(ROOT / "config/pi-core.json")
        invalid = ({"eyes_firmware": "0.6"}, {"eyes_simulation": "false"},
                   {"serial_usb_vid": -1}, {"serial_usb_pid": True},
                   {"serial_connect_attempts": 0}, {"serial_boot_delay": -1},
                   {"serial_reconnect_delay": float("nan")}, {"serial_usb_number": 123})
        for values in invalid:
            with self.subTest(values=values), self.assertRaises(ValueError):
                replace(config, **values)
        for values in ({"baudrate": 115200}, {"timeout": 0}, {"simulate": "false"},
                       {"connect_attempts": 11}, {"boot_delay": float("inf")},
                       {"usb_vid": True}, {"firmware_version": "0.2"}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                EyesController(**values)

    def run_cli(self, *args, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with patch("builtins.input", side_effect=stdin or []):
                result = diagnostic(list(args))
        return result, out.getvalue(), err.getvalue()

    def test_diagnostic_simulated_sequence_and_default_read_only(self):
        code, out, _ = self.run_cli("--simulate")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["reply"], "STATUS:STOP")
        code, out, _ = self.run_cli("--simulate", "--command", "START", "--command", "EXPR:HAPPY", "--command", "STOP")
        self.assertEqual(code, 0)
        self.assertEqual([json.loads(line)["reply"] for line in out.splitlines()], ["OK:IDLE", "OK:EXPR", "OK:STOP"])

    def test_diagnostic_err_invalid_and_disabled_exit_codes(self):
        code, _, err = self.run_cli("--simulate", "--command", "BLINK")
        self.assertEqual(code, 3)
        self.assertIn("NOT_STARTED", err)
        self.assertEqual(self.run_cli("--simulate", "--command", "PWM:0:1500")[0], 2)
        self.assertEqual(self.run_cli()[0], 2)

    def test_diagnostic_list_does_not_open_a_device(self):
        with patch("volpe.eyes_diagnostic.list_serial_ports", return_value=[]), patch("volpe.eyes_diagnostic.EyesController") as controller:
            self.assertEqual(self.run_cli("--list")[0], 0)
            controller.from_config.assert_not_called()

    def test_diagnostic_interactive_keeps_one_session(self):
        code, out, _ = self.run_cli("--simulate", "--interactive", stdin=["START", "BLINK", "STOP", "QUIT"])
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 3)

    def test_response_parser(self):
        self.assertEqual(EyesResponse.parse("ERR:NOT_STARTED").value, "NOT_STARTED")
        self.assertEqual(EyesResponse.parse("OK").kind, "OK")
        for invalid in ("ERR", "STATUS", "garbage"):
            with self.assertRaises(EyesProtocolError):
                EyesResponse.parse(invalid)


if __name__ == "__main__":
    unittest.main()
