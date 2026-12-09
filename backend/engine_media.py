import json
import re
import shutil
from functools import lru_cache

from .engine_common import Tool, choice, number, run_binary


AUDIO_CODECS = {
    "mp3": ("mp3", "libmp3lame"), "wav": ("wav", "pcm_s16le"), "aac": ("adts", "aac"),
    "flac": ("flac", "flac"), "ogg": ("ogg", "libvorbis"), "m4a": ("ipod", "aac"),
    "wma": ("asf", "wmav2"), "opus": ("opus", "libopus"), "aiff": ("aiff", "pcm_s16be"),
}
VIDEO_CODECS = {
    "mp4": ("mp4", "libx264", "aac"), "mov": ("mov", "libx264", "aac"),
    "avi": ("avi", "mpeg4", "libmp3lame"), "mkv": ("matroska", "libx264", "aac"),
    "webm": ("webm", "libvpx-vp9", "libopus"), "flv": ("flv", "flv", "aac"),
    "wmv": ("asf", "wmv2", "wmav2"), "mpeg": ("mpeg", "mpeg2video", "mp2"),
    "m4v": ("mp4", "libx264", "aac"), "3gp": ("3gp", "libx264", "aac"),
}
DEMUXERS = {
    "m4a": "mov", "mp4": "mov", "mov": "mov", "m4v": "mov", "3gp": "mov", "avi": "avi",
    "mkv": "matroska", "webm": "matroska", "flv": "flv", "wmv": "asf", "wma": "asf",
    "mpeg": "mpeg", "mp3": "mp3", "wav": "wav", "aac": "aac", "flac": "flac", "ogg": "ogg",
    "opus": "ogg", "aiff": "aiff",
}
AUDIO_INPUTS = tuple(AUDIO_CODECS)
VIDEO_INPUTS = tuple(VIDEO_CODECS)
SAFE_INPUT = ("-protocol_whitelist", "file", "-max_alloc", "134217728", "-threads", "2")
QUALITY = number("quality", "Quality", 85, 1, 100)
VIDEO_OPTIONS = (QUALITY, number("width", "Width in pixels (0 keeps original)", 0, 0, 3840),
                 number("height", "Height in pixels (0 keeps original)", 0, 0, 2160),
                 number("fps", "Frame rate (0 keeps original)", 0, 0, 120),
                 number("video_bitrate", "Video bitrate in kb/s (0 automatic)", 0, 0, 30000))
AUDIO_OPTIONS = (
    number("audio_bitrate", "Audio bitrate in kb/s (0 automatic)", 0, 0, 320),
    choice("sample_rate", "Sample rate", ("original", "22050", "32000", "44100", "48000"), "original"),
    choice("channels", "Channels", ("original", "mono", "stereo"), "original"),
)
TIMING = (number("start", "Start in seconds", 0, 0, 7200, step=.01),
          number("duration", "Duration in seconds", 10, .01, 7200, step=.01))


def identify(head, suffix):
    if head.startswith((b"RIFF", b"RF64")) and head[8:12] == b"WAVE":
        return "wav"
    if head.startswith(b"RIFF") and head[8:12] == b"AVI ":
        return "avi"
    if head.startswith(b"FORM") and head[8:12] in (b"AIFF", b"AIFC"):
        return "aiff"
    if head.startswith(b"fLaC"):
        return "flac"
    if head.startswith(b"OggS"):
        return "opus" if b"OpusHead" in head[:64] else "ogg"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm" if b"webm" in head[:64] else "mkv"
    if head.startswith(b"\x30\x26\xb2\x75\x8e\x66\xcf\x11\xa6\xd9\x00\xaa\x00\x62\xce\x6c"):
        return "wmv"
    if head.startswith(b"FLV"):
        return "flv"
    if head.startswith((b"\x00\x00\x01\xba", b"\x00\x00\x01\xb3")):
        return "mpeg"
    if head[4:8] in (b"ftyp", b"moov", b"wide", b"mdat"):
        brand = head[8:12]
        if brand.startswith((b"3gp", b"3g2")):
            return "3gp"
        if brand == b"qt  " or head[4:8] != b"ftyp":
            return "mov"
        return "m4v" if brand.startswith(b"M4V") or suffix == "m4v" else "mp4"
    if len(head) > 2 and head[0] == 255 and head[1] & 246 == 240:
        return "aac"
    if head.startswith(b"ID3") or len(head) > 2 and head[0] == 255 and head[1] & 224 == 224:
        return "mp3"
    return None


