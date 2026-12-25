"""Central configuration, validated before opening hardware or network sockets."""

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .audio_segments import ListeningSettings
from .ai_settings import OpenAISettings
from .behavior_settings import BehaviorSettings
from .memory_settings import MemorySettings
from .offline import OfflineSettings
from .mouth_settings import MouthSettings
from .gaze_settings import GazeSettings
from .conversation_settings import ConversationSettings
from .voice_profile import validate_profile


@dataclass(frozen=True)
class Config:
    memory_path: Path
    phrases_path: Path
    host: str = "127.0.0.1"
    port: int = 8766
    history_turns: int = 6
    memory_items: int = 50
    cloud_url: str = ""
    cloud_key_env: str = "VOLPE_CLOUD_API_KEY"
    cloud_timeout: float = 5.0
    cloud_retry_seconds: float = 30.0
    audio_enabled: bool = False
    audio_timeout: float = 12.0
    audio_output_device: str = "default"
    local_tts_amplitude: int = 70  # espeak 0..100, never its 200% boost range
    local_voice_profile: str = "obsidienne_v4"
    local_tts_rate: int = 175  # Words/minute; espeak's previous implicit default.
    local_tts_max_seconds: float = 60  # Playback bound, separate from synthesis/API timeouts.
    serial_port: str = ""
    serial_baudrate: int = 9600
    serial_timeout: float = 0.5
    eyes_firmware: str = "0.4"
    eyes_simulation: bool = False
    eyes_start_on_boot: bool = False
    serial_usb_vid: int = None
    serial_usb_pid: int = None
    serial_usb_number: str = ""
    serial_connect_attempts: int = 3
    serial_reconnect_delay: float = 1.0
    serial_boot_delay: float = 2.0
    microphone_enabled: bool = False
    microphone_device: str = "default"
    audio_silent: bool = False
    listening: ListeningSettings = field(default_factory=ListeningSettings)
    ai_provider: str = "auto"
    ai_budget_path: Path = None
    openai: OpenAISettings = field(default_factory=OpenAISettings)
    behavior: BehaviorSettings = field(default_factory=BehaviorSettings)
    behavior_phrases_path: Path = None
    memory: MemorySettings = field(default_factory=MemorySettings)
    offline: OfflineSettings = field(default_factory=OfflineSettings)
    local_stt_model_path: Path = None
    local_recordings: dict = field(default_factory=dict)
    mouth: MouthSettings = field(default_factory=MouthSettings)
    gaze: GazeSettings = field(default_factory=GazeSettings)
    conversation: ConversationSettings = field(default_factory=ConversationSettings)
    mobile_pairing_directory: Path = None

    def __post_init__(self):
        if self.mobile_pairing_directory is not None and not isinstance(self.mobile_pairing_directory, Path):
            raise ValueError('mobile pairing directory must be a Path')
        if not isinstance(self.conversation, ConversationSettings):
            raise ValueError('invalid conversation settings')
        if not isinstance(self.gaze, GazeSettings):
            raise ValueError('invalid gaze settings')
        if not isinstance(self.mouth, MouthSettings):
            raise ValueError("invalid mouth settings")
        if not isinstance(self.memory, MemorySettings) or not isinstance(self.offline, OfflineSettings):
            raise ValueError("invalid memory/offline settings")
        if self.local_stt_model_path is not None and not isinstance(self.local_stt_model_path, Path):
            raise ValueError("local_stt_model_path must be a Path")
        if (not isinstance(self.local_recordings, dict) or len(self.local_recordings) > 20
                or any(not isinstance(text, str) or not text.strip() or len(text) > 2000
                       or not isinstance(path, Path) for text, path in self.local_recordings.items())):
            raise ValueError("invalid local recordings")
        if self.host != "127.0.0.1":
            raise ValueError("V0.1 API is restricted to 127.0.0.1")
        if self.ai_provider not in {"auto", "offline", "gateway", "openai", "fake"}:
            raise ValueError("invalid ai_provider")
        if self.ai_provider == "gateway" and not self.cloud_url:
            raise ValueError("gateway requires cloud_url")
        if not isinstance(self.openai, OpenAISettings):
            raise ValueError("invalid OpenAI settings")
        if not isinstance(self.behavior, BehaviorSettings):
            raise ValueError("invalid behavior settings")
        if self.behavior_phrases_path is not None and not isinstance(self.behavior_phrases_path, Path):
            raise ValueError("behavior_phrases_path must be a Path")
        if self.ai_budget_path is not None and not isinstance(self.ai_budget_path, Path):
            raise ValueError("ai_budget_path must be a Path")
        if type(self.microphone_enabled) is not bool or type(self.audio_silent) is not bool:
            raise ValueError("microphone_enabled and audio_silent must be booleans")
        if not isinstance(self.microphone_device, str) or not self.microphone_device:
            raise ValueError("microphone_device must be an ALSA device name")
        if (not isinstance(self.audio_output_device, str) or not self.audio_output_device
                or len(self.audio_output_device) > 200 or any(c in self.audio_output_device for c in '\0\r\n')):
            raise ValueError("audio_output_device must be an ALSA device name")
        if not isinstance(self.listening, ListeningSettings):
            raise ValueError("invalid listening settings")
        for name, low, high in (("port", 0, 65535), ("history_turns", 1, 20),
                                ("memory_items", 1, 5000)):
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise ValueError("invalid " + name)
        for name in ("cloud_timeout", "cloud_retry_seconds", "audio_timeout", "serial_timeout"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 < value <= 120:
                raise ValueError("invalid " + name)
        if type(self.audio_enabled) is not bool:
            raise ValueError("audio_enabled must be boolean")
        if type(self.local_tts_amplitude) is not int or not 1 <= self.local_tts_amplitude <= 100:
            raise ValueError('local_tts_amplitude must be in 1..100')
        validate_profile(self.local_voice_profile)
        if type(self.local_tts_rate) is not int or not 100 <= self.local_tts_rate <= 250:
            raise ValueError('local_tts_rate must be in 100..250')
        if (type(self.local_tts_max_seconds) not in (int,float)
                or not math.isfinite(self.local_tts_max_seconds) or not 20 <= self.local_tts_max_seconds <= 120):
            raise ValueError('local_tts_max_seconds must be in 20..120')
        if self.serial_baudrate != 9600:
            raise ValueError("eyes firmware requires 9600 baud")
        if self.eyes_firmware not in {"0.3", "0.4", '0.5', '0.6', '0.7', '0.8', '0.9', '0.10','0.11','0.12','0.13','0.14'}:
            raise ValueError("eyes_firmware must be a supported profile from 0.3 to 0.14")
        if (self.gaze.travel_profile=='v06-expanded') != (self.eyes_firmware in {'0.6','0.7','0.8','0.9','0.10','0.11','0.12','0.13','0.14'}):
            raise ValueError('Eyes V0.6 or later and expanded travel profile must be selected together')
        if self.gaze.vertical_enabled and self.eyes_firmware not in {'0.9','0.10','0.11','0.12','0.13','0.14'}:
            raise ValueError('vertical gaze requires the approved Eyes V0.9 profile')
        if type(self.eyes_simulation) is not bool:
            raise ValueError("eyes_simulation must be boolean")
        if type(self.eyes_start_on_boot) is not bool:
            raise ValueError("eyes_start_on_boot must be boolean")
        if self.eyes_start_on_boot and not (self.serial_port or self.eyes_simulation):
            raise ValueError("eyes startup requires a configured serial port")
        if type(self.serial_connect_attempts) is not int or not 1 <= self.serial_connect_attempts <= 10:
            raise ValueError("serial_connect_attempts must be in 1..10")
        for name in ("serial_reconnect_delay", "serial_boot_delay"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 120:
                raise ValueError("invalid " + name)
        for value in (self.serial_usb_vid, self.serial_usb_pid):
            if value is not None and (type(value) is not int or not 0 <= value <= 65535):
                raise ValueError("serial USB VID/PID must be integers in 0..65535")
        if not isinstance(self.serial_usb_number, str):
            raise ValueError("serial_usb_number must be a string")
        for name in ("cloud_url", "cloud_key_env", "serial_port"):
            if not isinstance(getattr(self, name), str):
                raise ValueError("invalid " + name)
        if self.cloud_url:
            url = urlsplit(self.cloud_url)
            if url.scheme != "https" or not url.hostname or url.username or url.password or url.fragment or url.query:
                raise ValueError("cloud_url must be HTTPS without credentials/query/fragment")


def load_config(path):
    """Resolve data paths relative to the config file, independent of cwd."""
    path = Path(path).resolve()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("configuration must be an object")
    for key, cls in (("memory", MemorySettings), ("offline", OfflineSettings), ("mouth", MouthSettings), ('gaze', GazeSettings), ('conversation', ConversationSettings)):
        if key in data:
            if not isinstance(data[key], dict):
                raise ValueError("invalid " + key + " settings")
            data[key] = cls(**data[key])
    if data.get("local_stt_model_path") is not None:
        if not isinstance(data["local_stt_model_path"], str) or not data["local_stt_model_path"].strip():
            raise ValueError("invalid local STT path")
        data["local_stt_model_path"] = (path.parent / data["local_stt_model_path"]).resolve()
    if data.get('mobile_pairing_directory') is not None:
        if not isinstance(data['mobile_pairing_directory'], str) or not data['mobile_pairing_directory'].strip():
            raise ValueError('invalid mobile pairing directory')
        data['mobile_pairing_directory'] = (path.parent / data['mobile_pairing_directory']).resolve()
    if "local_recordings" in data:
        if not isinstance(data["local_recordings"], dict):
            raise ValueError("invalid local recordings")
        if any(not isinstance(v, str) or not v.strip() for v in data["local_recordings"].values()):
            raise ValueError("invalid recording path")
        data["local_recordings"] = {text: (path.parent / value).resolve() for text, value in data["local_recordings"].items()}
    if "listening" in data:
        if not isinstance(data["listening"], dict):
            raise ValueError("listening must be an object")
        data["listening"] = ListeningSettings(**data["listening"])
    if "openai" in data:
        if not isinstance(data["openai"], dict):
            raise ValueError("openai must be an object")
        data["openai"] = OpenAISettings(**data["openai"])
    if "behavior" in data:
        if not isinstance(data["behavior"], dict):
            raise ValueError("behavior must be an object")
        data["behavior"] = BehaviorSettings(**data["behavior"])
    if data.get("behavior_phrases_path") is not None:
        if not isinstance(data["behavior_phrases_path"], str) or not data["behavior_phrases_path"].strip():
            raise ValueError("invalid behavior_phrases_path")
        data["behavior_phrases_path"] = (path.parent / data["behavior_phrases_path"]).resolve()
    if data.get("ai_budget_path") is not None:
        if not isinstance(data["ai_budget_path"], str) or not data["ai_budget_path"].strip():
            raise ValueError("invalid ai_budget_path")
        data["ai_budget_path"] = (path.parent / data["ai_budget_path"]).resolve()
    for key in ("memory_path", "phrases_path"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError("missing or invalid " + key)
        data[key] = (path.parent / value).resolve()
    return Config(**data)
