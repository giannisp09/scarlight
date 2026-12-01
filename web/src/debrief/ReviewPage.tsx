import { useEffect, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  ChevronRight,
  Fingerprint,
  FolderOpen,
} from "lucide-react";
import { fetchReview } from "./api";
import type { Preview, Report, Session, SessionDetail } from "./api";
import ReportView from "./ReportView";
import ScoresView from "./ScoresView";
import "./review.css";

function SessionList() {
  const [sessions, setSessions] = useState<Session[]>();
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    fetchReview<Session[]>("/sessions")
      .then((s) => {
        if (current) setSessions(s);
      })
      .catch((e) => {
        if (current) setError(e.message);
      });
    return () => {
      current = false;
    };
  }, []);
  return (
    <>
      <div className="rv-heading">
        <div>
          <span className="rv-kicker">Local workspace</span>
          <h1>Session debriefs</h1>
          <p>
            Inspect a completed session, check its evidence, and export the
            review.
          </p>
        </div>
      </div>
      <section className="rv-example">
        <BookOpen size={24} />
        <div>
          <h2>Access logging review</h2>
          <p>A recorded review with a configuration snapshot. Opens offline.</p>
        </div>
        <a className="rv-primary" href="?sample=1">
          Open sample session <ArrowRight size={16} />
        </a>
      </section>
      <section className="rv-section">
        <h2>Completed sessions</h2>
        <form
          className="rv-lookup"
          method="get"
          action={window.location.pathname}
        >
          <label htmlFor="rv-session-id">Open a session by ID</label>
          <div>
            <input
              id="rv-session-id"
              name="session"
              type="text"
              required
              maxLength={255}
              spellCheck={false}
              autoComplete="off"
            />
            <button type="submit">Open session</button>
          </div>
        </form>
        {error && (
          <p role="alert" className="rv-warning">
            {error}
          </p>
        )}
        {!sessions && !error && <p role="status">Loading sessions…</p>}
        {sessions?.length === 0 && (
          <p>No completed sessions in this profile.</p>
        )}
        {sessions?.map((s) => (
          <a
            className="rv-session"
            key={s.id}
            href={"?session=" + encodeURIComponent(s.id)}
          >
            <FolderOpen size={16} />
            <code>{s.id}</code>
            <span>
              {new Date(s.ended_at * 1000).toLocaleString()}
            </span> Debrief <ChevronRight size={16} />
          </a>
        ))}
      </section>
    </>
  );
}

function Sample() {
  const [record, setRecord] = useState<Report>();
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    fetchReview<Report>("/demo")
      .then((r) => {
        if (current) setRecord(r);
      })
      .catch((e) => {
        if (current) setError(e.message);
      });
    return () => {
      current = false;
    };
  }, []);
  if (error)
    return (
      <p role="alert" className="rv-warning">
        {error}
      </p>
    );
  return record ? (
    <ReportView report={record} path="/demo" sample />
  ) : (
    <p role="status">Loading sample session…</p>
  );
}

