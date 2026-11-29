import {useState} from 'react';
import type {FormEvent} from 'react';
import {api, errorMessage} from './api';
import type {AccountUser} from './types';

export function AccountPage({user, onLogout, adminSignupEnabled = true}: {
  user: AccountUser; onLogout: () => void; adminSignupEnabled?: boolean;
}) {
  const [showMasterForm, setShowMasterForm] = useState(false);
  const [operation, setOperation] = useState<'master' | 'logout' | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  async function changeMaster(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (operation) return;
    const data = new FormData(event.currentTarget);
    setOperation('master');
    setError('');
    setNotice('');
    try {
      await api('/api/auth/master-password', {
        method: 'PUT', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({current_password: data.get('current_password'), new_password: data.get('new_password')}),
      });
      setShowMasterForm(false);
      setNotice('マスターパスワードを変更しました。');
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setOperation(null);
    }
  }

  async function logout() {
    if (operation) return;
    setOperation('logout');
    setError('');
    setNotice('');
    try {
      await api('/api/auth/logout', {method: 'POST'});
      onLogout();
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setOperation(null);
    }
  }

  function toggleMasterForm() {
    setShowMasterForm(visible => !visible);
    setError('');
    setNotice('');
  }

  return <main className="account-page">
    <h1>会員情報</h1>
    <section className="card account-card" aria-label="会員プロフィール">
      <dl>
        <div><dt>お名前</dt><dd>{user.name}</dd></div>
        <div><dt>ログインID</dt><dd>{user.login_id}</dd></div>
        <div><dt>保有ポイント</dt><dd>{user.points.toLocaleString('ja-JP')} pt</dd></div>
        {user.role === 'admin' && <div><dt>権限</dt><dd>管理者</dd></div>}
      </dl>
      {adminSignupEnabled && user.role === 'admin' && <button type="button" className="secondary master-toggle"
        aria-expanded={showMasterForm} aria-controls={showMasterForm ? 'master-password-form' : undefined}
        disabled={operation !== null} onClick={toggleMasterForm}>
        {showMasterForm ? 'キャンセル' : 'マスターパスワード変更'}
      </button>}
      {adminSignupEnabled && user.role === 'admin' && showMasterForm && (
        <form id="master-password-form" className="account-form master-form" onSubmit={changeMaster}>
          <fieldset disabled={operation !== null}>
            <label>現在のパスワード
              <input type="password" name="current_password" autoComplete="off" maxLength={128} required />
            </label>
            <label>新しいパスワード（8文字以上）
              <input type="password" name="new_password" autoComplete="new-password" minLength={8} maxLength={128} required />
            </label>
            <button type="submit" className="secondary">{operation === 'master' ? '変更中…' : '変更する'}</button>
          </fieldset>
        </form>
      )}
      {notice && <p className="notice success" role="status">{notice}</p>}
      {error && <p className="notice error" role="alert">{error}</p>}
      <button className="logout-button" type="button" disabled={operation !== null} onClick={() => void logout()}>
        {operation === 'logout' ? 'ログアウト中…' : 'ログアウト'}
      </button>
    </section>
  </main>;
}
