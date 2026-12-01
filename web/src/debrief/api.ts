export type Citation = {
  source_id: string;
  quote: string;
  status: string;
  excerpt: string;
};

type Observation = { observation: string; citations: Citation[] };
export type Finding = Observation & { title: string; remediation: string };
export type Draft = {
  findings: Finding[];
  counterevidence: Observation[];
  open_questions: string[];
};
export type Report = Draft & {
  session_id: string;
  provider: string;
  model: string;
  skill_version: string;
  stale: boolean;
};

export type Profile = {
  name: string;
  model: string;
  base_url: string;
  local: boolean;
};
export type Session = { id: string; ended_at: number };
export type SessionDetail = {
  sources: Record<string, string>;
  profiles: Profile[];
  profile_error: string;
  report: Report | null;
};
export type Preview = {
  profile: Profile;
  sources: Record<string, string>;
  fingerprint: string;
};
export type Counts = {
  correct: number;
  expected: number;
  unsupported: number;
  citations_matched: number;
  citations_total: number;
};
export type Scores = {
  model: string;
  skill_diff: string;
  cases: {
    id: string;
    sources: Record<string, string>;
    versions: Record<
      string,
      Counts & { output: unknown; adjudication: { rationale: string } }
    >;
  }[];
  totals: Record<string, Counts>;
};

async function request(path: string, body?: unknown) {
  const page = window as Window & {
    __SCARLIGHT_SESSION_TOKEN__?: string;
    __SCARLIGHT_BASE_PATH__?: string;
  };
  const token =
    page.__SCARLIGHT_SESSION_TOKEN__ ??
    document.querySelector<HTMLMetaElement>('meta[name="scarlight-token"]')
      ?.content;
  const headers = new Headers();
  if (token) headers.set("X-Scarlight-Session-Token", token);
  if (body !== undefined) headers.set("Content-Type", "application/json");
  const base = (page.__SCARLIGHT_BASE_PATH__ ?? "").replace(/\/+$/, "");
  const res = await fetch(base + "/api/debrief" + path, {
    method: body === undefined ? "GET" : "POST",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) {
    const error = await res.json().catch(() => ({}));
    throw new Error(
      typeof error.detail === "string"
        ? error.detail
        : "Request failed (" + res.status + ").",
    );
  }
  return res;
}

export async function fetchReview<T>(path: string, body?: unknown): Promise<T> {
  const res = await request(path, body);
  return res.json();
}

export async function downloadReport(path: string, kind: "markdown" | "json") {
  const response = await request(path + "/export/" + kind);
  const href = URL.createObjectURL(await response.blob());
  const anchor = document.createElement("a");
  anchor.href = href;
  anchor.download = kind === "markdown" ? "debrief.md" : "debrief.json";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}
