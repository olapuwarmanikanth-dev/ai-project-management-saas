import { type FormEvent, useState } from "react";
import { del, post } from "../api/client";
import { useLabels } from "../hooks/useOrgData";
import { Loading } from "./States";

export function LabelManager({ canWrite }: { canWrite: boolean }) {
  const labels = useLabels();
  const [name, setName] = useState("");
  const [color, setColor] = useState("#6b7280");
  const [error, setError] = useState<string | null>(null);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      labels.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <section className="card" aria-labelledby="labels-h">
      <h2 id="labels-h">Labels</h2>
      {!labels.data ? (
        <Loading />
      ) : (
        <ul className="plain">
          {labels.data.map((l) => (
            <li key={l.id}>
              <span className="chip" style={{ borderColor: l.color }}>
                <span className="dot" style={{ background: l.color }} aria-hidden="true" />
                {l.name}
              </span>
              {canWrite && (
                <button
                  type="button"
                  className="btn btn-ghost small"
                  aria-label={`Delete label ${l.name}`}
                  onClick={() =>
                    window.confirm(`Delete the label "${l.name}"? It is removed from every task.`) &&
                    void act(() => del(`/api/v1/labels/${l.id}`))
                  }
                >
                  Delete
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {canWrite && (
        <form
          className="filters"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void act(async () => {
              await post("/api/v1/labels", { name, color });
              setName("");
            });
          }}
        >
          <label htmlFor="label-name" className="grow">
            New label
            <input id="label-name" required maxLength={50} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label htmlFor="label-color">
            Colour
            <input id="label-color" type="color" value={color} onChange={(e) => setColor(e.target.value)} />
          </label>
          <button className="btn align-end" type="submit">
            Add label
          </button>
        </form>
      )}
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
