import {
  createContext,
  useContext,
  useState,
  useEffect,
  useCallback,
  useRef,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { request, ApiError } from "./api";
import type { Profile } from "./types";
type Session = { token: string; profile: Profile; expires: number };
type Auth = {
  session: Session | null;
  message: string;
  start: (path: string, body?: unknown) => Promise<void>;
  end: (message?: string) => void;
  api: <T>(
    path: string,
    method?: string,
    body?: unknown,
    signal?: AbortSignal,
  ) => Promise<T>;
};
const Context = createContext<Auth | null>(null);
export const useAuth = () => useContext(Context)!;
export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, set] = useState<Session | null>(null),
    [message, note] = useState("");
  const cache = useQueryClient();
  const identity = useRef<Session | null>(null);
  const end = useCallback(
    (reason = "") => {
      identity.current = null;
      cache.clear();
      set(null);
      note(reason);
    },
    [cache],
  );
  useEffect(() => {
    if (session) {
      const id = setTimeout(
        () =>
          end("Your session expired. Sign in or start a new guest session."),
        Math.max(0, session.expires - Date.now()),
      );
      return () => clearTimeout(id);
    }
  }, [session, end]);
  async function start(path: string, body?: unknown) {
    const { access_token: token } = await request<{ access_token: string }>(
      path,
      undefined,
      "POST",
      body,
    );
    const profile = await request<Profile>("/users/me", token);
    const payload = JSON.parse(
      atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")),
    );
    cache.clear();
    note("");
    identity.current = { profile, token, expires: payload.exp * 1000 };
    set(identity.current);
  }
  async function api<T>(
    path: string,
    method = "GET",
    body?: unknown,
    signal?: AbortSignal,
  ) {
    try {
      return await request<T>(path, session?.token, method, body, signal);
    } catch (e) {
      if (
        e instanceof ApiError &&
        e.status === 401 &&
        identity.current === session &&
        !signal?.aborted
      )
        end("Your session expired. Please sign in again.");
      throw e;
    }
  }
  return (
    <Context.Provider value={{ session, message, start, end, api }}>
      {children}
    </Context.Provider>
  );
}
