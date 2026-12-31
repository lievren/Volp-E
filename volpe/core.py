"""Brain Core coordinates one conversation at a time on the Raspberry Pi."""

import json
import asyncio
import logging
import threading
import time
from dataclasses import asdict, dataclass

from .ai import provider_from_config
from .ai_types import TurnCancelled
from .ai_personality import VOLPE_PERSONALITY
from .memory_dialogue import MemoryDialogue, unverified_claim
from .audio import AudioManager
from .audio_interaction import ListeningContext
from .behavior import BehaviorEngine
from .behavior_runtime import BehaviorContext
from .eyes import EyesController, EyesError
from .memory import MemoryManager
from .offline import OfflineAudioAdapter
from .local_commands import command_intent
from .mouth import brain_mouth_state
from .gaze_runtime import GazeRuntime
from .voice_session import ExplicitVoiceSession, CapturePreparationError
from .servo_maintenance import ServoMaintenanceError
from .power import PowerError


class BusyError(RuntimeError):
    pass


@dataclass(frozen=True)
class ChatResult:
    text: str
    source: str
    audio: str


class BrainCore:
    def __init__(self, memory, behavior, provider, audio, eyes, clock=time.monotonic):
        self.memory, self.behavior, self.provider = memory, behavior, provider
        from .component_status import SystemTelemetry
        self._started_at = clock()
        self._telemetry = SystemTelemetry(memory.path.parent if hasattr(memory,'path') else '.', clock)
        self.offline = provider.controller
        self.audio, self.eyes, self.clock = audio, eyes, clock
        from .performance import ConversationPerformance
        self.performance=ConversationPerformance(clock)
        self.audio.performance=self.performance
        self.state = "idle"
        self._conversation = threading.Lock()
        self.memory_dialogue = MemoryDialogue(memory, clock)
        self._interrupt_lock = threading.Lock()
        self._turn_cancel = threading.Event()
        self._expressions_enabled = False
        self._eyes_start_on_boot = False
        self._manual_eyes_until = 0
        self._sensor_lock = threading.Lock()
        self._presence = None
        self._observed_at = None
        self._autonomous_after = 0
        self._attention = ListeningContext()
        self.mobile_pairing_directory = None
        self.mouth = None
        self.gaze = None
        from .servo_maintenance import ServoMaintenance
        self.servos = ServoMaintenance(self)
        from .sleep_mode import SleepMode
        self.sleep_mode = SleepMode(self)
        from .power import PowerPreparation
        self.power=PowerPreparation(self)
        from .servo_calibration import ServoCalibration
        self.calibration=ServoCalibration(self)
        self.voice_session = ExplicitVoiceSession(self.audio, self.clock,
            before_capture=self._quiet_eyes_before_listening, after_capture=self._release_listening_hold,
            attention_guard=self._continuous_attention_safe)
        self.audio.set_activity_observer(self._audio_activity)
        self.audio.configure_listening(context_provider=self.listening_context,
                                       on_text=self._audio_turn,
                                       on_utterance=self.voice_session.reserve_utterance,
                                       busy=lambda: self.state in {"thinking", "responding"})

    @classmethod
    def from_config(cls, config):
        behavior = BehaviorEngine(config.phrases_path, settings=config.behavior,
                                  initiative_phrases_path=config.behavior_phrases_path)
        memory = MemoryManager(config.memory_path, config.memory_items, config.history_turns, settings=config.memory)
        core = cls(memory, behavior,
                   provider_from_config(config),
                   AudioManager.from_config(config),
                   EyesController.from_config(config))
        core._expressions_enabled = config.openai.expressions_enabled
        core._progressive_voice = (config.ai_provider == "openai" and config.openai.progressive_voice
                                   and not config.openai.tts_enabled)
        core._eyes_start_on_boot = config.eyes_start_on_boot
        core.voice_session.attention_seconds = config.conversation.attention_seconds
        core.mobile_pairing_directory = config.mobile_pairing_directory
        cloud = core.provider.cloud
        local_transcriber = None
        if config.local_stt_model_path is not None:
            try:
                from .local_stt import VoskCommandTranscriber
                local_transcriber = VoskCommandTranscriber(config.local_stt_model_path)
            except Exception as exc:
                logging.getLogger(__name__).warning("local_stt_unavailable reason=%s", type(exc).__name__)
        core._cloud_audio = OfflineAudioAdapter(cloud, core.offline, local_transcriber)
        if local_transcriber is not None:
            core.audio.attach_transcriber(local_transcriber)
        if config.ai_provider in {"openai", "fake"}:
            if config.openai.stt_enabled:
                core.audio.attach_transcriber(core._cloud_audio)
            if config.openai.tts_enabled:
                core.audio.attach_synthesizer(core._cloud_audio)
        for text, path in config.local_recordings.items():
            try:
                core.audio.register_local_phrase(text, path)
            except Exception as exc:
                logging.getLogger(__name__).warning("local_recording_unavailable reason=%s", type(exc).__name__)
        if config.mouth.enabled:
            from .mouth_ipc import MouthClient
            core.mouth = MouthClient(config.mouth, state_provider=core._mouth_state)
            core.audio.set_level_observer(core.mouth.set_level)
            core.mouth.feedback_observer=core.performance.mouth_feedback
        core.gaze = GazeRuntime(core.eyes, config.gaze)
        from .companion import Companion
        core.companion = Companion(core)
        core.gaze.on_idle_face = core.companion.idle_face
        core.gaze.motion_reserved = lambda: (
            core.sleep_mode.active or core.servos.active or core.power.active
        )
        core.gaze.speech_active = core.audio.array_speech_active
        if core.servos.active or core.sleep_mode.active or core.power.active:core.gaze.control(enabled=False,mode='MANUAL')
        core.eyes.set_intent_observer(core._eyes_intent)
        core.eyes.set_command_guard(core._guard_eyes_command)
        return core

    def _guard_eyes_command(self,command):
        self.servos.guard_intent(command)
        self.sleep_mode.guard(command)
        self.power.guard(command)

    def _eyes_intent(self, command):
        if command=='STOP':
            self.servos.cancel();self.sleep_mode.cancel();self.power.cancel_motion()
        self._guard_eyes_command(command)
        if self.gaze is not None:self.gaze.note_command(command)

    def start_voice_session(self, *args, **kwargs):
        if not self.servos.action_lock.acquire(False):raise BusyError('maintenance busy')
        try:
            if self.power.active:raise CapturePreparationError('shutdown_in_progress')
            if self.sleep_mode.active:raise CapturePreparationError('robot_sleeping')
            if self.servos.active:raise CapturePreparationError('servo_maintenance')
            return self.voice_session.start(*args, **kwargs)
        finally:self.servos.action_lock.release()

    def observe_vision(self, frame):
        """Latest metadata only. A detected person is never implicit attention."""
        with self._sensor_lock:
            self._presence = self.gaze.observe(frame)
            self._observed_at = frame['captured_at']

    def _quiet_eyes_before_listening(self):
        if self.power.active:raise CapturePreparationError("shutdown_in_progress")
        if self.sleep_mode.active:raise CapturePreparationError('robot_sleeping')
        self.behavior.begin_interaction()
        if self.servos.active:raise CapturePreparationError('servo_maintenance')
        if self.gaze is None:
            return
        from .respeaker import present
        use_array = self.audio.settings.prefer_respeaker and not self.eyes.simulate and present()
        self.audio.select_array(self.gaze.recent_motion if use_array else None)
        self.gaze.tracker.glances.listening = True
        if self.audio.servo_motion:
            return
        self.gaze.set_interaction(True)
        if self.eyes.status == 'disabled':
            return
        if self.eyes.status not in {'connected', 'simulated'} or self.eyes.firmware_mode is None:
            # Only an explicit microphone start reconnects here. Opening USB may
            # reset an Uno: verify its STOP state, never send an implicit START.
            try:
                self.eyes.connect()
            except EyesError:
                raise CapturePreparationError('eyes_unavailable') from None
        if self.eyes.firmware_mode == 'STOP':
            return
        if not self.eyes.simulate and (self.gaze.simulation or self.eyes.firmware_version not in {'0.5', '0.6', '0.7', '0.8', '0.9', '0.10','0.11','0.12','0.13','0.14'}):
            raise CapturePreparationError('quiet_eyes_unsupported')
        try:
            self.eyes.listening()  # Existing intent; disables autonomous blink/gaze.
        except EyesError:
            raise CapturePreparationError('eyes_unavailable') from None
        self.gaze.note_listening_hold()
        if not self.eyes.simulate:
            self.gaze.start()
            time.sleep(.65)  # Existing pose lasts 500 ms; settle before opening ALSA.

    def _release_listening_hold(self):
        self.memory_dialogue.clear()
        self.behavior.end_interaction()  # Balance the session's own nested lease.
        if self.gaze is not None:
            self.gaze.tracker.glances.listening = False
            self.gaze.tracker.glances.thinking = None
            self.gaze.set_interaction(self._conversation.locked())

    def start_gaze(self):
        if self.gaze is not None and self.gaze.tracker.enabled:
            self.gaze.start()

    def _audio_activity(self, phase):
        self.behavior.set_audio_phase(phase)
        if self.mouth is not None:
            self.mouth.set_state(brain_mouth_state(self.state, phase))
            if phase=="speaking":
                self.performance.mark("mouth_requested")
                self.performance.expect_mouth(self.mouth.snapshot()["seq"])

    def _set_state(self, state):
        if state != 'thinking' and self.gaze is not None:
            self.gaze.tracker.glances.thinking = None
        self.state = state
        if self.mouth is not None:
            self.mouth.set_state(self._mouth_state())

    def _mouth_state(self):
        if self.power.active:return "tired"
        listening = self.audio.listening_status()
        attentive = (listening["microphone_enabled"] and listening["capture"] == "listening"
                     and listening.get("speech_active") is True)
        state = 'thinking' if self.state == 'idle' and listening.get('processing') and not attentive else self.state
        return brain_mouth_state(state, self.audio.activity_phase, attentive)

    def start_mouth(self):
        if self.mouth is not None:
            self.mouth.start()

    def start_eyes(self):
        """One opt-in START per process launch, never a replay on lost ACK/reconnect.

        START enters firmware IDLE. A missing Arduino must not prevent the Brain
        and display from starting; later explicit hardware intentions can reconnect.
        """
        if self.servos.active or self.sleep_mode.active or self.power.active or not self._eyes_start_on_boot:
            return False
        try:
            self.eyes.start()
            logging.getLogger(__name__).info('eyes_startup_idle')
            return True
        except Exception as exc:
            logging.getLogger(__name__).warning('eyes_startup_unavailable reason=%s', type(exc).__name__)
            return False

    def start_network_monitor(self):
        self.offline.start(self.provider.cloud)

    def _local_command(self, text):
        intent = command_intent(text)
        if intent is None:
            return None
        if intent == 'long_voice_test':
            from .local_commands import LONG_VOICE_TEST
            return LONG_VOICE_TEST
        eyes = {"eyes_stop": self.eyes.stop, "eyes_start": self.eyes.start,
                "eyes_blink": self.eyes.blink, "eyes_idle": self.eyes.idle,
                "eyes_interaction": self.eyes.interaction}
        if intent in eyes:
            try:
                self._manual_eyes_until = self.clock() + self.behavior.settings.interaction_seconds
                eyes[intent]()
                return "D'accord."
            except Exception as exc:
                logging.getLogger(__name__).warning("local_hardware_failed reason=%s", type(exc).__name__)
                return "Je n'ai pas pu transmettre la commande aux yeux."
        if intent == "silent":
            self.audio.set_silent(True)
            return "Mode silencieux activé."
        if intent in {"initiatives_off", "initiatives_on"}:
            self.set_initiatives(intent == "initiatives_on")
            return "Initiatives désactivées." if intent == "initiatives_off" else "Initiatives activées."
        if intent == "microphone_off":
            self.voice_session.stop()
            self.audio.disable_microphone()
            return "Microphone désactivé."
        state = self.offline.snapshot()["mode"]
        if state in {"online", "degraded"}:
            return "La conversation en ligne est disponible." + (" Certaines fonctions audio sont limitées." if state == "degraded" else "")
        if state == "recovering":
            return "Le service est joignable ; la conversation en ligne reste à vérifier."
        return "Je fonctionne en mode local ; l'accès à la conversation en ligne n'est pas confirmé."

    def interrupt(self):
        """Cancel this turn and pending voice, preserving completed conversation history."""
        with self._interrupt_lock:
            active = self._conversation.locked()
            self._turn_cancel.set()
            if self.gaze is not None:
                self.gaze.tracker.glances.thinking = None
            self.memory_dialogue.clear()
            self.behavior.suspend_for_user()
            self.audio.interrupt_output()
        return active

    def behavior_context(self):
        attention = self.listening_context()
        audio = self.audio.listening_status()
        at = audio.get("acoustic_observed_at")
        fresh = (audio["microphone_enabled"] and audio["capture"] == "listening"
                 and type(at) in {int, float}
                 and 0 <= self.clock() - at <= self.behavior.settings.context_ttl_seconds)
        return BehaviorContext(
            observed_at=attention.observed_at, interlocutor_id=attention.interlocutor_id,
            person_count=attention.person_count, attentive=attention.attention_to_robot,
            nearby=attention.nearby, other_conversation=attention.other_conversation,
            person_speaking=audio.get("speech_active") if fresh else None,
            quiet_since=audio.get("quiet_since") if fresh else None,
            acoustic_suppressed=bool(fresh and audio.get("acoustic_suppressed")),
            manual_busy=self.power.active or self.sleep_mode.active or self.servos.active or self._conversation.locked() or self.voice_session.snapshot()['active'], output_busy=self.audio.output_busy(),
            output_allowed=self.audio.enabled and not self.audio.silent)

    def start_behavior(self):
        self.behavior.start(self._execute_behavior, self.behavior_context)

    def set_initiatives(self, enabled):
        if enabled and self.power.active:raise PowerError("shutdown_in_progress")
        if enabled and self.sleep_mode.active:raise ServoMaintenanceError('robot_sleeping')
        self.behavior.set_enabled(enabled)
        if enabled:
            self.start_behavior()

    def _execute_behavior(self, action):
        if self.servos.active or self.sleep_mode.active or self.power.active:return False
        if action.kind == "mode":
            if self.voice_session.snapshot()['active']:
                return False  # Keep the acoustic quiet pose during capture.
            if (self.gaze is not None and not self.gaze.simulation
                    and self.gaze.snapshot()['mode'] == 'TRACKING'):
                return False  # The horizontal tracking owner controls firmware mode.
            if (self.behavior.settings.hardware_intents_enabled
                    and self.clock() >= self._manual_eyes_until
                    and self.behavior.mode_is_current(action)
                    and self.eyes.status in {"connected", "simulated"}
                    and self.eyes.firmware_mode in {"IDLE", "INTERACTION"}):
                (self.eyes.idle if action.mode == "IDLE" else self.eyes.interaction)()
            return False
        guard = lambda: self.behavior.ready_to_speak(action, self.behavior_context())
        if not guard():
            return False
        self.behavior.note_expression(action.expression)
        if self.mouth is not None and action.expression in {"HAPPY", "CURIOUS", "SURPRISED", "TIRED"}:
            self.mouth.set_state(action.expression.lower())
        if self.behavior.settings.hardware_intents_enabled:
            if (self.eyes.status in {"connected", "simulated"}
                    and self.eyes.firmware_mode in {"IDLE", "INTERACTION"}
                    and guard()):
                self.eyes.interaction()
            self.behavior.apply_expression_intent(action.expression, self.eyes, action.cancelled)
        status = self.audio.speak(action.text, cancelled=action.cancelled,
                                 local_only=True, before_play=guard)
        if status == "spoken" and not action.cancelled.is_set():
            self.memory.record_assistant(action.text)
            self.audio.prime_interaction(self.listening_context())
            return True
        return False

    async def chat_async(self, text, speak=False):
        task = asyncio.create_task(asyncio.to_thread(self.chat, text, speak))
        task.add_done_callback(lambda done: None if done.cancelled() else done.exception())
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            self.interrupt()
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=2)
            except (Exception, asyncio.CancelledError):
                pass
            raise

    def observe_attention(self, *, person_count, attention_to_robot, nearby,
                          interlocutor_id, other_conversation=None):
        """Trusted local context adapter only. Presence alone does not authorize speech."""
        if (type(person_count) is not int or person_count < 0
                or any(type(value) is not bool for value in (attention_to_robot, nearby))
                or (other_conversation is not None and type(other_conversation) is not bool)
                or not isinstance(interlocutor_id, str) or len(interlocutor_id) > 100):
            raise ValueError("invalid attention context")
        with self._sensor_lock:
            self._attention = ListeningContext(self.clock(), person_count, attention_to_robot,
                                               nearby, other_conversation, interlocutor_id)

    def listening_context(self):
        explicit = self.voice_session.context()
        if explicit is not None:
            return explicit
        if self.voice_session.snapshot()['active']:
            # An uncertain continuous session cannot fall back to old attention.
            return ListeningContext()
        with self._sensor_lock:
            return self._attention

    def _audio_turn(self, text):
        generation = self.voice_session.snapshot()['generation']
        try:
            self.chat(text, speak=True, voice_generation=generation)
            self.voice_session.accepted_turn(generation)
            return True
        except BusyError:
            return False

    def _continuous_attention_safe(self):
        with self._sensor_lock:
            a = self._attention
            # The number of visible people says nothing about who is talking.
            return not (self.clock() - a.observed_at <= 2.5 and a.other_conversation is True)

    def companion_state(self):
        health = self.health()
        session = self.voice_session.snapshot()
        audio = health['listening']
        phase = ('SPEAKING' if audio['output_busy'] or self.state == 'responding' else
                 'PROCESSING' if self.state == 'thinking' or audio['processing'] else
                 'LISTENING' if audio.get('speech_active') else 'WAITING' if session['active'] else 'IDLE')
        gaze = self.gaze.snapshot() if self.gaze is not None else {}
        return {'ok': True, 'health': health, 'session': session, 'phase': phase,
                'usage': self.ai_usage(), 'servos': self.servos.snapshot(), 'sleep':self.sleep_mode.snapshot(),'power':self.power.snapshot(),
                'eyes': {'connection': self.eyes.status, 'mode': self.eyes.firmware_mode,
                         'expression': self.behavior.snapshot()['expression']},
                'gaze': {key: gaze.get(key) for key in ('enabled', 'mode', 'phase', 'simulation',
                    'hardware_compatible', 'resource_ok', 'horizontal_range_fraction', 'last_error')},
                'initiatives_available': False, 'pairing_available': self.mobile_pairing_directory is not None}

    def mobile_pairing(self, *, recovery=False):
        if self.mobile_pairing_directory is None:
            raise ValueError('mobile access not configured')
        from .mobile_auth import MobileAuth
        auth = MobileAuth(self.mobile_pairing_directory)
        try:
            return auth.recovery_code() if recovery else auth.pairing_code()
        finally:
            auth.close()

    def control_companion_gaze(self, enabled):
        if self.power.active:raise PowerError("shutdown_in_progress")
        if self.sleep_mode.active:raise ServoMaintenanceError('robot_sleeping')
        if self.servos.active:raise BusyError('servo maintenance active')
        if type(enabled) is not bool:
            raise ValueError('enabled must be boolean')
        if (not self.gaze.simulation and (not self.gaze.settings.hardware_authorized
                                         or self.eyes.firmware_version not in {'0.5', '0.6', '0.7', '0.8', '0.9', '0.10','0.11','0.12','0.13','0.14'})):
            raise ValueError('hardware gaze not authorized')
        if enabled and self.voice_session.snapshot()['active']:
            raise BusyError('stop listening before resuming mechanical gaze')
        if enabled:
            if not self.gaze.simulation:
                # After boot the driver has no mode until the USB handshake.
                # This happens only on the user's explicit enable action.
                self.eyes.connect()
                if self.eyes.firmware_mode == 'STOP':
                    self.eyes.start()  # Never from polling/reconnection.
            return self.gaze.control(enabled=True, resume=True)
        return self.gaze.control(enabled=False)

    def observe_presence(self, detected):
        """Future local vision adapter input. Stale observations become unknown."""
        if type(detected) is not bool:
            raise ValueError("presence must be boolean")
        with self._sensor_lock:
            self._presence = detected
            self._observed_at = self.clock()

    def context(self):
        with self._sensor_lock:
            fresh = self._observed_at is not None and self.clock() - self._observed_at <= 2.5
            return {"person": {"detected": self._presence if fresh else None}}

    def chat(self, text, speak=False, *, voice_generation=None):
        if self.power.active:raise PowerError("shutdown_in_progress")
        if self.sleep_mode.active:raise ServoMaintenanceError('robot_sleeping')
        if self.servos.active:raise BusyError('servo maintenance active')
        if not isinstance(text, str) or not text.strip() or len(text) > 2000:
            raise ValueError("text must contain 1 to 2000 characters")
        with self._interrupt_lock:
            if self.power.active:raise PowerError("shutdown_in_progress")
            if not self._conversation.acquire(blocking=False):
                raise BusyError("conversation already active")
            cancelled = self._turn_cancel = threading.Event()
            self.behavior.begin_interaction()
            if self.gaze is not None:
                gestures = self.gaze.tracker.glances
                reflect = bool(voice_generation is not None and speak and gestures.level
                               and gestures.listening and self.audio.servo_motion
                               and self.gaze.tracker.mode() == 'TRACKING')
                gestures.thinking = self.clock() if reflect else None
                self.gaze.set_interaction(not reflect)
        started = self.clock()
        trace=self.performance.begin("text");outcome="failed"
        self.provider.cancel_event = cancelled
        speech = None
        remaining = None
        try:
            self._set_state("thinking")
            text = text.strip()
            scope = ("voice", voice_generation) if voice_generation is not None else ("text",)
            command = self.behavior.memory_command(text)
            memory_answer, proposal = self.memory_dialogue.handle(text, scope, command)
            answer = self.behavior.sensor_answer(text, self.context())
            local_answer = self._local_command(text) if memory_answer is None else None
            if memory_answer is not None:
                answer, source = memory_answer, "memory"
            elif answer:
                source = "sensor"
            elif local_answer is not None:
                answer, source = local_answer, "local_command"
            else:
                self.performance.mark("context_start")
                messages = [{"role": "system", "content": VOLPE_PERSONALITY + (self.companion.prompt() if hasattr(self, "companion") else "")}]
                self.performance.mark("memory_start")
                history = self.memory.messages()
                previous = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
                memories = self.memory.context(text, previous=previous)
                self.performance.mark("memory_end")
                messages.append({"role": "system", "content": "Souvenirs: " + json.dumps(memories, ensure_ascii=False)})
                messages.extend(history)
                messages.append({"role": "system", "content": "État capteur actuel (null = inconnu): " + json.dumps(self.context())})
                messages.append({"role": "user", "content": text})
                self.performance.mark("context_end")
                self.performance.mark("request_start")
                if (speak and getattr(self, "_progressive_voice", False)
                        and self.audio.enabled and not self.audio.silent
                        and self.audio.output_device != "default"
                        and callable(getattr(self.provider.cloud, "reply_progressive", None))):
                    from .voice_stream import EarlySpeech
                    speech = EarlySpeech(self, cancelled)
                    answer = self.provider.reply(messages, speech=speech)
                else:
                    answer = self.provider.reply(messages)
                self.performance.mark("response_end")
                source = self.provider.mode
                if speech is not None:
                    remaining = speech.finish(answer, source)
                if source == "cloud" and unverified_claim(answer):
                    answer = "Je ne peux pas confirmer cet enregistrement. Vérifie la mémoire dans Companion."
                    source = "memory"
                    remaining = answer
            self.performance.provider(source)
            if cancelled.is_set():
                raise TurnCancelled("turn_interrupted")
            expression = self.provider.last_expression if source in {"cloud", "fake"} else None
            if speak and hasattr(self, "companion") and not self.companion.values.get("emotion", 1):
                expression = None
            if expression:
                self.behavior.note_expression(expression)
                if self.mouth is not None and expression in {"HAPPY", "CURIOUS", "SURPRISED", "TIRED"}:
                    self.mouth.set_state(expression.lower())
            if expression and (self._expressions_enabled or (
                    speak and hasattr(self, "companion") and self.companion.response_allowed(expression))):
                try:
                    self.behavior.apply_expression_intent(expression, self.eyes, cancelled)
                    if self.gaze is not None:
                        self.gaze.note_listening_hold()
                except Exception as exc:
                    logging.getLogger(__name__).warning("expression_intent_failed reason=%s", type(exc).__name__)
            self._set_state("responding")
            audio_status = "not_requested"
            if speak and remaining == "":
                audio_status = "spoken"
            elif speak:
                try:
                    options = {"reserve_clip": speech.reserve_clip} if speech and speech.first else {}
                    audio_status = self.audio.speak(remaining if remaining is not None else answer, cancelled=cancelled,
                                                   local_only=source not in {"cloud", "fake"}, **options)
                except Exception as exc:
                    audio_status = "error"
                    logging.getLogger(__name__).warning("audio_failed reason=%s", type(exc).__name__)
            if cancelled.is_set():
                raise TurnCancelled("turn_interrupted")
            if speech is not None and speech.first and audio_status != "spoken":
                raise TurnCancelled("partial_voice_turn")
            if source == "memory" and not command:
                # A proposal and its confirmation must never enter history or checkpoints.
                if proposal and audio_status in ("spoken", "not_requested"):
                    with self._interrupt_lock:
                        if not cancelled.is_set() and (voice_generation is None or
                                self.voice_session.snapshot()["generation"] == voice_generation):
                            self.memory_dialogue.offer(proposal, scope)
            else:
                self.memory.record_turn(text, answer)
            if speak and hasattr(self, "companion"):
                self.companion.note_mood(expression if audio_status == "spoken" else None)
            logging.getLogger(__name__).info("chat_completed source=%s audio=%s elapsed_ms=%d", source, audio_status, (self.clock() - started) * 1000)
            outcome="completed"
            if voice_generation is not None and hasattr(self, "companion"):
                detail = self.memory_dialogue.diagnostic
                if proposal and audio_status != "spoken":
                    detail = "proposition non lue"
                self.companion.probe_turn(text, source, detail)
            return asdict(ChatResult(answer, source, audio_status))
        except TurnCancelled:
            outcome="cancelled";raise
        finally:
            if speech is not None:
                speech.close()
            self._autonomous_after = self.clock() + 20
            self._set_state("idle")
            self.behavior.end_interaction()
            if self.gaze is not None:
                self.gaze.set_interaction(self.voice_session.snapshot()['active'] and not self.audio.servo_motion)
            self._conversation.release()
            self.performance.finish(trace,outcome)

    def autonomous_phrase(self, category):
        """Return a candidate only outside manual conversation and cooldown.

        V0.1 has no autonomous speech scheduler and sends no hardware actions.
        """
        if not self._conversation.acquire(blocking=False):
            return ""
        try:
            return "" if self.clock() < self._autonomous_after else self.behavior.phrase(category)
        finally:
            self._conversation.release()

    def health(self):
        return {"ok": True, "version": "0.1.0", "state": self.state,
                "ai": self.provider.mode, "cloud_configured": self.provider.cloud is not None,
                "eyes": self.eyes.status, "audio_enabled": self.audio.enabled,
                "listening": self.audio.listening_status(),
                "behavior": self.behavior.snapshot(),
                "network": self.offline.snapshot(),
                "mouth": {"enabled": self.mouth is not None,
                          "connected": self.mouth.connected if self.mouth is not None else False},
                "stt": "configured" if self.audio.recognizer is not None or self.audio.segment_transcriber is not None else "not_configured"}

    def ai_usage(self):
        budget = getattr(self.provider.cloud, "budget", None)
        return budget.snapshot() if budget is not None else {"enabled": False}

    def components_state(self):
        from .component_status import components_state
        return components_state(self)

    def close(self):
        self.interrupt()
        if self.calibration.session is not None:
            self.servos.cancel()
            try:self.eyes.stop()
            except EyesError:pass  # Firmware watchdog independently releases channel 3.
            self.calibration.session=None
        self.voice_session.close()
        if self.gaze is not None:
            self.gaze.close()
            self.eyes.set_intent_observer(None)
        if self.mouth is not None:
            self.mouth.close()
            self.audio.set_level_observer(None)
        self.offline.close()
        self.behavior.close()
        self.audio.close()
        if not self.behavior.wait_stopped(timeout=self.audio.timeout + 2):
            raise RuntimeError("behavior worker is still stopping; retry close")
        if not self.audio.wait_stopped(timeout=self.audio.timeout + 5):
            # Do not close SQLite while an already delivered audio turn may
            # still be completing a Brain callback on the processing worker.
            raise RuntimeError("audio worker is still stopping; retry close after its adapter returns")
        if not self._conversation.acquire(timeout=2):
            raise RuntimeError("conversation is still stopping; retry close")
        try:
            self.eyes.close()
            self.provider.close()
            self.memory.close()
        finally:
            self._conversation.release()