def available():
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


@lru_cache(maxsize=1)
def encoders():
    if not available():
        return frozenset()
    output = run_binary("ffmpeg", ("-hide_banner", "-encoders"), "FFmpeg could not list its encoders.")
    return frozenset(re.findall(r"^\s*[VAS][A-Z.]{5}\s+(\S+)", output.decode(), re.MULTILINE))


def outputs(audio):
    mapping = AUDIO_CODECS if audio else VIDEO_CODECS
    return tuple(fmt for fmt, (_, *needed) in mapping.items() if all(codec in encoders() for codec in needed))


def probe(path, format):
    data = run_binary("ffprobe", (
        "-v", "error", "-protocol_whitelist", "file", "-max_alloc", "134217728",
        "-f", DEMUXERS[format], "-probesize", "8000000", "-analyzeduration", "4000000",
        "-show_entries", "stream=codec_type,codec_name,width,height:format=duration",
        "-output_format", "json", "-i", path,
    ), "The media file is unreadable or uses an unsupported codec.", timeout=15)
    result = json.loads(data)
    streams = result.get("streams", [])
    duration = float(result.get("format", {}).get("duration", 0))
    if len(streams) > 32 or duration > 7200 or (
        not any(stream.get("codec_type") in ("video", "audio") for stream in streams)
    ):
        raise ValueError("This media file contains no supported streams or exceeds the duration or stream limit.")
    if any(stream.get("width", 0) * stream.get("height", 0) > 16_777_216 for stream in streams):
        raise ValueError("The source video exceeds the frame size limit.")
    return streams


def detect(path, provisional):
    streams = probe(path, provisional)
    kinds = {stream.get("codec_type") for stream in streams}
    if provisional == "wmv" and "video" not in kinds:
        return "wma"
    if provisional in ("mp4", "mov", "m4v") and "video" not in kinds:
        return "m4a"
    if provisional in VIDEO_INPUTS and "video" not in kinds:
        raise ValueError("The source container does not contain a video stream.")
    if provisional in AUDIO_INPUTS and "audio" not in kinds:
        raise ValueError("The source container does not contain an audio stream.")
    return provisional


def audio_flags(output, settings):
    muxer, codec = AUDIO_CODECS[output]
    args = ["-vn", "-c:a", codec, "-f", muxer]
    if bitrate := settings.get("audio_bitrate"):
        if codec not in ("pcm_s16le", "pcm_s16be", "flac"):
            args += ["-b:a", f"{bitrate}k"]
    if settings.get("sample_rate", "original") != "original":
        args += ["-ar", settings["sample_rate"]]
    if codec == "libopus":
        args += ["-ar", "48000"]
    if settings.get("channels", "original") != "original":
        args += ["-ac", "1" if settings["channels"] == "mono" else "2"]
    return args


def video_flags(output, settings, mute=False):
    muxer, codec, audio_codec = VIDEO_CODECS[output]
    args = ["-c:v", codec, "-pix_fmt", "yuv420p", "-f", muxer]
    if mute:
        args += ["-an"]
    else:
        args += ["-c:a", audio_codec, "-ac", "2"]
    if bitrate := settings.get("video_bitrate"):
        args += ["-b:v", f"{bitrate}k"]
    else:
        quality = settings.get("quality", 85)
        if codec == "libx264":
            args += ["-crf", str(round(42 - quality * .32)), "-preset", "veryfast"]
        elif codec == "libvpx-vp9":
            args += ["-b:v", "0", "-crf", str(round(60 - quality * .5)), "-cpu-used", "4"]
        else:
            args += ["-q:v", str(max(2, round(30 - quality * .28)))]
    if muxer in ("mp4", "mov"):
        args += ["-movflags", "+faststart"]
    if output == "mpeg":
        args += ["-ar", "44100"]
    return args


