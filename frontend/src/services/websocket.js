/**
 * WebSocket Client — Real-Time Dashboard Updates
 *
 * Connects to /ws/dashboard, handles reconnection on disconnect,
 * and dispatches messages to Zustand store.
 *
 * Implements offline fallback:
 * - On disconnect, last received state is preserved in store
 * - UI shows data age banner when stale
 * - Auto-reconnects every 5 seconds
 */

const WS_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000")
  .replace("http", "ws")
  .replace("https", "wss");

let ws = null;
let reconnectTimer = null;
let onMessageCallback = null;
let onStatusCallback = null;

export const WS_STATUS = {
  CONNECTING: "connecting",
  CONNECTED: "connected",
  DISCONNECTED: "disconnected",
  RECONNECTING: "reconnecting",
};

export function connectWebSocket(onMessage, onStatus) {
  onMessageCallback = onMessage;
  onStatusCallback = onStatus;
  _connect();
}

function _connect() {
  if (ws && ws.readyState === WebSocket.OPEN) return;

  onStatusCallback?.(WS_STATUS.CONNECTING);
  ws = new WebSocket(`${WS_URL}/ws/dashboard`);

  ws.onopen = () => {
    onStatusCallback?.(WS_STATUS.CONNECTED);
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
  };

  ws.onmessage = (event) => {
    try {
      const message = JSON.parse(event.data);
      onMessageCallback?.(message);
    } catch {
      console.warn("Hali WS: Failed to parse message", event.data);
    }
  };

  ws.onclose = () => {
    onStatusCallback?.(WS_STATUS.RECONNECTING);
    reconnectTimer = setTimeout(() => {
      _connect();
    }, 5000);
  };

  ws.onerror = (err) => {
    console.warn("Hali WS: Connection error", err);
    ws.close();
  };
}

export function disconnectWebSocket() {
  if (reconnectTimer) clearTimeout(reconnectTimer);
  if (ws) ws.close();
  ws = null;
}
