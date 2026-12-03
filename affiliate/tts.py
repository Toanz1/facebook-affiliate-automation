"""Giọng đọc nữ tiếng Việt miễn phí.

- EdgeTTS: dùng gói `edge-tts` (giọng vi-VN-HoaiMyNeural), không cần khóa API, chạy tốt trên
  GitHub Actions. Chỉ cần mạng; nếu dịch vụ từ chối thì thử lại rồi báo lỗi rõ ràng.
- SilentTTS: giọng GIẢ im lặng, chỉ để chạy thử/test dựng video khi không có mạng.
  Video tạo bằng SilentTTS không được đăng (pipeline chặn).
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path
from typing import Protocol

from .content import estimate_seconds

DEFAULT_VOICE = "vi-VN-HoaiMyNeural"  # giọng nữ


class TTSError(RuntimeError):
    pass


class TTS(Protocol):
    name: str
    is_real_voice: bool

    def synth(self, text: str, out_path: Path) -> Path: ...


def probe_duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    try:
        return float(result.stdout.strip())
    except ValueError as exc:
        raise TTSError(f"Không đọc được độ dài audio {path}: {result.stderr.strip()}") from exc


class EdgeTTS:
    name = "edge-tts"
    is_real_voice = True

    def __init__(self, voice: str = DEFAULT_VOICE, rate: str = "-5%", retries: int = 3):
        self.voice = voice
        self.rate = rate
        self.retries = retries

    def synth(self, text: str, out_path: Path) -> Path:
        out_path = Path(out_path)
        last_error = ""
        for attempt in range(1, self.retries + 1):
            try:
                result = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "edge_tts",
                        "--voice",
                        self.voice,
                        f"--rate={self.rate}",
                        "--text",
                        text,
                        "--write-media",
                        str(out_path),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=90,
                )
                if result.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0:
                    return out_path
                last_error = (result.stderr or result.stdout).strip()[-300:]
            except subprocess.TimeoutExpired:
                last_error = "hết thời gian chờ"
            time.sleep(2 * attempt)
        raise TTSError(f"edge-tts thất bại sau {self.retries} lần: {last_error}")


class SilentTTS:
    name = "silent"
    is_real_voice = False

    def synth(self, text: str, out_path: Path) -> Path:
        seconds = estimate_seconds(text)
        out_path = Path(out_path)
        result = subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                "-t", str(seconds), "-q:a", "9", str(out_path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode != 0:
            raise TTSError(result.stderr.strip())
        return out_path


def get_provider(name: str) -> TTS:
    if name == "edge":
        return EdgeTTS()
    if name == "silent":
        return SilentTTS()
    raise ValueError(f"TTS không hỗ trợ: {name} (dùng 'edge' hoặc 'silent')")