def video_filter(options, rotate=False):
    width = options.get("width", 0)
    height = options.get("height", 0)
    parts = []
    if rotate:
        transform = {"90": ["transpose=1"], "180": ["hflip", "vflip"], "270": ["transpose=2"]}
        parts.extend(transform[options["degrees"]])
    if width and height:
        parts.append(f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2")
    elif width or height:
        parts.append(f"scale={width or -2}:{height or -2}")
    if fps := options.get("fps"):
        parts.append(f"fps={fps}")
    parts.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
    return ",".join(parts)


def transform(action):
    def execute(sources, formats, output, settings, target):
        args = ["-hide_banner", "-v", "error", "-nostdin", "-y", "-filter_threads", "2",
                *SAFE_INPUT, "-f", DEMUXERS[formats[0]], "-i", sources[0],
                "-map_metadata", "-1", "-map_chapters", "-1", "-threads", "2"]
        if action == "trim":
            args += ["-ss", settings["start"], "-t", settings["duration"]]
        if action == "thumbnail":
            args += ["-ss", settings["start"], "-map", "0:v:0", "-frames:v", "1", "-an",
                     "-vf", "scale=1280:-2:force_original_aspect_ratio=decrease", "-c:v",
                     "mjpeg" if output == "jpg" else "png", "-f", "image2", "-update", "1"]
        elif output == "gif":
            args += ["-ss", settings.get("start", 0), "-t", settings.get("duration", 10), "-map", "0:v:0",
                     "-vf", "fps=12,scale=640:-2:flags=lanczos", "-an", "-c:v", "gif", "-f", "gif"]
        elif output in AUDIO_CODECS:
            args += ["-map", "0:a:0", *audio_flags(output, settings)]
            if action == "volume":
                args += ["-af", f"volume={settings['gain']}dB"]
        else:
            args += ["-map", "0:v:0", "-map", "0:a:0?", "-vf", video_filter(settings, action == "rotate"),
                     *video_flags(output, settings, mute=action == "mute")]
        run_binary("ffmpeg", (*args, target), "FFmpeg could not convert this file with the selected settings.")
    return execute


def merge(sources, formats, output, settings, target):
    args = ["-hide_banner", "-v", "error", "-nostdin", "-y", "-filter_complex_threads", "2"]
    for source, fmt in zip(sources, formats):
        args.extend((*SAFE_INPUT, "-f", DEMUXERS[fmt], "-i", source))
    use_video = output in VIDEO_CODECS
    use_audio = not use_video or all(any(stream["codec_type"] == "audio" for stream in probe(source, fmt))
                                    for source, fmt in zip(sources, formats))
    stages = []
    labels = []
    for index in range(len(sources)):
        if use_video:
            stages.append(f"[{index}:v:0]fps=30,scale=1280:720:force_original_aspect_ratio=decrease,"
                          f"pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,setpts=PTS-STARTPTS[v{index}]")
            labels.append(f"[v{index}]")
        if use_audio:
            stages.append(f"[{index}:a:0]aformat=sample_rates=48000:channel_layouts=stereo,asetpts=PTS-STARTPTS[a{index}]")
            labels.append(f"[a{index}]")
    out_labels = ("[video]" if use_video else "") + ("[audio]" if use_audio else "")
    stages.append(f"{''.join(labels)}concat=n={len(sources)}:v={int(use_video)}:a={int(use_audio)}{out_labels}")
    args += ["-filter_complex", ";".join(stages), "-map_metadata", "-1", "-map_chapters", "-1", "-threads", "2"]
    if use_video:
        args += ["-map", "[video]"]
    if use_audio:
        args += ["-map", "[audio]"]
    args.extend(video_flags(output, settings, not use_audio) if use_video else audio_flags(output, settings))
    run_binary("ffmpeg", (*args, target), "FFmpeg could not join the selected media files.")


def tools():
    if not available():
        return ()
    audio, video = outputs(True), outputs(False)
    result = []
    if audio:
        result += [
            Tool("convert-audio", "Convert audio", "Change audio format, bitrate, sampling rate or channels.", "Audio",
                 AUDIO_INPUTS, audio, transform("convert"), AUDIO_OPTIONS),
            Tool("compress-audio", "Compress audio", "Re-encode audio at a lower bitrate.", "Audio",
                 AUDIO_INPUTS, tuple(x for x in ("mp3", "aac", "ogg", "m4a", "wma", "opus") if x in audio),
                 transform("convert"), (number("audio_bitrate", "Bitrate in kb/s", 96, 24, 320),)),
            Tool("trim-audio", "Trim audio", "Extract a time range from an audio file.", "Audio",
                 AUDIO_INPUTS, audio, transform("trim"), TIMING),
            Tool("merge-audio", "Merge audio", "Join audio clips in the selected order.", "Audio",
                 AUDIO_INPUTS, audio, merge, multiple=True),
            Tool("adjust-volume", "Adjust audio volume", "Raise or lower audio volume in decibels.", "Audio",
                 AUDIO_INPUTS, audio, transform("volume"), (number("gain", "Gain in dB", 0, -30, 20, step=.1),)),
            Tool("video-to-audio", "Video to audio", "Extract the first audio stream from a video.", "Video",
                 VIDEO_INPUTS, audio, transform("convert"), AUDIO_OPTIONS),
        ]
    if video:
        result += [
            Tool("convert-video", "Convert video", "Change container, output dimensions, frame rate or bitrate.", "Video",
                 VIDEO_INPUTS, video, transform("convert"), VIDEO_OPTIONS),
            Tool("compress-video", "Compress video", "Use adjustable re-encoding to reduce video size.", "Video",
                 VIDEO_INPUTS, video, transform("convert"), VIDEO_OPTIONS,
                 limitations="Output size varies with source and encoding settings."),
            Tool("resize-video", "Resize video", "Set video dimensions or frame rate while preserving proportions.", "Video",
                 VIDEO_INPUTS, video, transform("convert"), VIDEO_OPTIONS),
            Tool("trim-video", "Trim video", "Extract a time range from a video.", "Video",
                 VIDEO_INPUTS, video, transform("trim"), TIMING),
            Tool("merge-video", "Merge video", "Join video clips in the selected order.", "Video",
                 VIDEO_INPUTS, video, merge, multiple=True,
                 limitations="Clips are fitted to 1280×720 at 30 fps. Every clip needs audio for the merged result to contain sound."),
            Tool("rotate-video", "Rotate video", "Turn a video clockwise by a fixed angle.", "Video",
                 VIDEO_INPUTS, video, transform("rotate"), (choice("degrees", "Clockwise rotation", ("90", "180", "270"), "90"),)),
            Tool("remove-video-audio", "Remove video audio", "Create a video with the audio stream removed.", "Video",
                 VIDEO_INPUTS, video, transform("mute")),
        ]
    if "gif" in encoders():
        result.append(Tool("video-to-gif", "Video to GIF", "Create a short animated GIF from a video clip.", "Video",
                           VIDEO_INPUTS, ("gif",), transform("gif"),
                           (TIMING[0], number("duration", "Duration in seconds", 5, .1, 20, step=.1))))
    image_outputs = tuple(fmt for fmt, codec in (("jpg", "mjpeg"), ("png", "png")) if codec in encoders())
    if image_outputs:
        result.append(Tool("video-thumbnail", "Extract video thumbnail", "Save a frame from a selected time in the video.", "Video",
                           VIDEO_INPUTS, image_outputs, transform("thumbnail"), (TIMING[0],)))
    return tuple(t for t in result if t.outputs)
