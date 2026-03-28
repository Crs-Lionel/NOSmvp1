const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

const API_KEY = process.env.NEXT_PUBLIC_API_KEY || "viewer-key";

// Warn in dev if still using the placeholder key
if (
  typeof window !== "undefined" &&
  process.env.NODE_ENV === "development" &&
  API_KEY === "viewer-key"
) {
  console.warn(
    "[NarrativeOS] Using default API key 'viewer-key'. " +
    "Set NEXT_PUBLIC_API_KEY in .env.local for your environment."
  );
}

const DEFAULT_HEADERS = {
  "Content-Type": "application/json",
  "X-API-Key": API_KEY,
};

export async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: DEFAULT_HEADERS,
    cache: "no-store",
  });

  if (!response.ok) {
    throw new Error(`API request failed (${response.status}) for ${path}`);
  }

  return response.json() as Promise<T>;
}

export async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: DEFAULT_HEADERS,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw new Error(`POST ${path} failed (${response.status}): ${text}`);
  }

  return response.json() as Promise<T>;
}
