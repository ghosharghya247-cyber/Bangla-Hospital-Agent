const voiceRate = 16000;
const frameBytes = voiceRate * 0.020 * 2;

class MicrophoneFrames extends AudioWorkletProcessor {
  constructor() {
    super();
    this.phase = 0;
    this.total = 0;
    this.count = 0;
    this.frame = new DataView(new ArrayBuffer(frameBytes));
    this.offset = 0;
  }

  process(inputs) {
    const input = inputs[0]?.[0];
    if (!input) return true;
    for (const sample of input) {
      this.total += sample;
      this.count += 1;
      this.phase += voiceRate;
      if (this.phase < sampleRate) continue;
      this.phase -= sampleRate;
      const average = Math.max(-1, Math.min(1, this.total / this.count));
      this.frame.setInt16(this.offset, Math.round(average * 32767), true);
      this.total = 0;
      this.count = 0;
      this.offset += 2;
      if (this.offset === this.frame.byteLength) {
        const buffer = this.frame.buffer;
        this.port.postMessage(buffer, [buffer]);
        this.frame = new DataView(new ArrayBuffer(frameBytes));
        this.offset = 0;
      }
    }
    return true;
  }
}

registerProcessor('microphone-frames', MicrophoneFrames);
