"""Dựng video 9:16 (1080x1920) bằng FFmpeg trên CPU, nhẹ RAM, không cần GPU.

Mỗi cảnh: nền (ảnh có quyền hoặc nền trơn) + phụ đề + giọng đọc, độ dài theo audio thật.
Có dòng chữ cố định "liên kết tiếp thị liên kết" ở chân video.
"""

from __future__ import annotations

import shutil
import subprocess
import textwrap
from dataclasses import dataclass
from pathlib import Path

from .tts import TTS, probe_duration

WIDTH, HEIGHT, FPS = 1080, 1920, 30
SCENE_PAD_SECONDS = 0.35
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]
BACKGROUND_COLORS = ["0x0f172a", "0x1e1b4b", "0x064e3b", "0x4c1d95", "0x7c2d12", "0x134e4a"]
FOOTER_TEXT = "Liên kết tiếp thị liên kết"


class VideoError(RuntimeError):
    pass


@dataclass
class RenderedVideo:
    path: Path
    duration: float
    voice: str
    real_voice: bool
    background: str


def find_font() -> str:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    raise VideoError(
        "Không tìm thấy font hỗ trợ tiếng Việt (cần DejaVu Sans). "
        "Trên Ubuntu: sudo apt-get install fonts-dejavu-core"
    )


def wrap_subtitle(text: str, width: int = 24) -> str:
    return "\n".join(textwrap.wrap(text, width=width, break_long_words=False)) or text


def _run(cmd: list[str], cwd: Path) -> None:
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        raise VideoError(f"FFmpeg lỗi: {result.stderr.strip()[-600:]}")


def _background_color(product_id: str) -> str:
    return BACKGROUND_COLORS[sum(map(ord, product_id)) % len(BACKGROUND_COLORS)]


def _render_segment(
    work: Path,
    index: int,
    audio: Path,
    duration: float,
    subtitle: str,
    title: str,
    color: str,
    media: Path | None,
    font: str,
) -> Path:
    sub_file, title_file, footer_file = f"sub{index}.txt", f"title{index}.txt", "footer.txt"
    (work / sub_file).write_text(wrap_subtitle(subtitle), encoding="utf-8")
    (work / title_file).write_text(wrap_subtitle(title, 22), encoding="utf-8")
    (work / footer_file).write_text(FOOTER_TEXT, encoding="utf-8")

    seconds = f"{duration + SCENE_PAD_SECONDS:.2f}"
    if media:
        video_input = ["-loop", "1", "-framerate", str(FPS), "-i", str(media.resolve())]
        base = (
            f"[0:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
            f"crop={WIDTH}:{HEIGHT},setsar=1,format=yuv420p"
        )
    else:
        video_input = ["-f", "lavfi", "-i", f"color=c={color}:s={WIDTH}x{HEIGHT}:r={FPS}"]
        base = "[0:v]format=yuv420p"

    drawtext = (
        f"drawtext=fontfile={font}:textfile={sub_file}:fontsize=58:fontcolor=white:"
        f"x=(w-text_w)/2:y=(h*0.60):line_spacing=16:box=1:boxcolor=black@0.55:boxborderw=28,"
        f"drawtext=fontfile={font}:textfile={title_file}:fontsize=64:fontcolor=white:"
        f"x=(w-text_w)/2:y=170:line_spacing=14:box=1:boxcolor=black@0.45:boxborderw=24,"
        f"drawtext=fontfile={font}:textfile={footer_file}:fontsize=36:fontcolor=white@0.9:"
        f"x=(w-text_w)/2:y=h-130"
    )

    out = work / f"seg{index}.mp4"
    _run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            *video_input,
            "-i", str(audio.resolve()),
            "-filter_complex", f"{base},{drawtext}[v];[1:a]aresample=44100,apad[a]",
            "-map", "[v]", "-map", "[a]",
            "-t", seconds,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
            "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "1",
            "-movflags", "+faststart",
            out.name,
        ],
        cwd=work,
    )
    return out


def build_video(
    product_id: str,
    title: str,
    scenes: list[dict],
    tts: TTS,
    out_path: Path,
    media: Path | None = None,
    workdir: Path | None = None,
) -> RenderedVideo:
    """scenes: [{'kind':..., 'text':...}, ...]. Trả về thông tin video đã dựng."""
    if not scenes:
        raise VideoError("Kịch bản không có cảnh nào")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise VideoError("Chưa cài ffmpeg/ffprobe")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    work = Path(workdir) if workdir else out_path.parent / f".work_{product_id}"
    work.mkdir(parents=True, exist_ok=True)

    font = find_font()
    color = _background_color(product_id)
    segments: list[Path] = []

    try:
        for index, scene in enumerate(scenes):
            text = str(scene["text"]).strip()
            audio = tts.synth(text, work / f"voice{index}.mp3")
            duration = probe_duration(audio)
            segments.append(
                _render_segment(work, index, audio, duration, text, title, color, media, font)
            )

        concat_list = work / "concat.txt"
        concat_list.write_text(
            "".join(f"file '{segment.name}'\n" for segment in segments), encoding="utf-8"
        )
        _run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "concat", "-safe", "0", "-i", concat_list.name,
                "-c", "copy", "-movflags", "+faststart",
                str(out_path.resolve()),
            ],
            cwd=work,
        )
    finally:
        shutil.rmtree(work, ignore_errors=True)

    return RenderedVideo(
        path=out_path,
        duration=round(probe_duration(out_path), 1),
        voice=tts.name,
        real_voice=tts.is_real_voice,
        background="image" if media else "solid",
    )
