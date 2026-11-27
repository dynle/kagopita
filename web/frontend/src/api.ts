export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(path, options);
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : `Request failed (${response.status}). Check the input and server status.`);
  return body as T;
}
export const yen = (value: number) => new Intl.NumberFormat('ja-JP', {style: 'currency', currency: 'JPY'}).format(value);
export const taxLabels = {standard: '標準税率', reduced: '軽減税率', exempt: '非課税'};
export const errorMessage = (error: unknown) => error instanceof Error ? error.message : 'Request failed.';
