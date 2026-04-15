import { getAccessToken } from "@/lib/auth";

export type ApiFetchOptions = RequestInit & {
  timeoutMs?: number;
  retries?: number;
  retryDelayMs?: number;
  retryOn?: (res: Response) => boolean;
};

type AbortReason = "timeout" | "offline" | "caller";

/** Release TCP / service worker slot when discarding a response we will retry or drop. */
async function discardResponseBody(res: Response): Promise<void> {
  try {
    if (res.body) await res.body.cancel();
  } catch {
    /* ignore */
  }
}

function isAbortError(err: unknown): boolean {
  return (
    err instanceof DOMException
      ? err.name === "AbortError"
      : typeof err === "object" &&
          err !== null &&
          "name" in err &&
          (err as { name?: unknown }).name === "AbortError"
  );
}

function sleep(ms: number, signal?: AbortSignal) {
  if (ms <= 0) return Promise.resolve();
  return new Promise<void>((resolve, reject) => {
    let done = false;
    let t: ReturnType<typeof setTimeout> | null = null;

    function cleanup() {
      if (t) clearTimeout(t);
      t = null;
      if (signal) signal.removeEventListener("abort", onAbort);
    }

    function finishResolve() {
      if (done) return;
      done = true;
      cleanup();
      resolve();
    }

    function finishReject(err: unknown) {
      if (done) return;
      done = true;
      cleanup();
      reject(err);
    }

    function onAbort() {
      finishReject(new DOMException("Aborted", "AbortError"));
    }

    if (signal?.aborted) {
      onAbort();
      return;
    }

    if (signal) signal.addEventListener("abort", onAbort);
    t = setTimeout(finishResolve, ms);
  });
}

/** One controller per in-flight `apiFetch`; cleared in `finally`. Offline aborts all of them. */
const inflightControllers = new Set<AbortController>();
let offlineListenerInstalled = false;

/** For debugging / tests: how many `apiFetch` calls are currently awaiting `fetch`. */
export function getInflightApiFetchCount(): number {
  return inflightControllers.size;
}

function installOfflineAbortListener() {
  if (offlineListenerInstalled) return;
  if (typeof window === "undefined") return;
  offlineListenerInstalled = true;
  window.addEventListener("offline", () => {
    for (const controller of inflightControllers) {
      try {
        controller.abort("offline" satisfies AbortReason);
      } catch {
        controller.abort();
      }
    }
  });
}

export const apiFetch = async (
  input: RequestInfo | URL,
  init: ApiFetchOptions = {}
) => {
  installOfflineAbortListener();

  if (typeof navigator !== "undefined" && navigator && navigator.onLine === false) {
    throw new Error("Network offline");
  }

  const headers = new Headers(init.headers || {});
  const token = getAccessToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const {
    timeoutMs = 60_000,
    retries = init.method && init.method.toUpperCase() !== "GET" ? 0 : 2,
    retryDelayMs = 250,
    retryOn = (res: Response) =>
      res.status === 408 ||
      res.status === 425 ||
      res.status === 429 ||
      res.status === 500 ||
      res.status === 502 ||
      res.status === 503 ||
      res.status === 504,
    signal: callerSignal,
    ...rest
  } = init;

  const controller = new AbortController();
  inflightControllers.add(controller);

  let timeoutId: ReturnType<typeof setTimeout> | null = null;
  const cleanupFns: Array<() => void> = [];

  try {
    if (callerSignal) {
      const onCallerAbort = () => {
        try {
          controller.abort("caller" satisfies AbortReason);
        } catch {
          controller.abort();
        }
      };
      if (callerSignal.aborted) onCallerAbort();
      else {
        callerSignal.addEventListener("abort", onCallerAbort, { once: true });
        cleanupFns.push(() =>
          callerSignal.removeEventListener("abort", onCallerAbort)
        );
      }
    }

    if (timeoutMs > 0) {
      timeoutId = setTimeout(() => {
        try {
          controller.abort("timeout" satisfies AbortReason);
        } catch {
          controller.abort();
        }
      }, timeoutMs);
    }

    let attempt = 0;
    // eslint-disable-next-line no-constant-condition
    while (true) {
      try {
        const res = await fetch(input, {
          ...rest,
          headers,
          signal: controller.signal,
        });

        if (attempt < retries && retryOn(res)) {
          await discardResponseBody(res);
          attempt += 1;
          if (typeof navigator !== "undefined" && navigator.onLine === false) {
            throw new Error("Network offline");
          }
          await sleep(retryDelayMs * attempt, controller.signal);
          continue;
        }

        return res;
      } catch (err) {
        if (isAbortError(err)) throw err;
        if (attempt >= retries) throw err;
        if (typeof navigator !== "undefined" && navigator.onLine === false) {
          throw new Error("Network offline");
        }
        attempt += 1;
        await sleep(retryDelayMs * attempt, controller.signal);
      }
    }
  } finally {
    if (timeoutId) clearTimeout(timeoutId);
    for (const fn of cleanupFns) fn();
    inflightControllers.delete(controller);
  }
};
