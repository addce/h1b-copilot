export type Cell = string | number | boolean | null;

// Same shape as the Answer model in api/main.py.
export interface Answer {
  answer: string;
  sql: string;
  columns: string[];
  rows: Cell[][];
  truncated: boolean;
  attempts: number;
  seconds: number;
}

export async function ask(question: string): Promise<Answer> {
  let response: Response;
  try {
    response = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
  } catch {
    throw new Error("The server is not reachable. Check your connection and ask again.");
  }
  if (response.ok) return response.json();
  // FastAPI sends { detail: "text" } for our own errors and a list for invalid input.
  const detail = await response.json().then((body) => body.detail, () => null);
  throw new Error(typeof detail === "string" ? detail : "That question could not be sent. Use 3 to 500 characters.");
}
