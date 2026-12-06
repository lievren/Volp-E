"""No-cost component checks: temp memory, simulated eyes, no audio/camera/display ownership."""
import argparse
import contextlib
import io
import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from volpe.config import load_config
from volpe.core import BrainCore
from volpe.behavior_diagnostic import simulate
from volpe.offline_diagnostic import main as offline_diagnostic
from volpe.mouth import MouthEngine
from volpe.mouth_ipc import MouthClient, MouthServer
from volpe.mouth_settings import MouthSettings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    args = parser.parse_args(argv)
    config = load_config(args.config)
    results = {}
    with tempfile.TemporaryDirectory() as temporary:
        temporary = Path(temporary)
        safe = replace(config, memory_path=temporary / 'test.sqlite3', ai_provider='fake', cloud_url='',
                       microphone_enabled=False, audio_enabled=False, audio_silent=True,
                       eyes_simulation=True, local_stt_model_path=None, local_recordings={},
                       mouth=replace(config.mouth, enabled=False),
                       behavior=replace(config.behavior, enabled=False, hardware_intents_enabled=False),
                       openai=replace(config.openai, stt_enabled=False, tts_enabled=False, expressions_enabled=False))
        core = BrainCore.from_config(safe)
        try:
            results['brain_and_fake_ai'] = core.chat('Bonjour')['source'] == 'fake'
            item = core.memory.set_preference('test', 'initial')
            core.memory.update(item.id, 'corrigé')
            results['memory_crud'] = core.memory.get(item.id).text == 'corrigé' and core.memory.delete(item.id)
            core.eyes.start()  # simulation only, regardless of installed configuration
            for command in ('STATUS', 'MODE:IDLE', 'EXPR:HAPPY', 'LOOK:LEFT', 'LOOK:RIGHT', 'STOP'):
                core.eyes.send_command(command)
            results['eyes_simulated_v04'] = core.eyes.firmware_mode == 'STOP'
            results['audio_disabled'] = core.audio.speak('test') == 'disabled'
            results['behavior_simulated'] = simulate(8)['violations'] == []
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                results['offline_recovery_simulated'] = offline_diagnostic() == 0
        finally:
            core.close()
        if sys.platform == 'linux':
            import time
            path = temporary / 'mouth.sock'
            settings = replace(MouthSettings(), socket_path=str(path))
            engine = MouthEngine(settings)
            server = MouthServer(engine)
            client = MouthClient(settings)
            try:
                client.start()
                client.set_state('listening')
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline and engine.snapshot()['state'] != 'listening':
                    server.poll()
                    time.sleep(.02)
                results['unix_socket_actual'] = engine.snapshot()['state'] == 'listening'
            finally:
                client.close()
                server.close()
        else:
            results['unix_socket_actual'] = None
    complete = all(value is True for value in results.values())
    print(json.dumps({'checks': results, 'all_passed': complete, 'actual_hardware_tests': False}, indent=2))
    return 0 if complete else 1


if __name__ == '__main__':
    raise SystemExit(main())
