"""Manual diagnostic: python3 -m volpe.eyes_diagnostic --simulate --interactive."""

import argparse
import json
import logging
import sys
from dataclasses import replace
from pathlib import Path

from .config import load_config
from .eyes import EyesController, EyesError, EyesFirmwareError, list_serial_ports


def main(argv=None):
    parser = argparse.ArgumentParser(description="Volp-E Eyes USB diagnostic; never sends START implicitly")
    parser.add_argument("--config", default=str(Path(__file__).resolve().parents[1] / "config/pi-core.json"))
    parser.add_argument("--port", help="stable device path, COM port or auto")
    parser.add_argument("--firmware", choices=("0.3", "0.4", "0.5", "0.6", "0.7", "0.8", "0.9", "0.10", "0.11","0.12","0.13","0.14"))
    parser.add_argument("--simulate", action="store_true", default=None)
    parser.add_argument("--vid", type=lambda v: int(v, 0), help="USB vendor ID, decimal or 0xNNNN")
    parser.add_argument("--pid", type=lambda v: int(v, 0), help="USB product ID, decimal or 0xNNNN")
    parser.add_argument("--serial-number", help="USB serial number for unambiguous discovery")
    parser.add_argument("--timeout", type=float)
    parser.add_argument("--boot-delay", type=float)
    parser.add_argument("--attempts", type=int)
    parser.add_argument("--verbose", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="enumerate without opening any device")
    mode.add_argument("--interactive", action="store_true")
    mode.add_argument("--command", action="append", help="repeat to send ordered commands on the same connection")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stderr)
    eyes = None
    try:
        if args.list:
            print(json.dumps(list_serial_ports(), ensure_ascii=False))
            return 0
        config = load_config(args.config)
        overrides = {key: value for key, value in (
            ("serial_port", args.port), ("eyes_firmware", args.firmware),
            ("eyes_simulation", args.simulate), ("serial_usb_vid", args.vid),
            ("serial_usb_pid", args.pid), ("serial_usb_number", args.serial_number),
            ("serial_timeout", args.timeout), ("serial_boot_delay", args.boot_delay),
            ("serial_connect_attempts", args.attempts)) if value is not None}
        config = replace(config, **overrides)
        eyes = EyesController.from_config(config)
        if not eyes.enabled:
            raise ValueError("configure --port <device|auto> or use --simulate")

        def execute(command):
            try:
                command = command.strip().upper()
                response = eyes.send_command(command)
                print(json.dumps({"command": command, "reply": response.raw,
                                  "kind": response.kind, "value": response.value,
                                  "connection": eyes.status, "port": eyes.connected_port,
                                  "firmware": eyes.firmware_version}, ensure_ascii=False))
                return 0
            except EyesFirmwareError as exc:
                print(json.dumps({"command": command, "kind": "ERR", "error": exc.code,
                                  "reply": exc.response.raw}), file=sys.stderr)
                return 3
            except (EyesError, ValueError) as exc:
                print(json.dumps({"command": command, "error": str(exc),
                                  "connection": eyes.status}), file=sys.stderr)
                return 2

        if args.interactive:
            print("START explicite pour activer. STATUS, BLINK, EXPR:HAPPY, MODE:IDLE, STOP. QUIT pour quitter.", file=sys.stderr)
            print("QUIT ferme USB sans envoyer STOP ; l'animation Arduino peut continuer.", file=sys.stderr)
            while True:
                try:
                    command = input("eyes> ")
                except EOFError:
                    break
                if command.strip().upper() in {"QUIT", "EXIT"}:
                    break
                if command.strip():
                    execute(command)
            return 0
        for command in args.command or ["STATUS"]:
            result = execute(command)
            if result:
                return result
        return 0
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        if eyes is not None:
            eyes.close()


if __name__ == "__main__":
    raise SystemExit(main())
