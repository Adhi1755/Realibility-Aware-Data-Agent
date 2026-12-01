import { clearSession, getToken } from "@/lib/auth/token";
import type { ErrorResponse } from "@/types/api";

export const API_BASE_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
export const API_V1 = `${API_BASE_URL}/api/v1`;

/** Every failed call surfaces as one ApiError, whatever the cause (network, backend error shape, bad contract). */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
    readonly requestId?: string | null,
    readonly details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export type RequestOptions = {
  method?: "GET" | "POST" | "DELETE";
  body?: unknown;
  form?: FormData;
  query?: Record<string, string | number | boolean | null | undefined | (string | number)[]>;
  signal?: AbortSignal;
};

export function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const url = new URL(`${API_V1}${path}`);
  for (const [k, v] of Object.entries(query ?? {})) {
    if (Array.isArray(v)) v.forEach((x) => url.searchParams.append(k, String(x)));
    else if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, String(v));
  }
  return url.toString();
}

export async function apiFetch<T>(path: string, opts: RequestOptions = {}, base: "v1" | "root" = "v1"): Promise<T> {
  const url = base === "v1" ? buildUrl(path, opts.query) : `${API_BASE_URL}${path}`;
  let res: Response;
  const token = getToken();
  try {
    res = await fetch(url, {
      method: opts.method ?? "GET",
      signal: opts.signal,
      headers: {
        Accept: "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(opts.body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: opts.form ?? (opts.body !== undefined ? JSON.stringify(opts.body) : undefined),
      cache: "no-store",
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError("Cannot reach the RADA backend.", 0, "network_error");
  }

  const requestId = res.headers.get("x-request-id");
  if (res.status === 204) return undefined as T;

  let payload: unknown = null;
  try {
    payload = await res.json();
  } catch {
    /* non-JSON body */
  }
  if (!res.ok) {
    // An expired or revoked token on a data route ends the session; the auth gate then returns the user to /signin.
    if (res.status === 401 && token && !path.startsWith("/auth/")) clearSession();
    const err = (payload as Partial<ErrorResponse> | null)?.error;
    // FastAPI's own 422s that bypass the handler would be {detail: ...}; the backend normalises them, but stay defensive.
    throw new ApiError(
      err?.message ?? `Request failed with status ${res.status}.`,
      res.status,
      err?.code ?? "http_error",
      (payload as Partial<ErrorResponse> | null)?.request_id ?? requestId,
      err?.details,
    );
  }
  return payload as T;
}
