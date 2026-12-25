"""Run the actual Companion status formatter without a browser or microphone."""
import shutil
import subprocess
import unittest

from volpe.conversation_ui import HTML


@unittest.skipUnless(shutil.which("node"), "Node.js required for the Companion UI")
class TurnDiagnosticsTests(unittest.TestCase):
    def test_companion_guidance(self):
        formatter = HTML[HTML.index("function turnNotice("):HTML.index("function render(s)")]
        checks = """
const assert = require('node:assert/strict');
const show = (audio, stt={}, text={}) => turnNotice(audio,{channels:{stt,text}},true);
assert.match(show({capture:'reconnecting'}),/USB/);
assert.match(show({turn_error:'empty_transcript'}),/Aucun mot/);
assert.match(show({input_error:'utterance_too_short'}),/trop bref/);
assert.match(show({turn_error:'budget'}),/plafonds/);
assert.match(show({}, {state:'offline',reason:'network',retry_in_seconds:3.2}),/4 s/);
assert.match(show({}, {state:'offline',reason:'network',retry_in_seconds:0}),/nouvelle phrase/);
assert.match(show({}, {}, {state:'offline',reason:'service'}),/distant/);
assert.match(show({turn_error:'network'}, {state:'unknown'}),/nouvelle phrase/);
assert.match(show({turn_error:'network'}, {state:'online'}),/rétablie/);
assert.equal(show({turn_error:'empty_transcript',processing:true}),'');
assert.equal(show({}, {state:'online'}),'');
"""
        subprocess.run(["node", "-"], input=(formatter + checks).encode(), check=True, timeout=10)
