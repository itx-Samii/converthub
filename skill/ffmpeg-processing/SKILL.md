---
name: ffmpeg-processing
description: Use when changing ConvertHub media probing, FFmpeg transcoding, trimming, concatenation, thumbnails, stream selection, codecs, frame rates, or audio settings.
---

# FFmpeg Processing

## Implementation

Probe streams with FFprobe JSON and derive advertised outputs from the installed muxers and encoders. Map the requested audio and video streams explicitly. For concatenation, normalize stream layouts and time bases when containers or encoded streams differ. Report measured progress only when duration is meaningful and FFmpeg reports actual output timestamps.

## Security

Build an argument list from server-owned preset maps and bounded numeric settings. Keep raw flags, filter expressions, and protocol URLs outside the API contract. Use local input paths, a restrictive protocol allowlist, and bounded threads, duration, and output bytes. Cancel the entire child process group and remove partial artifacts.

## Verification

Use small generated files with known frame rate, sample rate, channel count, duration, and audio/video stream presence. Probe the result independently and verify the requested properties. Confirm cancellation leaves no downloadable file.
