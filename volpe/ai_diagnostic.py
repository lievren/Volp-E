"""Text-first provider diagnostic. --fake is free and requires no credentials."""

import argparse
import json
import logging
from dataclasses import replace

from .config import load_config
from .core import BrainCore
from .ai_types import TurnCancelled


def main(argv=None):
    parser = argparse.ArgumentParser(description="Volp-E text conversation diagnostic")
    parser.add_argument("--config", default="config/pi-core.json")
    backend = parser.add_mutually_exclusive_group(required=True)
    backend.add_argument("--fake", action="store_true", help="free deterministic fake provider")
    backend.add_argument("--openai", action="store_true", help="real API, separate billing/credits required")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--text")
    mode.add_argument("--interactive", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    config = load_config(args.config)
    config = replace(config, ai_provider="fake" if args.fake else "openai",
                     microphone_enabled=False,
                     openai=replace(config.openai, stt_enabled=False, tts_enabled=False,
                                    expressions_enabled=False))
    core = BrainCore.from_config(config)
    try:
        if args.text is not None:
            print(json.dumps(core.chat(args.text), ensure_ascii=False))
        else:
            while True:
                try:
                    text = input("Vous > ")
                except EOFError:
                    break
                if text.strip().casefold() in {"quit", "exit"}:
                    break
                if text.strip():
                    print(core.chat(text)["text"])
        return 0
    except KeyboardInterrupt:
        core.interrupt()
        return 130
    except TurnCancelled:
        return 2
    finally:
        core.close()


if __name__ == "__main__":
    raise SystemExit(main())
