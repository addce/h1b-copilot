import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { ask, type Answer } from "./api";
import Guilloche from "./Guilloche";
import ResultTable from "./ResultTable";

const EXAMPLES = [
  "Which 10 companies filed the most entry-level software developer LCAs in FY2026?",
  "Compare new-grad software developer pay in Seattle, San Francisco, New York and Austin.",
  "How many H-1B LCAs did Microsoft file each year from FY2024 to FY2026?",
  "Which 10 Texas cities pay data scientists the most?",
];

interface Entry {
  id: number;
  question: string;
  answer?: Answer;
  error?: string;
}

export default function App() {
  const [entries, setEntries] = useState<Entry[]>([]);
  const [draft, setDraft] = useState("");
  const last = useRef<HTMLElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const newest = entries.at(-1);
  const waiting = newest !== undefined && !newest.answer && !newest.error;

  // Bring a new question to the top, so its answer has room to appear below it.
  useEffect(() => {
    last.current?.scrollIntoView({ block: "start" });
  }, [entries.length]);

  async function send(text: string) {
    const question = text.trim();
    if (question.length < 3 || waiting) return;
    const id = Date.now();
    setEntries((all) => [...all, { id, question }]);
    setDraft("");
    input.current?.focus();
    const outcome: Partial<Entry> = await ask(question).then(
      (answer) => ({ answer }),
      (e: Error) => ({ error: e.message }),
    );
    setEntries((all) => all.map((entry) => (entry.id === id ? { ...entry, ...outcome } : entry)));
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    send(draft);
  }

  function onKeyDown(event: KeyboardEvent) {
    // isComposing: Enter also picks a word while typing Chinese or Japanese.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send(draft);
    }
  }

  return (
    <div className="app">
      <aside>
        <Guilloche />
        <div className="about">
          <p className="name">H-1B Job Copilot</p>
          <p>
            Before a company can sponsor an <span className="nowrap">H-1B</span> worker, it files a Labor Condition Application (LCA) with the US
            Department of Labor. The filing names the job, the city and the pay.
          </p>
          <p>An LCA is not a visa approval or a hire. It shows who is prepared to sponsor, and at what wage.</p>
          <p className="coverage">1.5 million certified <span className="nowrap">H-1B</span> filings, October 2023 to September 2026</p>
        </div>
      </aside>

      <main>
        <div className="thread" aria-live="polite">
          {entries.length === 0 && (
            <section className="start">
              <h1>See who files H-1Bs, where, and at what pay</h1>
              <ul>
                {EXAMPLES.map((example) => (
                  <li key={example}>
                    <button type="button" onClick={() => send(example)}>{example}</button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {entries.map((entry) => (
            <article key={entry.id} ref={entry === newest ? last : undefined}>
              <h2>{entry.question}</h2>
              {entry.answer && <AnswerView answer={entry.answer} />}
              {entry.error && (
                <div className="error" role="alert">
                  <p>{entry.error}</p>
                  <button type="button" className="link" disabled={waiting} onClick={() => send(entry.question)}>Ask again</button>
                </div>
              )}
              {!entry.answer && !entry.error && <p className="working">Searching the filings</p>}
            </article>
          ))}
        </div>

        <form onSubmit={onSubmit}>
          <div className="composer">
            <textarea
              ref={input}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={onKeyDown}
              rows={1}
              maxLength={500}
              aria-label="Your question"
              placeholder="Ask about a company or job"
              autoFocus
            />
            <button type="submit" disabled={waiting || draft.trim().length < 3}>Ask</button>
          </div>
          <p className="note">Each question is answered on its own, so name the company, job and year every time.</p>
        </form>
      </main>
    </div>
  );
}

function AnswerView({ answer }: { answer: Answer }) {
  return (
    <>
      <p className="answer">{answer.answer}</p>
      {answer.rows.length > 0 && (
        <ResultTable columns={answer.columns} rows={answer.rows} truncated={answer.truncated} />
      )}
      {answer.sql && (
        <details>
          <summary>How this was found</summary>
          <p className="note">
            The AI wrote this database query{answer.attempts > 1 ? ` on attempt ${answer.attempts}` : ""}. It took{" "}
            {answer.seconds} seconds.
          </p>
          <pre>{answer.sql}</pre>
        </details>
      )}
    </>
  );
}