function SessionReview({ id }: { id: string }) {
  const path = "/sessions/" + encodeURIComponent(id);
  const [session, setSession] = useState<SessionDetail>();
  const [profile, setProfile] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [preview, setPreview] = useState<Preview>();
  const [working, setWorking] = useState(false);
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    fetchReview<SessionDetail>(path)
      .then((value) => {
        if (!current) return;
        setSession(value);
        setSelected(Object.keys(value.sources));
      })
      .catch((e) => {
        if (current) setError(e.message);
      });
    return () => {
      current = false;
    };
  }, [path]);
  async function submit() {
    setWorking(true);
    setError("");
    try {
      const selection = { provider: profile, source_ids: selected };
      if (!preview) {
        setPreview(await fetchReview<Preview>(path + "/preview", selection));
      } else {
        const saved = await fetchReview<Report>(path + "/generate", {
          ...selection,
          fingerprint: preview.fingerprint,
        });
        setSession((current) => current && { ...current, report: saved });
        setPreview(undefined);
        setEditing(false);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed.");
      setPreview(undefined);
    } finally {
      setWorking(false);
    }
  }
  const picked =
    preview?.profile ?? session?.profiles.find((p) => p.name === profile);
  return (
    <>
      {error && (
        <p className="rv-warning" role="alert">
          {error}
        </p>
      )}
      {!session && !error && <p role="status">Loading session…</p>}
      {session &&
        (session.report && !editing ? (
          <>
            <ReportView key={id} report={session.report} path={path} />
            {Object.keys(session.sources).length > 0 && (
              <button onClick={() => setEditing(true)}>
                Create a new review
              </button>
            )}
          </>
        ) : (
          <>
            <div className="rv-heading">
              <div>
                <span className="rv-kicker">Completed session</span>
                <h1>Create debrief</h1>
                <code>{id}</code>
              </div>
            </div>
            <section className="rv-section">
              <h2>Provider</h2>
              <label className="rv-field">
                Review profile
                <select
                  value={profile}
                  disabled={working}
                  onChange={(e) => {
                    setProfile(e.target.value);
                    setPreview(undefined);
                  }}
                >
                  <option value="">Select a configured profile</option>
                  {session.profiles.map((p) => (
                    <option value={p.name} key={p.name}>
                      {p.name} · {p.model}
                    </option>
                  ))}
                </select>
              </label>
              {picked && (
                <p>
                  <b>{picked.local ? "Local" : "Hosted"} model</b>{" "}
                  {picked.model} at <code>{picked.base_url}</code>
                </p>
              )}
              {!session.profiles.length && (
                <p>
                  {session.profile_error ||
                    "Add a review provider profile to generate a debrief."}
                </p>
              )}
            </section>
            <section className="rv-section">
              <h2>
                Redacted excerpts <span>{selected.length} selected</span>
              </h2>
              {Object.keys(session.sources).length === 0 && (
                <p>No reviewable tool output in this session.</p>
              )}
              {Object.entries(session.sources).map(([key, text]) => (
                <div key={key} className="rv-source-option">
                  <label>
                    <input
                      type="checkbox"
                      checked={selected.includes(key)}
                      disabled={working}
                      onChange={(e) => {
                        setSelected(
                          e.target.checked
                            ? [...selected, key]
                            : selected.filter((k) => k !== key),
                        );
                        setPreview(undefined);
                      }}
                    />{" "}
                    <code>{key}</code>
                  </label>
                  <pre>{preview?.sources[key] ?? text}</pre>
                </div>
              ))}
            </section>
            {preview && (
              <p role="status">
                Send {Object.keys(preview.sources).length} selected excerpts to{" "}
                <b>{preview.profile.model}</b> at{" "}
                <code>{preview.profile.base_url}</code>?
              </p>
            )}
            <div className="rv-actions">
              <button
                className="rv-primary"
                disabled={working || !profile || !selected.length}
                onClick={submit}
              >
                {working
                  ? "Working…"
                  : preview
                    ? "Send excerpts and generate"
                    : "Preview review request"}
                <ArrowRight size={15} />
              </button>
              {session.report && (
                <button
                  disabled={working}
                  onClick={() => {
                    setEditing(false);
                    setPreview(undefined);
                  }}
                >
                  Back to saved debrief
                </button>
              )}
            </div>
          </>
        ))}
    </>
  );
}

export default function ReviewPage() {
  const query = new URLSearchParams(window.location.search);
  const id = query.get("session");
  const sample = query.has("sample");
  const scores = query.has("scores");
  return (
    <div className="rv">
      <header className="rv-top">
        <div className="rv-top-inner">
          <a className="rv-brand" href="?">
            <Fingerprint size={27} /> Scarlight
          </a>
          <nav aria-label="Review navigation">
            <a href="?" aria-current={!scores ? "page" : undefined}>
              Session debriefs
            </a>
            <a href="?scores=1" aria-current={scores ? "page" : undefined}>
              Skill comparison
            </a>
          </nav>
        </div>
      </header>
      <main className="rv-main">
        {scores ? (
          <ScoresView />
        ) : sample ? (
          <Sample />
        ) : id ? (
          <SessionReview key={id} id={id} />
        ) : (
          <SessionList />
        )}
      </main>
    </div>
  );
}
