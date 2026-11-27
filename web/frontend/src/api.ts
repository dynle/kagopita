import {serverMessage} from './messages';

export const sessionExpiredEvent = 'kagopita:session-expired';
export {serverMessage} from './messages';

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(path, options);
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && path !== '/api/auth/login') {
      window.dispatchEvent(new Event(sessionExpiredEvent));
    }
    const fallback = response.status === 422 ? '入力内容を確認してください。' : `処理に失敗しました（HTTP ${response.status}）。`;
    throw new Error(serverMessage(body?.detail, fallback));
  }
  return body as T;
}
export const yen = (value: number) => new Intl.NumberFormat('ja-JP', {style: 'currency', currency: 'JPY'}).format(value);
export const taxLabels = {standard: '標準税率', reduced: '軽減税率', exempt: '非課税'};
export function errorMessage(error: unknown): string {
  if (error instanceof Error) {
    if (error.name === 'NotAllowedError' || error.name === 'SecurityError') return 'カメラの利用を許可してください。';
    if (error.name === 'NotFoundError') return 'カメラが見つかりません。';
    if (error.name === 'NotReadableError') return 'カメラが使用中か、接続できません。';
    if (/[ぁ-んァ-ン一-龯]/.test(error.message)) return error.message;
    if (error instanceof TypeError) return '接続または画像処理に失敗しました。';
  }
  return '処理に失敗しました。';
}
