/**
 * Base API client.
 *
 * All requests go through /api → Vite proxy → FastAPI backend (localhost:8000).
 * The browser never calls broker APIs or market-data providers directly.
 *
 * No API keys are stored or sent from the frontend.
 */

const API_BASE = "/api";

export class ApiRequestError extends Error {
  constructor(
    public readonly status: number,
    public readonly detail: string,
    /** Parsed error body, when the response carried JSON. Some backend refusals
     *  return a structured `detail` object (closed reason codes, backend-owned
     *  wording) rather than a string; flattening it to `detail` alone discards
     *  the reason. Callers that understand a specific contract narrow this
     *  themselves — it stays `unknown` so no caller can assume a shape. */
    public readonly body?: unknown
  ) {
    super(`API ${status}: ${detail}`);
    this.name = "ApiRequestError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  // Destructure headers out of init so the spread below cannot clobber the
  // merged headers object (which must always carry Content-Type: application/json
  // so the backend parses the JSON body rather than treating it as raw text).
  const { headers: initHeaders, ...restInit } = init ?? {};
  const response = await fetch(`${API_BASE}${path}`, {
    ...restInit,
    headers: {
      "Content-Type": "application/json",
      ...initHeaders,
    },
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    let body: unknown;
    try {
      body = await response.json();
      const parsed = body as { detail?: unknown };
      if (typeof parsed.detail === "string") detail = parsed.detail;
    } catch {
      // ignore parse error — use status text
      detail = response.statusText || detail;
    }
    throw new ApiRequestError(response.status, detail, body);
  }

  return response.json() as Promise<T>;
}

export const apiClient = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown, headers?: Record<string, string>) =>
    request<T>(path, {
      method: "POST",
      body: body !== undefined ? JSON.stringify(body) : undefined,
      headers,
    }),
  patch: <T>(path: string, body?: unknown, headers?: Record<string, string>) =>
    request<T>(path, {
      method: "PATCH",
      body: body !== undefined ? JSON.stringify(body) : undefined,
      headers,
    }),
  delete: <T>(path: string, headers?: Record<string, string>) =>
    request<T>(path, {
      method: "DELETE",
      headers,
    }),
};
