import os
from ipaddress import ip_address
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LocalSettings(BaseModel):
    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    stt_backend: Literal["mock", "whisper"] = "mock"
    tts_backend: Literal["mock", "espeak"] = "mock"
    intent_backend: Literal["rules", "ollama"] = "rules"
    whisper_model_dir: Path = Path(".local/models/faster-whisper-small")
    whisper_device: Literal["cpu", "cuda"] = "cpu"
    whisper_compute_type: Literal["int8", "float32", "float16", "int8_float16"] = "int8"
    whisper_without_timestamps: bool = False
    whisper_timeout_s: float = Field(default=45, gt=0, le=300)
    espeak_timeout_s: float = Field(default=15, gt=0, le=120)
    ollama_timeout_s: float = Field(default=10, gt=0, le=120)
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: Literal["qwen3:4b", "qwen3:8b"] = "qwen3:4b"

    @field_validator("ollama_url")
    @classmethod
    def require_loopback(cls, value: str) -> str:
        url = urlsplit(value)
        if (
            url.scheme != "http"
            or not url.hostname
            or not ip_address(url.hostname).is_loopback
            or url.username is not None
            or url.password is not None
            or url.path not in ("", "/")
            or url.query
            or url.fragment
            or url.port == 0
        ):
            raise ValueError("Ollama requires a literal loopback HTTP origin")
        return f"http://{url.netloc}"

    @classmethod
    def from_env(cls) -> "LocalSettings":
        return cls.model_validate({
            name: os.environ[name.upper()]
            for name in cls.model_fields
            if name.upper() in os.environ
        })
