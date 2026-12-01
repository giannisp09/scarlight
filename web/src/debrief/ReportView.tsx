import { useRef, useState } from "react";
import { ArrowDownToLine, Check, ChevronRight, FileText } from "lucide-react";
import { downloadReport } from "./api";
import type { Citation, Report } from "./api";

function Quote({ citation }: { citation: Citation }) {
  const { quote, excerpt } = citation;
  if (!excerpt) return <p>The source excerpt is unavailable.</p>;
  const at = quote ? excerpt.indexOf(quote) : -1;
  if (at < 0) return <pre>{excerpt}</pre>;
  return (
    <pre>
      {excerpt.slice(0, at)}
      <mark>{quote}</mark>
      {excerpt.slice(at + quote.length)}
    </pre>
  );
}

export default function ReportView({
  report,
  path,
  sample = false,
}: {
  report: Report;
  path: string;
  sample?: boolean;
}) {
  const all = [...report.findings, ...report.counterevidence].flatMap(
    (item) => item.citations,
  );
  const [picked, setPicked] = useState<Citation | undefined>(all[0]);
  const [error, setError] = useState("");
  const inspector = useRef<HTMLElement>(null);

  function citations(items: Citation[]) {
    if (!items.length) return <p className="rv-warning">No cited evidence.</p>;
    return (
      <div className="rv-citations">
        {items.map((c, i) => (
          <button
            key={i}
            className="rv-cite"
            aria-label={"Inspect " + c.source_id + ", " + c.status}
            aria-pressed={picked === c}
            onClick={() => {
              setPicked(c);
              inspector.current?.focus({ preventScroll: true });
              inspector.current?.scrollIntoView({ block: "nearest" });
            }}
          >
            <FileText size={14} />
            {c.source_id}
            <span>{c.status}</span>
            <ChevronRight size={14} />
          </button>
        ))}
      </div>
    );
  }

  return (
    <>
      <div className="rv-heading">
        <div>
          <span className="rv-kicker">
            {sample ? "Recorded sample session" : "Completed session"}
          </span>
          <h1>{sample ? "Access logging review" : "Session debrief"}</h1>
          <div className="rv-meta">
            <code>{report.session_id}</code>
            <span>{report.model}</span>
            <span>Skill {report.skill_version}</span>
          </div>
        </div>
        <div className="rv-actions">
          {(["markdown", "json"] as const).map((kind) => (
            <button
              key={kind}
              onClick={() =>
                downloadReport(path, kind).catch((e) => setError(e.message))
              }
            >
              <ArrowDownToLine size={15} />
              {kind === "markdown" ? "Markdown" : "JSON"}
            </button>
          ))}
        </div>
      </div>
      {error && (
        <p className="rv-warning" role="alert">
          {error}
        </p>
      )}
      {report.stale && (
        <p className="rv-warning" role="status">
          Saved debrief is stale. Review the changed or missing evidence.
        </p>
      )}
      <div className="rv-split">
        <div>
          <section className="rv-section">
            <h2>
              Findings <span>{report.findings.length}</span>
            </h2>
            {report.findings.length === 0 && <p>No findings recorded.</p>}
            {report.findings.map((f, index) => (
              <article key={index} className="rv-observation">
                <h3>{f.title}</h3>
                <p>{f.observation}</p>
                {citations(f.citations)}
                {f.remediation && (
                  <div className="rv-fix">
                    <b>Remediation</b>
                    <p>{f.remediation}</p>
                  </div>
                )}
              </article>
            ))}
          </section>
          <section className="rv-section">
            <h2>
              Counterevidence <span>{report.counterevidence.length}</span>
            </h2>
            {report.counterevidence.length === 0 && (
              <p>No counterevidence recorded.</p>
            )}
            {report.counterevidence.map((c, index) => (
              <article className="rv-observation" key={index}>
                <p>{c.observation}</p>
                {citations(c.citations)}
              </article>
            ))}
          </section>
          <section className="rv-section">
            <h2>
              Open questions <span>{report.open_questions.length}</span>
            </h2>
            {report.open_questions.length ? (
              <ul>
                {report.open_questions.map((q, i) => (
                  <li key={i}>{q}</li>
                ))}
              </ul>
            ) : (
              <p>No open questions recorded.</p>
            )}
          </section>
        </div>
        <aside
          className="rv-inspector"
          tabIndex={-1}
          ref={inspector}
          aria-label="Source excerpt"
        >
          <h2>
            <FileText size={18} /> Source excerpt
          </h2>
          {picked ? (
            <>
              <div className="rv-source-head">
                <code>{picked.source_id}</code>
                <span
                  className={
                    picked.status === "citation matched"
                      ? "rv-match"
                      : "rv-warning"
                  }
                >
                  {picked.status === "citation matched" && <Check size={14} />}{" "}
                  {picked.status}
                </span>
              </div>
              <Quote citation={picked} />
              {picked.excerpt && !picked.excerpt.includes(picked.quote) && (
                <>
                  <h3>Recorded quote</h3>
                  <pre>{picked.quote}</pre>
                </>
              )}
              <p className="rv-hint">
                Read the excerpt to judge whether it supports the observation.
              </p>
            </>
          ) : (
            <p>No citations available for inspection.</p>
          )}
        </aside>
      </div>
    </>
  );
}
