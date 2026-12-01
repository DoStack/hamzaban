// Injected into the Meet page before Meet's own scripts run.
// Collects every remote audio track Meet receives and records them as one
// mixed Opus/WebM stream. The bot never sends audio or video of its own.
(() => {
  if (window.__hz) return;
  const hz = (window.__hz = {
    trackIds: new Set(), pending: [], sinks: [], connected: 0, peak: 0,
    ctx: null, dest: null, analyser: null, rec: null, queue: Promise.resolve(), startedAt: 0,
  });

  function connect(track) {
    try {
      const stream = new MediaStream([track]);
      // Chrome only feeds a remote WebRTC track into Web Audio while a media
      // element is also consuming it, so keep a muted element playing it.
      const sink = new Audio();
      sink.volume = 0;
      sink.srcObject = stream;
      sink.play().catch(() => {});
      hz.sinks.push(sink);
      const source = hz.ctx.createMediaStreamSource(stream);
      source.connect(hz.dest);
      source.connect(hz.analyser);
      hz.connected += 1;
    } catch (error) {
      console.log("[hz] could not connect track", error && error.message);
    }
  }

  function attach(track) {
    if (!track || track.kind !== "audio" || hz.trackIds.has(track.id)) return;
    hz.trackIds.add(track.id);
    if (hz.ctx) connect(track);
    else hz.pending.push(track);
  }

  const Original = window.RTCPeerConnection;
  if (Original) {
    const Patched = function (...args) {
      const pc = new Original(...args);
      pc.addEventListener("track", (event) => attach(event.track));
      return pc;
    };
    Patched.prototype = Original.prototype;
    Object.setPrototypeOf(Patched, Original);
    window.RTCPeerConnection = Patched;
  }

  function toBase64(bytes) {
    let text = "";
    for (let i = 0; i < bytes.length; i += 0x8000) {
      text += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    }
    return btoa(text);
  }

  hz.start = () => {
    if (hz.rec) return true;
    hz.ctx = new AudioContext();
    hz.ctx.resume().catch(() => {});
    hz.dest = hz.ctx.createMediaStreamDestination();
    hz.analyser = hz.ctx.createAnalyser();
    hz.analyser.fftSize = 2048;
    const samples = new Float32Array(hz.analyser.fftSize);
    setInterval(() => {
      hz.analyser.getFloatTimeDomainData(samples);
      let max = 0;
      for (const value of samples) max = Math.max(max, Math.abs(value));
      hz.peak = Math.max(hz.peak, max);
    }, 250);
    // A silent source keeps the recorder producing data even when nobody talks.
    const silent = hz.ctx.createConstantSource();
    const gain = hz.ctx.createGain();
    gain.gain.value = 0;
    silent.connect(gain).connect(hz.dest);
    silent.start();
    hz.pending.forEach(connect);
    hz.pending = [];
    hz.rec = new MediaRecorder(hz.dest.stream, { mimeType: "audio/webm;codecs=opus", audioBitsPerSecond: 48000 });
    hz.rec.ondataavailable = (event) => {
      if (!event.data || !event.data.size) return;
      hz.queue = hz.queue.then(async () => {
        const bytes = new Uint8Array(await event.data.arrayBuffer());
        await window.__hzChunk(toBase64(bytes));
      });
    };
    hz.rec.start(5000);
    hz.startedAt = Date.now();
    return true;
  };

  // Record what the Meet tab itself plays (tab capture). Does not depend on how
  // Meet routes audio internally. Needs Chrome flag --auto-accept-this-tab-capture.
  hz.startTab = async () => {
    if (!hz.ctx) hz.start();
    const audioOptions = { suppressLocalAudioPlayback: false, echoCancellation: false, noiseSuppression: false, autoGainControl: false };
    const common = { audio: audioOptions, preferCurrentTab: true, selfBrowserSurface: "include" };
    // Only the audio is recorded; ask for the smallest video Chrome allows to save CPU.
    // getDisplayMedia accepts only max/ideal constraints, never min/exact.
    let stream;
    try {
      stream = await navigator.mediaDevices.getDisplayMedia({
        ...common,
        video: { displaySurface: "browser", width: { max: 320 }, height: { max: 240 }, frameRate: { max: 1 } },
      });
    } catch (error) {
      if (error && error.name === "NotAllowedError") throw error;
      stream = await navigator.mediaDevices.getDisplayMedia({ ...common, video: { displaySurface: "browser" } });
    }
    for (const track of stream.getVideoTracks()) {
      track.applyConstraints({ width: { max: 320 }, height: { max: 240 }, frameRate: { max: 1 } }).catch(() => {});
    }
    const audio = stream.getAudioTracks();
    if (!audio.length) return "no audio track";
    hz.tabStream = stream;
    const source = hz.ctx.createMediaStreamSource(new MediaStream(audio));
    source.connect(hz.dest);
    source.connect(hz.analyser);
    hz.tabAudio = true;
    return "tab audio: " + audio[0].label + "; video " + hz.tabVideo();
  };

  // Size and rate of the tab-capture video track, e.g. "320x180@1" (for the health report).
  hz.tabVideo = () => {
    const track = hz.tabStream && hz.tabStream.getVideoTracks()[0];
    if (!track) return "none";
    const s = track.getSettings ? track.getSettings() : {};
    return `${s.width || "?"}x${s.height || "?"}@${s.frameRate != null ? Math.round(s.frameRate * 10) / 10 : "?"}`;
  };

  hz.stop = () =>
    new Promise((resolve) => {
      if (!hz.rec || hz.rec.state === "inactive") return resolve(true);
      hz.rec.onstop = () => hz.queue.then(() => resolve(true));
      hz.rec.stop();
    });

  hz.tracks = () => hz.trackIds.size;
  // Audio health for the worker's reports: tracks seen, tracks wired in, loudest sample since last read.
  hz.health = () => {
    if (hz.ctx && hz.ctx.state !== "running") hz.ctx.resume().catch(() => {});
    const live = [...document.querySelectorAll("audio")].filter((el) => el.srcObject).length;
    const report = {
      tracks: hz.trackIds.size,
      connected: hz.connected,
      peak: Math.round(hz.peak * 1000) / 1000,
      ctx: hz.ctx ? hz.ctx.state : "none",
      tabAudio: !!hz.tabAudio,
      tabVideo: hz.tabVideo(),
      pageAudio: live,
    };
    hz.peak = 0;
    return report;
  };
})();
