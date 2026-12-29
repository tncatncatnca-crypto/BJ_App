// Unthrottled Web Worker ticker so screen capture keeps running at 4-5 FPS
// even when the desktop user focuses the live casino browser window.
let timer: ReturnType<typeof setInterval> | null = null;

self.onmessage = (evt: MessageEvent) => {
  const { cmd, intervalMs } = evt.data || {};
  if (cmd === 'start') {
    if (timer !== null) clearInterval(timer);
    timer = setInterval(() => {
      self.postMessage({ tick: Date.now() });
    }, intervalMs || 220);
  } else if (cmd === 'stop') {
    if (timer !== null) {
      clearInterval(timer);
      timer = null;
    }
  }
};
