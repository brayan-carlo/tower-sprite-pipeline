/** A legacy attempt may delegate one POST, even if the SDK tries to retry it. */
export async function createLegacyClient(model, clientModule) {
  const delegate = globalThis.fetch.bind(globalThis);
  const submitUrl = `https://queue.fal.run/${model}`;
  let submitted = false;
  const config = {
    credentials: process.env.FAL_KEY,
    retry: { maxRetries: 0 },
    fetch: async (input, init = {}) => {
      const request = input instanceof Request ? input : null;
      const method = String(init.method ?? request?.method ?? "GET").toUpperCase();
      if (method === "POST") {
        if (submitted || String(request?.url ?? input) !== submitUrl) {
          throw new DOMException("SUBMISSION_STATUS_UNKNOWN", "AbortError");
        }
        submitted = true;
        try {
          const response = await delegate(input, { ...init, redirect: "error" });
          if (!response.ok) throw new Error("submit response uncertain");
          // A successful header followed by a broken body is also uncertain.
          // Consume the clone here so SDK body parsing cannot trigger a retry.
          await response.clone().arrayBuffer();
          return response;
        } catch {
          // Queue-specific SDK retry settings can override client defaults.
          // AbortError is non-retryable even for an externally created client.
          throw new DOMException("SUBMISSION_STATUS_UNKNOWN", "AbortError");
        }
      }
      if (method !== "GET") throw new DOMException("UNEXPECTED_HTTP_METHOD", "AbortError");
      return delegate(input, init);
    },
  };
  if (clientModule) {
    // External wrappers may construct an SDK instance during module import.
    // Let it capture the guarded fetch, then restore the process-wide value.
    const previousFetch = globalThis.fetch;
    globalThis.fetch = config.fetch;
    try {
      const { fal } = await import(clientModule);
      if (typeof fal?.config === "function") fal.config(config);
      if (!fal?.queue || typeof fal.queue.submit !== "function") return fal;
      const queue = fal.queue;
      return { ...fal, queue: { ...queue, submit: async (...args) => {
        // Some wrappers resolve global fetch at call time, not construction.
        const beforeSubmit = globalThis.fetch;
        globalThis.fetch = config.fetch;
        try { return await queue.submit(...args); }
        finally { globalThis.fetch = beforeSubmit; }
      } } };
    } finally {
      globalThis.fetch = previousFetch;
    }
  }
  const { createFalClient } = await import("@fal-ai/client");
  return createFalClient(config);
}
