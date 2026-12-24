import {useState} from 'react';
import type {FormEvent} from 'react';
import {api, errorMessage} from './api';
import type {AccountUser} from './types';

type UserResponse = {user: AccountUser} | {pending: true};

export function ApprovalScreen({token}: {token: string}) {
  const [state, setState] = useState<'ready' | 'busy' | 'done' | 'failed'>('ready');
  const [error, setError] = useState('');

  async function approve() {
    setState('busy');
    try {
      await api('/api/auth/approve', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({token}),
      });
      setState('done');
    } catch (cause) {
      setError(errorMessage(cause));
      setState('failed');
    }
  }

  return <main className="auth-screen">
    <section className="auth-card">
      <h1>カゴピタ</h1>
      <h2>会員登録の承認</h2>
      {state === 'done' ? <p role="status">承認しました。申請者はログインできます。</p> : <>
        <p>メールに記載の申請者にお会計と画像認識の利用を許可しますか？</p>
        {state === 'failed' && <p className="notice error" role="alert">{error}</p>}
        <button className="primary" disabled={state === 'busy'} onClick={approve}>
          {state === 'busy' ? '処理中…' : '登録を承認する'}
        </button>
      </>}
      <a href="/">カゴピタに戻る</a>
    </section>
  </main>;
}

export function LoginScreen({onSignIn, adminSignupEnabled = true}: {
  onSignIn: (user: AccountUser) => void;
  adminSignupEnabled?: boolean;
}) {
  const [pending, setPending] = useState(false);
  const [signingUp, setSigningUp] = useState(false);
  const [admin, setAdmin] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  function switchForm() {
    setPending(false);
    setSigningUp(value => !value);
    setAdmin(false);
    setError('');
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const data = new FormData(event.currentTarget);
    const login_id = String(data.get('login_id') ?? '').trim();
    const password = String(data.get('password') ?? '');
    if (signingUp && password !== data.get('confirm_password')) {
      setError('確認用パスワードが一致しません。');
      return;
    }
    setError('');
    setPending(false);
    setBusy(true);
    try {
      const body = signingUp
        ? {name: String(data.get('name') ?? ''), login_id, password, admin,
           master_password: admin ? String(data.get('master_password') ?? '') : ''}
        : {login_id, password};
      const result = await api<UserResponse>(signingUp ? '/api/auth/signup' : '/api/auth/login', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
      });
      if ('pending' in result) {
        setSigningUp(false);
        setPending(true);
      } else {
        onSignIn(result.user);
      }
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  const secure = window.isSecureContext !== false;
  return <main className="auth-screen">
    <section className="auth-card" aria-labelledby="auth-title">
      <div className="auth-brand"><span className="brand-mark" aria-hidden="true">▤</span><h1>カゴピタ</h1></div>
      <h2 id="auth-title">{signingUp ? '会員登録' : 'ログイン'}</h2>
      {pending && <p className="notice" role="status">登録を申請しました。管理者の承認後にログインできます。</p>}
      {signingUp && !adminSignupEnabled && <p>ご利用には管理者の承認が必要です。</p>}
      {!secure && <p className="notice error" role="alert">ログインにはHTTPS接続が必要です。</p>}
      <form key={signingUp ? 'signup' : 'login'} className="account-form" onSubmit={submit}>
        <fieldset disabled={busy || !secure}>
          {signingUp && <label>お名前<input name="name" autoComplete="name" maxLength={80} required /></label>}
          <label>ログインID
            <input name="login_id" autoComplete="username" autoCapitalize="none" spellCheck={false}
              minLength={3} maxLength={32} pattern="[A-Za-z0-9_.\-]{3,32}" required />
          </label>
          <label>パスワード
            <input name="password" type="password" autoComplete={signingUp ? 'new-password' : 'current-password'}
              minLength={signingUp ? 8 : undefined} maxLength={128} required />
          </label>
          {signingUp && <>
            <label>パスワード（確認）
              <input name="confirm_password" type="password" autoComplete="new-password" minLength={8} maxLength={128} required />
            </label>
            {adminSignupEnabled && <label className="admin-check">
              <input type="checkbox" checked={admin} onChange={event => setAdmin(event.target.checked)} />
              管理者として登録
            </label>}
            {admin && <label>マスターパスワード
              <input name="master_password" type="password" autoComplete="off" maxLength={128} required />
            </label>}
          </>}
          {error && <p className="notice error" role="alert">{error}</p>}
          <button className="primary" type="submit">{busy ? '処理中…' : signingUp ? '登録する' : 'ログイン'}</button>
        </fieldset>
      </form>
      <button className="secondary" type="button" disabled={busy} onClick={switchForm}>
        {signingUp ? 'ログインに戻る' : '会員登録'}
      </button>
    </section>
  </main>;
}
