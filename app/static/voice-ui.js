(() => {
  const voiceRate = 16000;
  const frameSamples = voiceRate * 0.020;
  const frameBytes = frameSamples * 2;
  const startButton = document.getElementById('voice-start');
  const stopButton = document.getElementById('voice-stop');
  const status = document.getElementById('voice-status');
  const textForm = document.getElementById('voice-text');
  const textInput = document.getElementById('voice-text-input');
  const buttons = document.getElementById('voice-confirmation');
  const confirm = document.getElementById('voice-confirm');
  const cancel = document.getElementById('voice-cancel');
  const simulatorControls = ['start', 'send-text', 'audio', 'audio-file'].map(id => document.getElementById(id));
  let active = null;
  let enabled = false;

  function clearPlayback(call) {
    clearTimeout(call.markerTimer);
    for (const source of call.sources) source.stop();
    call.sources.clear();
    call.nextStart = 0;
  }

  function finish(call, message) {
    if (active !== call) return;
    active = null;
    if (call.socket?.readyState === WebSocket.OPEN) call.socket.send(JSON.stringify({type: 'stop'}));
    call.socket?.close();
    clearPlayback(call);
    call.stream?.getTracks().forEach(track => track.stop());
    call.capture?.disconnect();
    call.input?.disconnect();
    if (call.context) void call.context.close().catch(() => {});
    buttons.hidden = true;
    textForm.hidden = true;
    textForm.reset();
    startButton.disabled = !enabled;
    stopButton.hidden = true;
    simulatorControls.forEach(control => { control.disabled = false; });
    status.textContent = message;
    void loadPreview();
  }

  function playFrame(call, data) {
    const context = call.context;
    if (call.nextStart - context.currentTime > 0.4) {
      finish(call, 'Playback fell behind. Start a new voice conversation.');
      return;
    }
    const pcm = new DataView(data);
    const audio = context.createBuffer(1, frameSamples, voiceRate);
    const samples = audio.getChannelData(0);
    for (let index = 0; index < samples.length; index += 1) {
      samples[index] = pcm.getInt16(index * 2, true) / 32768;
    }
    const source = context.createBufferSource();
    source.buffer = audio;
    source.connect(context.destination);
    call.sources.add(source);
    source.onended = () => {
      call.sources.delete(source);
      source.disconnect();
    };
    const startAt = call.nextStart > context.currentTime ? call.nextStart : context.currentTime + 0.06;
    source.start(startAt);
    call.nextStart = startAt + audio.duration;
  }

  function handleMessage(call, event) {
    if (active !== call) return;
    if (event.data instanceof ArrayBuffer) {
      if (event.data.byteLength === frameBytes) playFrame(call, event.data);
      return;
    }
    const message = JSON.parse(event.data);
    if (message.type === 'flush') {
      clearPlayback(call);
      buttons.hidden = true;
      textForm.hidden = true;
    } else if (message.type === 'playback-end') {
      const acknowledge = () => {
        if (active !== call || call.socket.readyState !== WebSocket.OPEN) return;
        const remaining = (call.nextStart - call.context.currentTime) * 1000;
        if (remaining > 0 || call.context.state !== 'running') {
          call.markerTimer = setTimeout(acknowledge, Math.max(20, remaining + 5));
        } else {
          call.socket.send(JSON.stringify({type: 'played', marker: message.marker}));
        }
      };
      acknowledge();
    } else if (message.type === 'turn') {
      if (message.caller) line('Caller', message.caller);
      line('Agent', message.reply);
    } else if (message.type === 'listening') {
      call.capturing = true;
      buttons.hidden = !message.confirm;
      textForm.hidden = message.confirm;
      if (message.confirm) {
        status.textContent = 'Review the booking above, then confirm or cancel.';
      } else {
        status.textContent = call.recognitionMissed
          ? 'Could not make out the words. Try again in Bangla.'
          : 'Listening…';
      }
    } else if (message.type === 'speech-detected') {
      call.recognitionMissed = false;
      status.textContent = 'Speech detected…';
    } else if (message.type === 'recognition-missed') {
      call.recognitionMissed = true;
    } else if (message.type === 'speaking') {
      buttons.hidden = true;
      textForm.hidden = true;
      status.textContent = 'Agent speaking…';
    } else if (message.type === 'transcribing') {
      buttons.hidden = true;
      status.textContent = 'Transcribing locally…';
    } else if (message.type === 'error') {
      finish(call, message.message);
    } else if (message.type === 'end') {
      finish(call, ({
        complete: 'Voice conversation ended.',
        staff: 'The demo flagged this call for staff review.',
        timeout: 'The voice conversation timed out.',
        failure: 'The local speech provider failed. Try text or restart voice.',
      })[message.reason] || 'Voice conversation ended.');
    }
  }

  async function startVoice() {
    if (active || !enabled || busy) return;
    const call = {sources: new Set(), nextStart: 0, capturing: false};
    active = call;
    startButton.disabled = true;
    stopButton.hidden = false;
    simulatorControls.forEach(control => { control.disabled = true; });
    status.textContent = 'Allow microphone access to start.';
    try {
      call.context = new AudioContext();
      await call.context.resume();
      if (active !== call) return;
      await call.context.audioWorklet.addModule('/voice/capture.js');
      if (active !== call) return;
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true},
      });
      if (active !== call) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      call.stream = stream;
      call.capture = new AudioWorkletNode(call.context, 'microphone-frames');
      call.input = call.context.createMediaStreamSource(stream);
      const mute = call.context.createGain();
      mute.gain.value = 0;
      call.input.connect(call.capture).connect(mute).connect(call.context.destination);
      call.socket = new WebSocket(new URL('/voice/live', location.href));
      call.socket.binaryType = 'arraybuffer';
      call.socket.onopen = () => { status.textContent = 'Starting the local voice model…'; };
      call.socket.onmessage = event => handleMessage(call, event);
      call.socket.onclose = () => finish(call, 'Voice connection closed. Try starting again.');
      call.socket.onerror = () => finish(call, 'Could not connect to the local voice session.');
      call.capture.port.onmessage = ({data}) => {
        if (active === call && call.capturing && call.socket.readyState === WebSocket.OPEN) {
          if (call.socket.bufferedAmount > 16 * frameBytes) {
            finish(call, 'Microphone audio fell behind. Start a new voice conversation.');
          } else {
            call.socket.send(data);
          }
        }
      };
      callId = null;
      document.getElementById('chat').replaceChildren();
      setReplyAudio();
    } catch (error) {
      finish(call, error.name === 'NotAllowedError' ? 'Microphone permission was denied.' : 'Could not open the microphone.');
    }
  }

  function decision(type) {
    if (!active || buttons.hidden || active.socket?.readyState !== WebSocket.OPEN) return;
    buttons.hidden = true;
    active.socket.send(JSON.stringify({type}));
  }

  startButton.onclick = () => void startVoice();
  stopButton.onclick = () => { if (active) finish(active, 'Voice conversation ended.'); };
  confirm.onclick = () => decision('confirm');
  cancel.onclick = () => decision('cancel');
  textForm.onsubmit = event => {
    event.preventDefault();
    const text = textInput.value.trim();
    if (!active || textForm.hidden || !text || active.socket?.readyState !== WebSocket.OPEN) return;
    active.recognitionMissed = false;
    textForm.hidden = true;
    textForm.reset();
    active.socket.send(JSON.stringify({type: 'typed', text}));
  };
  window.addEventListener('pagehide', () => { if (active) finish(active, 'Voice conversation ended.'); });

  fetch('/voice/status', {cache: 'no-store'}).then(response => response.json()).then(settings => {
    if (!settings.enabled) {
      status.textContent = 'To enable the microphone, restart the website with BROWSER_VOICE=1.';
    } else if (!settings.websocket_ready) {
      status.textContent = 'Install the voice dependencies from requirements-voice.txt and restart the website.';
    } else if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode) {
      status.textContent = 'Open the local website at 127.0.0.1 in a browser with microphone support.';
    } else {
      enabled = true;
      startButton.disabled = false;
      status.textContent = 'Use headphones and wait until the agent finishes its greeting.';
    }
  }).catch(() => { status.textContent = 'Could not check whether voice is enabled.'; });
})();
