import {useCallback, useEffect, useState} from 'react';
import {api, errorMessage} from './api';
import {Basket} from './Basket';
import {Catalog} from './Catalog';
import type {Product} from './types';

export function App() {
  const [page,setPage] = useState<'basket'|'catalog'>('basket');
  const [demo,setDemo] = useState(false);
  const [products,setProducts] = useState<Product[]>([]);
  const [configured,setConfigured] = useState(false);
  const [maxProducts,setMaxProducts] = useState<number>();
  const [error,setError] = useState('');
  const refresh = useCallback(async () => {const [status,list]=await Promise.all([api<{recognition_configured:boolean;recognition_max_products:number}>('/api/status'),api<Product[]>('/api/products')]);setConfigured(status.recognition_configured);setMaxProducts(status.recognition_max_products);setProducts(list);},[]);
  useEffect(()=>{let active=true; Promise.all([api<{recognition_configured:boolean;recognition_max_products:number}>('/api/status'),api<Product[]>('/api/products')]).then(([status,list])=>{if(active){setConfigured(status.recognition_configured);setMaxProducts(status.recognition_max_products);setProducts(list);}}).catch(e=>{if(active)setError(errorMessage(e));});return()=>{active=false;};},[]);
  return <><header className="topbar"><a className="brand" href="/" aria-label="Kagopita home"><span className="brand-mark">▤</span><span>Kagopita</span></a><span className="store-tag">LOCAL PROTOTYPE</span></header>
    <main><div className="page-heading"><div><p className="eyebrow">A LITTLE LESS WAITING</p><h1>{page==='basket'?'Your basket at a glance':'Your store catalog'}</h1><p>{page==='basket'?'View the products in your basket and their estimated total.':'Register products and manage their details and photos.'}</p></div><span className="device-note">For desktop and mobile.</span></div>
      <nav className="tabs" aria-label="Choose a task"><button aria-pressed={page==='basket'} onClick={()=>setPage('basket')}>Check basket</button><button aria-pressed={page==='catalog'} onClick={()=>setPage('catalog')}>Product catalog <span>{products.length}</span></button></nav>
      {error&&<p className="notice error" role="alert">Server connection: {error} <button onClick={()=>{setError('');refresh().catch(e=>setError(errorMessage(e)));}}>Retry</button></p>}
      {page==='basket'?<><div className="mode-bar"><div><span className={`status-dot ${configured?'online':''}`}/>{demo?'Demo · simulated results':configured?'Local OpenJev configured':'Try the demo without an OpenJev server'}</div><button className={demo?'primary compact':'secondary compact'} onClick={()=>setDemo(v=>!v)}>{demo?'Return to camera':'Try the demo →'}</button></div><Basket key={demo?'demo':'live'} demo={demo} products={products} configured={configured} maxProducts={maxProducts}/></>:<Catalog products={products} refresh={refresh}/>}
      <footer><span>Kagopita</span><span>JPY · Tax included · Review before checkout</span></footer>
    </main></>;
}
