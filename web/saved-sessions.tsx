import { useEffect, useState } from "react";
import { sourceLine } from "../src/contracts/citations.js";
import type { SavedSessionPage, SavedSessionTranscript } from "../src/contracts/jobs.js";

async function read<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error?.message ?? "Saved sessions could not be read");
  return body;
}
export function SavedSessions({ onContinue }: { onContinue: (id: string) => void }) {
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const [page, setPage] = useState<SavedSessionPage | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [transcript, setTranscript] = useState<SavedSessionTranscript | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  // biome-ignore lint/correctness/useExhaustiveDependencies: version explicitly refreshes the saved-session page.
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    read<SavedSessionPage>(`/api/sessions?offset=${offset}&limit=25`, controller.signal)
      .then(setPage)
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [offset, version]);
  // biome-ignore lint/correctness/useExhaustiveDependencies: version also refreshes the selected conversation.
  useEffect(() => {
    setTranscript(null);
    if (!selected) return;
    const controller = new AbortController();
    setError("");
    read<SavedSessionTranscript>(`/api/sessions/${selected}`, controller.signal)
      .then(setTranscript)
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure.message);
      });
    return () => controller.abort();
  }, [selected, version]);
  return (
    <details className="panel saved-sessions">
      <summary>Saved sessions</summary>
      <div className="section-heading">
        <p className="secondary">Local sessions from the dashboard and CLI.</p>
        <button type="button" className="secondary-button" onClick={() => setVersion((value) => value + 1)}>
          Refresh sessions
        </button>
      </div>
      {loading && <p role="status">Loading sessions…</p>}
      {error && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
      {!loading && page?.sessions.length === 0 && <p>No saved sessions on this page.</p>}
      <div className="session-browser">
        <div className="session-list">
          {page?.sessions.map((session) => (
            <button
              type="button"
              disabled={loading}
              key={session.id}
              aria-pressed={selected === session.id}
              onClick={() => setSelected(session.id)}
            >
              <strong>{session.title || "Untitled session"}</strong>
              <span>
                {session.turns} saved turns · {new Date(session.updated).toLocaleString()}
              </span>
            </button>
          ))}
        </div>
        {selected && (
          <section className="session-transcript">
            {!transcript && !error && <p role="status">Loading conversation…</p>}
            {transcript && (
              <>
                <div className="section-heading">
                  <h3>Conversation</h3>
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => onContinue(transcript.id)}
                  >
                    Continue saved session
                  </button>
                </div>
                {transcript.pendingTurn && <p className="notice">The last turn has no saved completion.</p>}
                {!transcript.messages.length && <p>No conversation messages were saved.</p>}
                {transcript.messages.map((message) => (
                  <article
                    key={`${message.turn}-${message.sequence}-${message.role}`}
                    className={`session-message ${message.role}`}
                  >
                    <header>
                      {message.role === "user"
                        ? "You"
                        : message.role === "assistant"
                          ? "Assistant"
                          : "Status"}
                      {message.partial ? " · Partial response" : ""}
                    </header>
                    <div>{message.text}</div>
                    {message.sources.length > 0 && (
                      <ul>
                        {message.sources.map((source) => (
                          <li key={source.id}>{sourceLine(source)}</li>
                        ))}
                      </ul>
                    )}
                  </article>
                ))}
              </>
            )}
          </section>
        )}
      </div>
      <div className="research-actions">
        <button
          type="button"
          className="secondary-button"
          disabled={offset === 0 || loading}
          onClick={() => {
            setSelected(null);
            setOffset((value) => Math.max(0, value - 25));
          }}
        >
          Previous sessions
        </button>
        <button
          type="button"
          className="secondary-button"
          disabled={page?.nextOffset == null || loading}
          onClick={() => {
            if (page?.nextOffset != null) {
              setSelected(null);
              setOffset(page.nextOffset);
            }
          }}
        >
          Next sessions
        </button>
      </div>
    </details>
  );
}
