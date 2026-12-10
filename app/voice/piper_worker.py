"""Render one local Piper voice reply without putting text in command-line arguments."""
import io
import sys
import wave


def main():
    import onnxruntime
    from piper import PiperVoice

    onnxruntime.disable_telemetry_events()
    voice = PiperVoice.load(sys.argv[1])
    reply = sys.stdin.buffer.read().decode("utf-8")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        voice.synthesize_wav(reply, audio)
    sys.stdout.buffer.write(buffer.getvalue())


if __name__ == "__main__":
    main()
