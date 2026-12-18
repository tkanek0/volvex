import type { ClientRequest, ServerEvent } from "./types";

type Listener = (event: ServerEvent) => void;
type StatusListener = (connected: boolean) => void;

/** WebSocket connection to the local Volvex server, reconnecting when dropped. */
export type Connection = {
  send: (request: ClientRequest) => void;
  onEvent: (listener: Listener) => () => void;
  onStatus: (listener: StatusListener) => () => void;
};

/**
 * Connect to the server that served this page. The page URL carries the secret
 * (`?t=...`) that the server requires on the WebSocket. The socket opens when the first
 * event listener subscribes, so the first status change and the snapshot are not missed.
 */
export const connect = (): Connection => {
  const token = new URLSearchParams(window.location.search).get("t") ?? "";
  const url = `ws://${window.location.host}/ws?t=${encodeURIComponent(token)}`;
  const listeners = new Set<Listener>();
  const statusListeners = new Set<StatusListener>();
  let socket: WebSocket | null = null;
  let retryMs = 500;
  let started = false;

  const open = (): void => {
    const ws = new WebSocket(url);
    socket = ws;
    ws.onopen = () => {
      retryMs = 500;
      statusListeners.forEach((l) => l(true));
    };
    ws.onmessage = (message: MessageEvent<string>) => {
      const event = JSON.parse(message.data) as ServerEvent;
      listeners.forEach((l) => l(event));
    };
    ws.onclose = () => {
      statusListeners.forEach((l) => l(false));
      socket = null;
      window.setTimeout(open, retryMs);
      retryMs = Math.min(retryMs * 2, 5000);
    };
  };

  return {
    send: (request) => {
      if (socket?.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify(request));
      }
    },
    onEvent: (listener) => {
      listeners.add(listener);
      if (!started) {
        started = true;
        open();
      }
      return () => listeners.delete(listener);
    },
    onStatus: (listener) => {
      statusListeners.add(listener);
      return () => statusListeners.delete(listener);
    },
  };
};
