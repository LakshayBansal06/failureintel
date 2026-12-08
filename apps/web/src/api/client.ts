import createClient, { type Middleware } from "openapi-fetch";
import type { paths } from "./schema";
import { useUi } from "@/store/ui";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

const auth: Middleware = {
  onRequest({ request }) {
    const token = useUi.getState().token;
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    return request;
  },
  onResponse({ response }) {
    if (response.status === 401 && !response.url.includes("/auth/login")) {
      useUi.getState().setSession(null, null);
    }
    return response;
  },
};

/** Typed client generated from the FastAPI OpenAPI schema (`npm run gen:api`). */
export const api = createClient<paths>({ baseUrl: "" });
api.use(auth);

type Result<T> = { data?: T; error?: unknown; response: Response };

export async function unwrap<T>(p: Promise<Result<T>>): Promise<T> {
  const { data, error, response } = await p;
  if (error !== undefined || !response.ok) {
    const detail = (error as { detail?: unknown } | undefined)?.detail;
    const msg =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d: { msg?: string; loc?: unknown[] }) => `${(d.loc ?? []).slice(-1)}: ${d.msg}`).join("; ")
          : response.statusText || "Request failed";
    throw new ApiError(response.status, msg);
  }
  return data as T;
}

/** Raw fetch for binary downloads / endpoints with free-form JSON. */
export async function rawFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const token = useUi.getState().token;
  const res = await fetch(path, {
    ...init,
    headers: { ...(init.headers || {}), ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  });
  if (res.status === 401) useUi.getState().setSession(null, null);
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : msg;
    } catch {
      /* body was not JSON */
    }
    throw new ApiError(res.status, msg);
  }
  return res;
}

export async function getJson<T>(path: string): Promise<T> {
  return (await rawFetch(path)).json() as Promise<T>;
}

export async function postJson<T>(path: string, body: unknown): Promise<T> {
  return (
    await rawFetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })
  ).json() as Promise<T>;
}

export async function downloadFile(path: string, filename: string) {
  const res = await rawFetch(path);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
