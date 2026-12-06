"""Run with python3 -m volpe --config config/pi-core.json --text Bonjour."""

import argparse
import json
import logging
import signal
import threading
import time

from .api import CoreServer
from .config import load_config
from .core import BrainCore


class JsonFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                           "level": record.levelname, "service": record.name,
                           "event": record.getMessage()}, ensure_ascii=False)


def main():
    parser = argparse.ArgumentParser(description="Volp-E Pi Core V0.1 (opt-in)")
    parser.add_argument("--config", default="config/pi-core.json")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--text")
    mode.add_argument("--import-memory", metavar="LEGACY_JSON")
    args = parser.parse_args()
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    config = load_config(args.config)
    core = BrainCore.from_config(config)
    try:
        if args.text is not None:
            print(json.dumps(core.chat(args.text), ensure_ascii=False))
        elif args.import_memory:
            print(json.dumps({"imported": core.memory.import_legacy(args.import_memory)}))
        else:
            core.start_mouth()
            core.start_eyes()
            core.start_gaze()
            core.start_network_monitor()
            if config.behavior.enabled or config.behavior.hardware_intents_enabled:
                core.start_behavior()
            if config.microphone_enabled:
                core.audio.start_listening()
            with CoreServer((config.host, config.port), core) as server:
                def stop(signum, frame):
                    # shutdown must be called outside the serve_forever thread.
                    threading.Thread(target=server.shutdown, daemon=True).start()
                signal.signal(signal.SIGTERM, stop)
                signal.signal(signal.SIGINT, stop)
                logging.getLogger(__name__).info("core_started port=%d", server.server_port)
                server.serve_forever(poll_interval=0.2)
    finally:
        core.close()


if __name__ == "__main__":
    main()
