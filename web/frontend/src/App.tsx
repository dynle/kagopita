import {useCallback, useEffect, useState} from 'react';
import {api, errorMessage} from './api';
import {Basket} from './Basket';
import {Catalog} from './Catalog';
import type {Product, RecognitionProvider, RecognitionStatus} from './types';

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
  const [page,setPage] = useState<'basket'|'catalog'>('basket');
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

  const provider = selectedModel ?? status?.recognition_provider ?? 'jev';
  const availability = status?.recognition_models?.[provider];
  const configured = availability?.available ?? false;
  const providerLabel = provider === 'jev' ? 'TypeSafe Jev' : 'Local OpenJev';
  const refreshStatus = () => {
    setError('');
    void refresh().catch(e => setError(errorMessage(e)));
  };
  return <><header className="topbar"><a className="brand" href="/" aria-label="Kagopita home"><span className="brand-mark">▤</span><span>Kagopita</span></a><span className="store-tag">LOCAL PROTOTYPE</span></header>
    <main><div className="page-heading"><div><h1>{page==='basket'?'Your basket at a glance':'Your store catalog'}</h1><p>{page==='basket'?'View the products in your basket and their estimated total.':'Register products and manage their details and photos.'}</p></div><span className="device-note">For desktop and mobile.</span></div>
      <nav className="tabs" aria-label="Choose a task"><button aria-pressed={page==='basket'} onClick={()=>setPage('basket')}>Check basket</button><button aria-pressed={page==='catalog'} onClick={()=>setPage('catalog')}>Product catalog <span>{products.length}</span></button></nav>
      {error&&<p className="notice error" role="alert">Server connection: {error} <button onClick={refreshStatus}>Retry</button></p>}
      {page === 'basket' ? <>
        <div className="mode-bar" role="status">
          <div><span className={`status-dot ${configured ? 'online' : ''}`}/>
            {configured ? `${providerLabel} configured` : `${providerLabel} unavailable`}
          </div>
        </div>
        <Basket products={products} configured={configured} maxProducts={availability?.max_products}
          provider={provider} providerReason={availability?.reason} onProviderChange={selectModel} refreshModels={refreshStatus}/>
      </> : <Catalog products={products} refresh={refresh}/>}
      <footer><span>Kagopita</span><span>JPY · Tax included · Review before checkout</span></footer>
    </main></>;
}
