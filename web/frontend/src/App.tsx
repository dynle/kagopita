import {useCallback, useEffect, useState} from 'react';
import {LoginScreen} from './Account';
import {AccountPage} from './AccountPage';
import {api, errorMessage, localPhotoLimit, sessionExpiredEvent} from './api';
import {Basket} from './Basket';
import {Catalog} from './Catalog';
import type {AccountUser, Product, RecognitionProvider, RecognitionStatus} from './types';

const modelPreferenceKey = 'kagopita.recognition-provider';

function storedModel(): RecognitionProvider | null {
  try {
    const model = window.localStorage.getItem(modelPreferenceKey);
    return model === 'jev' || model === 'openjev' ? model : null;
  } catch {
    return null;
  }
}

export function App() {
  const [user, setUser] = useState<AccountUser | null>();
  const [error, setError] = useState('');
  const [settings, setSettings] = useState({adminSignupEnabled: true, photoLimit: localPhotoLimit});
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const expire = () => setUser(null);
    window.addEventListener(sessionExpiredEvent, expire);
    api<{user: AccountUser | null; admin_signup_enabled?: boolean; photo_max_bytes?: number}>('/api/auth/session', {signal: controller.signal})
      .then(result => {
        if (controller.signal.aborted) return;
        setSettings({adminSignupEnabled: result.admin_signup_enabled ?? true,
                     photoLimit: result.photo_max_bytes ?? localPhotoLimit});
        setUser(result.user);
      })
      .catch(cause => { if (!controller.signal.aborted) setError(errorMessage(cause)); });
    return () => {
      controller.abort();
      window.removeEventListener(sessionExpiredEvent, expire);
    };
  }, [attempt]);

  if (user === undefined) {
    return <main className="auth-screen"><div className="auth-card">
      <div className="auth-brand"><span className="brand-mark" aria-hidden="true">▤</span><h1>カゴピタ</h1></div>
      {error
        ? <><p role="alert">{error}</p><button className="secondary" onClick={() => {setError('');setAttempt(value => value + 1);}}>再試行</button></>
        : <p role="status">読み込み中…</p>}
    </div></main>;
  }
  if (user === null) return <LoginScreen onSignIn={setUser} adminSignupEnabled={settings.adminSignupEnabled} />;
  return <Checkout key={user.user_id} user={user} {...settings} onLogout={() => setUser(null)} />;
}

function Checkout({user, adminSignupEnabled, photoLimit, onLogout}: {
  user: AccountUser; adminSignupEnabled: boolean; photoLimit: number; onLogout: () => void;
}) {
  const [page,setPage] = useState<'basket'|'catalog'>('basket');
  const [accountOpen, setAccountOpen] = useState(false);
  const [products,setProducts] = useState<Product[]>([]);
  const [selectedModel,setSelectedModel] = useState(storedModel);
  const [status,setStatus] = useState<RecognitionStatus>();
  const [error,setError] = useState('');
  const load = useCallback(() => Promise.all([
    api<RecognitionStatus>('/api/status'), api<Product[]>('/api/products'),
  ]), []);
  const refresh = useCallback(async () => {
    const [nextStatus, list] = await load();
    setStatus(nextStatus);
    setProducts(list);
  }, [load]);
  useEffect(() => {
    let active = true;
    load().then(([nextStatus, list]) => {
      if (active) { setStatus(nextStatus); setProducts(list); }
    }).catch(e => { if (active) setError(errorMessage(e)); });
    return () => { active = false; };
  }, [load]);
  function selectModel(model: RecognitionProvider) {
    setSelectedModel(model);
    try {
      window.localStorage.setItem(modelPreferenceKey, model);
    } catch {
      // The selection still works for this page if device storage is disabled.
    }
  }

  const isAdmin = user.role === 'admin';
  const disabledProvider = status?.recognition_models?.openjev?.disabled ? 'openjev' : undefined;
  const preferredProvider = selectedModel ?? status?.recognition_provider ?? 'jev';
  const provider = preferredProvider === disabledProvider ? 'jev' : preferredProvider;
  const availability = status?.recognition_models?.[provider];
  const configured = availability?.available ?? false;
  const providerLabel = provider === 'jev' ? 'TypeSafe Jev' : 'Local OpenJev';
  const refreshStatus = () => {
    setError('');
    void refresh().catch(e => setError(errorMessage(e)));
  };
  function showAccount(open: boolean) {
    setAccountOpen(open);
    window.scrollTo({top: 0});
  }

  return <>
    <header className="topbar">
      <a className="brand" href="/" aria-label="カゴピタ ホーム"><span className="brand-mark">▤</span><span>カゴピタ</span></a>
      <button type="button" className="account-nav-button"
        aria-label={accountOpen ? '前の画面に戻る' : '会員情報を開く'}
        onClick={() => showAccount(!accountOpen)}>
        <svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none"
          stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
          {accountOpen ? <path d="M19 12H5m7-7-7 7 7 7"/>
            : <><circle cx="12" cy="8" r="3.5"/><path d="M5 20v-1a7 7 0 0 1 14 0v1"/></>}
        </svg>
      </button>
    </header>
    {accountOpen ? <AccountPage user={user} adminSignupEnabled={adminSignupEnabled} onLogout={onLogout}/> :
    <main><div className="page-heading"><div><h1>{page==='basket'?'お会計':'商品マスター'}</h1></div></div>
      {isAdmin && <nav className="tabs" aria-label="画面切替"><button aria-pressed={page==='basket'} onClick={()=>setPage('basket')}>お会計</button><button aria-pressed={page==='catalog'} onClick={()=>setPage('catalog')}>商品マスター <span>{products.length}</span></button></nav>}
      {error&&<p className="notice error" role="alert">{error} <button onClick={refreshStatus}>再試行</button></p>}
      {(!isAdmin || page === 'basket') ? <>
        <div className="mode-bar" role="status">
          <div><span className={`status-dot ${configured ? 'online' : ''}`}/>
            {configured ? `${providerLabel} · 利用可` : `${providerLabel} · 利用不可`}
          </div>
        </div>
        <Basket products={products} configured={configured} maxProducts={availability?.max_products}
          provider={provider} disabledProvider={disabledProvider} photoLimit={photoLimit} providerReason={availability?.reason} onProviderChange={selectModel} refreshModels={refreshStatus}/>
      </> : <Catalog products={products} refresh={refresh} photoLimit={photoLimit}/>}
      <footer><span>カゴピタ</span><span>税込・会計前に確認</span></footer>
    </main>}
  </>;
}
