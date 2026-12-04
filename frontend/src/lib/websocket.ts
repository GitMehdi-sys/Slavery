/**
 * Reconnecting WebSocket hooks for Leaderboard, User Feed, Admin Cockpit, and CCTV Dashboard.
 */
import { useEffect, useRef, useState, useCallback } from 'react';
import { CctvWebSocketMessage, WSMessage } from './types';
import { API_BASE, tokenStorage } from './api';

function getWsOrigin(): string {
  const configured = process.env.NEXT_PUBLIC_WS_URL;
  if (configured) {
    return configured.replace(/\/ws\/.*$/, '');
  }
  return API_BASE.replace(/^http/, 'ws');
}

function useReconnectingSocket<T>(
  path: string | null,
  onMessage?: (msg: T) => void
) {
  const [isConnected, setIsConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const onMessageRef = useRef(onMessage);
  onMessageRef.current = onMessage;

  useEffect(() => {
    if (!path) return;
    let unmounted = false;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;

    const connect = () => {
      if (unmounted) return;
      const url = `${getWsOrigin()}${path}`;
      try {
        const ws = new WebSocket(url);
        wsRef.current = ws;

        ws.onopen = () => {
          attempt = 0;
          setIsConnected(true);
        };

        ws.onmessage = (event) => {
          try {
            const parsed = JSON.parse(event.data) as T;
            onMessageRef.current?.(parsed);
          } catch {
            // Ignore malformed frames
          }
        };

        ws.onclose = () => {
          setIsConnected(false);
          if (!unmounted) {
            const backoff = Math.min(30000, 1000 * Math.pow(1.5, attempt++));
            retryTimer = setTimeout(connect, backoff);
          }
        };

        ws.onerror = () => {
          ws.close();
        };
      } catch {
        if (!unmounted) {
          retryTimer = setTimeout(connect, 3000);
        }
      }
    };

    connect();

    return () => {
      unmounted = true;
      if (retryTimer) clearTimeout(retryTimer);
      if (wsRef.current) wsRef.current.close();
    };
  }, [path]);

  return { isConnected };
}

export function useLeaderboardWS(onMessage?: (msg: WSMessage) => void) {
  return useReconnectingSocket<WSMessage>('/ws/leaderboard/', onMessage);
}

export function useUserFeedWS(enabled: boolean, onMessage?: (msg: WSMessage) => void) {
  const token = enabled ? tokenStorage.getAccess() : null;
  const path = token ? `/ws/user/?token=${encodeURIComponent(token)}` : null;
  return useReconnectingSocket<WSMessage>(path, onMessage);
}

export function useAdminCockpitWS(enabled: boolean, onMessage?: (msg: WSMessage) => void) {
  const token = enabled ? tokenStorage.getAccess() : null;
  const path = token ? `/ws/admin/live/?token=${encodeURIComponent(token)}` : null;
  return useReconnectingSocket<WSMessage>(path, onMessage);
}

export function useCctvWebSocket(onMessage?: (msg: CctvWebSocketMessage) => void) {
  const token = tokenStorage.getAccess();
  const path = token ? `/ws/dashboard/?token=${encodeURIComponent(token)}` : null;
  const { isConnected } = useReconnectingSocket<CctvWebSocketMessage>(path, onMessage);
  const sendPing = useCallback(() => {}, []);
  return { isConnected, sendPing };
}
