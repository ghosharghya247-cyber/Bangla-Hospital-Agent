"""One local ASR invocation per process so a timeout can stop native inference."""
import io
import json
import os
import sys

from app.audio import MAX_AUDIO_SECONDS, InvalidAudio

SAMPLE_RATE = 16000
MEDIA_FORMATS = "aac,aiff,amr,asf,au,caf,flac,matroska,webm,mov,mp4,m4a,mp3,ogg,wav,ape,wv"


def model_audio(data: bytes):
    """Decode an in-memory upload and resample its first audio track for Whisper."""
    import av
    import numpy as np

    samples = np.empty(MAX_AUDIO_SECONDS * SAMPLE_RATE, dtype=np.float32)
    count = 0

    def write_frames(frames):
        nonlocal count
        for frame in frames:
            end = count + frame.samples
            if end > samples.size:
                raise InvalidAudio("Audio must be 30 seconds or shorter")
            samples[count:end] = frame.to_ndarray()[0]
            count = end

    try:
        with av.open(io.BytesIO(data), mode="r", container_options={
            "format_whitelist": MEDIA_FORMATS,
            "protocol_whitelist": "pipe",
            "enable_drefs": "0",
        }) as container:
            if not container.streams.audio:
                raise InvalidAudio("The file does not contain audio")
            resampler = av.AudioResampler(format="fltp", layout="mono", rate=SAMPLE_RATE)
            for frame in container.decode(audio=0):
                frame.pts = None  # Use decoded samples, including for files with discontinuous timestamps.
                write_frames(resampler.resample(frame))
            write_frames(resampler.resample(None))
    except InvalidAudio:
        raise
    except (av.FFmpegError, OverflowError, ValueError) as exc:
        raise InvalidAudio("The audio format is unsupported or the file is damaged") from exc
    if not count:
        raise InvalidAudio("The file does not contain decodable audio")
    return samples[:count]


def main() -> None:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    try:
        audio = model_audio(sys.stdin.buffer.read())
    except InvalidAudio as exc:
        print(json.dumps({"invalid_audio": str(exc)}))
        return

    import onnxruntime
    from faster_whisper import WhisperModel

    onnxruntime.disable_telemetry_events()
    model_dir, device, compute_type, *options = sys.argv[1:]
    model = WhisperModel(
        model_dir, device=device, compute_type=compute_type, local_files_only=True
    )
    segments, _ = model.transcribe(
        audio, language="bn", task="transcribe", vad_filter=True,
        without_timestamps="--without-timestamps" in options,
    )
    print(json.dumps(" ".join(segment.text.strip() for segment in segments).strip()))


if __name__ == "__main__":
    main()
