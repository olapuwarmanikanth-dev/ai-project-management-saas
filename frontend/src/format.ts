/** Display helpers shared by the pages. */

export function when(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString() : "—";
}

export function day(iso: string | null): string {
  if (!iso) return "—";
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString();
}

export function bytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export const label = (s: string) => s.replaceAll("_", " ");
