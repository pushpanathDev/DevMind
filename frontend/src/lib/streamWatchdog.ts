/**
 * Client-side guard for SSE streams.
 *
 * - inactivity: no event of any kind (heartbeats included) for `inactivityMs`
 *   means the connection is dead.
 * - deadline: an absolute limit from the start of the stream. Nothing resets
 *   it, so backend "status" heartbeats can never keep a spinner alive forever.
 */

export type StreamTimeoutReason = "inactivity" | "deadline";

export interface StreamWatchdogOptions {
  inactivityMs: number;
  deadlineMs: number;
  onTimeout: (reason: StreamTimeoutReason) => void;
}

export interface StreamWatchdog {
  /** Call on every stream event. Resets only the inactivity timer. */
  onEvent(): void;
  stop(): void;
}

export const STREAM_INACTIVITY_MS = 90_000;
export const STREAM_DEADLINE_MS = 300_000;

export function createStreamWatchdog(opts: StreamWatchdogOptions): StreamWatchdog {
  let stopped = false;
  let inactivityTimer: ReturnType<typeof setTimeout> | undefined;

  const fire = (reason: StreamTimeoutReason) => {
    if (stopped) return;
    stop();
    opts.onTimeout(reason);
  };

  const armInactivity = () => {
    if (inactivityTimer) clearTimeout(inactivityTimer);
    inactivityTimer = setTimeout(() => fire("inactivity"), opts.inactivityMs);
  };

  const deadlineTimer = setTimeout(() => fire("deadline"), opts.deadlineMs);
  armInactivity();

  function stop() {
    stopped = true;
    if (inactivityTimer) clearTimeout(inactivityTimer);
    clearTimeout(deadlineTimer);
  }

  return {
    onEvent() {
      if (!stopped) armInactivity();
    },
    stop,
  };
}

export function streamTimeoutMessage(reason: StreamTimeoutReason): string {
  return reason === "deadline"
    ? "This took longer than 5 minutes, so it was stopped. Please try again or ask a narrower question."
    : "No response from the server for 90 seconds. Please try again.";
}
