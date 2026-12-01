import { useEffect, useState } from "react";
import { fetchReview } from "./api";
import type { Scores } from "./api";

export default function ScoresView() {
  const [result, setResult] = useState<Scores>();
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    fetchReview<Scores>("/scores")
      .then((r) => {
        if (current) setResult(r);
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
          <span className="rv-kicker">Offline evaluation</span>
          <h1>Review skill comparison</h1>
          <p>Rescored from recorded outputs on held-out sessions.</p>
        </div>
      </div>
      {error && (
        <p role="alert" className="rv-warning">
          {error}
        </p>
      )}
      {!result && !error && <p role="status">Scoring recorded reviews…</p>}
      {result && (
        <>
          <div className="rv-meta">
            <span>Model {result.model}</span>
            <span>{result.cases.length} cases</span>
          </div>
          <section className="rv-section">
            <h2>Results</h2>
            <div className="rv-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Skill</th>
                    <th>Findings recovered</th>
                    <th>Unsupported findings</th>
                    <th>Matched citations</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(result.totals).map(([v, c]) => (
                    <tr key={v}>
                      <th>{v}</th>
                      <td>
                        {c.correct} / {c.expected}
                      </td>
                      <td>{c.unsupported}</td>
                      <td>
                        {c.citations_matched} / {c.citations_total}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section className="rv-section">
            <h2>Skill changes</h2>
            <details>
              <summary>Inspect the prompt diff</summary>
              <pre>{result.skill_diff}</pre>
            </details>
          </section>
          <section className="rv-section">
            <h2>Case recordings</h2>
            {result.cases.map((c) => (
              <details key={c.id}>
                <summary>{c.id}</summary>
                <h3>Inputs</h3>
                <pre>{JSON.stringify(c.sources, null, 2)}</pre>
                {Object.entries(c.versions).map(([v, value]) => (
                  <div key={v}>
                    <h3>{v} output</h3>
                    <p>
                      {value.correct} / {value.expected} findings recovered ·{" "}
                      {value.unsupported} unsupported ·{" "}
                      {value.citations_matched} / {value.citations_total}{" "}
                      citations matched
                    </p>
                    <p>{value.adjudication.rationale}</p>
                    <pre>{JSON.stringify(value.output, null, 2)}</pre>
                  </div>
                ))}
              </details>
            ))}
          </section>
        </>
      )}
    </>
  );
}
