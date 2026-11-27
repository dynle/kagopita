import {useEffect, useRef, useState} from 'react';
import {api, errorMessage, taxLabels, yen} from './api';
import type {ImportPreview, Product, ProductInput, Tax} from './types';

export function Catalog({products,refresh}:{products:Product[];refresh:()=>Promise<void>}) {
  const [editing,setEditing]=useState<Product|null>(null), [busy,setBusy]=useState(false), [message,setMessage]=useState(''), [error,setError]=useState('');
  const [photo,setPhoto]=useState<File|null>(null), [photoUrl,setPhotoUrl]=useState('');
  const [missingOnly,setMissingOnly]=useState(false), [search,setSearch]=useState('');
  const [importFile,setImportFile]=useState<File|null>(null), [preview,setPreview]=useState<ImportPreview|null>(null);
  const form=useRef<HTMLFormElement>(null);
  useEffect(()=>{if(!photo){setPhotoUrl('');return;}const url=URL.createObjectURL(photo);setPhotoUrl(url);return()=>URL.revokeObjectURL(url);},[photo]);
  function reset(){setEditing(null);setPhoto(null);form.current?.reset();}
  async function saved(text:string){await refresh();setPreview(null);setMessage(text);}
  async function submit(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault();if(busy)return;const data=new FormData(event.currentTarget);setBusy(true);setError('');setMessage('');
    try {
      if(editing){const values:ProductInput={jan_code:String(data.get('jan_code')),name:String(data.get('name')),price_jpy:Number(data.get('price_jpy')),tax_category:data.get('tax_category') as Tax,category:String(data.get('category'))};await api(`/api/products/${editing.id}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(values)});}
      else await api('/api/products',{method:'POST',body:data});
      reset();await saved('Product saved.');
    } catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function attach(product:Product,file:File) {
    if(busy)return;const body=new FormData();body.append('photo',file);setBusy(true);setError('');setMessage('');
    try{await api(`/api/products/${product.id}/photo`,{method:'PUT',body});await saved(`${product.name} photo saved.`);}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function importPreview(event:React.FormEvent) {
    event.preventDefault();if(!importFile||busy)return;setBusy(true);setError('');setMessage('');setPreview(null);
    try{const body=new FormData();body.append('file',importFile);setPreview(await api<ImportPreview>('/api/catalog/import/preview',{method:'POST',body}));}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function commit() {
    if(!preview?.token||busy)return;setBusy(true);setError('');const body=new FormData();body.append('token',preview.token);
    try{const result=await api<{counts:{new:number;update:number};backup_name:string|null}>('/api/catalog/import/commit',{method:'POST',body});reset();await saved(`Added ${result.counts.new} · Updated ${result.counts.update} products.${result.backup_name?' The previous catalog was backed up.':''}`);}
    catch(e){setPreview(null);setError(`${errorMessage(e)} Check the product list and preview again.`);}finally{setBusy(false);}
  }
  const missing=products.filter(p=>!p.photo_ready).length;
  const shown=products.filter(p=>(!missingOnly||!p.photo_ready)&&`${p.name} ${p.jan_code} ${p.category}`.toLowerCase().includes(search.toLowerCase()));
  return <><div aria-live="polite">{message&&<p className="notice success">{message}</p>}{error&&<p className="notice error" role="alert">{error}</p>}</div><div className="catalog-grid">
    <section className="card"><p className="eyebrow">PRODUCT MASTER</p><h2>{editing?'Edit product':'Register a product'}</h2><p className="muted">Add a photo and the five catalog fields.</p>
      <form ref={form} key={editing?.id??'new'} onSubmit={submit}><fieldset disabled={busy}>
        {!editing?<><label className="photo-picker">{photoUrl?<img src={photoUrl} alt="Product photo preview"/>:<span><b>イメージ名称</b><small>Take or choose a photo · JPEG or PNG, up to 8 MB</small></span>}<input name="photo" type="file" accept="image/jpeg,image/png" capture="environment" required onChange={e=>setPhoto(e.target.files?.[0]??null)}/></label></>:<p className="footnote">To update the photo, use the photo control in the product list.</p>}
        <label>商品JANコード<input name="jan_code" defaultValue={editing?.jan_code} pattern="([0-9]{8}|[0-9]{13})" maxLength={13} inputMode="numeric" required placeholder="8 or 13 digits"/></label>
        <label>商品名称<input name="name" defaultValue={editing?.name} maxLength={120} required placeholder="e.g. 牛乳 1L"/></label>
        <div className="field-grid"><label>単価 <small>Tax included · yen</small><input name="price_jpy" defaultValue={editing?.price_jpy} type="number" min="0" max="10000000" step="1" inputMode="numeric" required placeholder="198"/></label><label>税区分<select name="tax_category" defaultValue={editing?.tax_category??'standard'}>{Object.entries(taxLabels).map(([value,label])=><option value={value} key={value}>{label}</option>)}</select></label></div>
        <label>部門・カテゴリー<input name="category" defaultValue={editing?.category} maxLength={80} list="categories" placeholder="e.g. 食品 / 乳製品" required/></label><datalist id="categories"><option value="食品 / 乳製品"/><option value="飲料"/><option value="食品 / 菓子"/><option value="日用品"/></datalist>
        <button className="primary full" type="submit">{busy?'Saving…':editing?'Save changes':'Register product'}</button>{editing&&<button className="secondary full" type="button" onClick={reset}>Cancel</button>}
      </fieldset></form>
    </section>
    <section className="card"><div className="section-heading"><div><p className="eyebrow">OUR PRODUCTS</p><h2>Registered products <span className="count">{products.length}</span></h2></div><a href="/api/catalog.csv" download className="text-link">Export CSV ↗</a></div>
      <label className="search-label">Find a product<input type="search" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Name, JAN or category"/></label><label className="check-label"><input type="checkbox" checked={missingOnly} onChange={e=>setMissingOnly(e.target.checked)}/> Show products missing photos <small>{missing} products</small></label>
      <div className="product-list">{shown.length?shown.map(p=><article className="product-row" key={p.id}>{p.photo_ready?<img src={`/api/products/${p.id}/photo?v=${p.image_name}`} alt={p.name} loading="lazy"/>:<span className="photo-missing">Photo needed</span>}<div className="product-info"><strong>{p.name}</strong><small>{p.jan_code}</small><small>{p.category} · {taxLabels[p.tax_category]}</small><b>{yen(p.price_jpy)}</b>
        <details className="catalog-metadata">
          <summary>Record details</summary>
          <small>ID · {p.id}</small>
          <small>イメージ名称 · {p.image_name || 'No photo'}</small>
          <small>登録日時 · {p.created_at}</small>
        </details></div><div className="product-actions"><button disabled={busy} className="secondary compact" aria-label={`${p.name} Edit`} onClick={()=>{setEditing(p);setPhoto(null);setError('');form.current?.scrollIntoView({behavior:'smooth',block:'start'});}}>Edit</button><label className={`upload-button small ${busy?'disabled':''}`}>{p.photo_ready?'Replace photo':'Add photo'}<input aria-label={`${p.name} photo`} type="file" accept="image/jpeg,image/png" capture="environment" disabled={busy} onChange={e=>{const file=e.target.files?.[0];e.target.value='';if(file)attach(p,file);}}/></label></div></article>):<div className="empty-note">{products.length?'No products match your search.':'No products yet. Register one or import a CSV.'}</div>}</div>
    </section>
    <section className="card import-card"><p className="eyebrow">BULK IMPORT</p><h2>Import products from CSV</h2><p className="muted">Matching JANs keep their photos. Products absent from the file stay in the catalog.</p><a className="text-link" href="/api/catalog-template.csv" download>Download the five-field CSV template ↗</a><form onSubmit={importPreview}><label>Product catalog CSV<input type="file" accept=".csv,text/csv" disabled={busy} required onChange={e=>{setImportFile(e.target.files?.[0]??null);setPreview(null);}}/></label><p className="footnote">UTF-8 / CP932 · Up to 2 MB and 1,000 rows · 税区分: 標準税率 / 軽減税率 / 非課税</p><button className="secondary full" disabled={busy||!importFile}>Preview import</button></form>
      {preview&&<div className="import-preview">{preview.valid?<><p className="notice success" role="status">New {preview.counts?.new} · Updated {preview.counts?.update} · Unchanged {preview.counts?.unchanged} · Missing photos {preview.needs_photo} products</p><div className="table-scroll" tabIndex={0} role="region" aria-label="CSV changes"><table><thead><tr>{['Change','商品JANコード','商品名称','単価','税区分','部門・カテゴリー'].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{preview.rows?.map(row=><tr key={row.after.jan_code}><td>{{new:'New',update:'Updated',unchanged:'Unchanged'}[row.action]}</td>{(['jan_code','name','price_jpy','tax_category','category'] as const).map(key=><td key={key}>{row.before&&row.before[key]!==row.after[key]&&<del>{String(row.before[key])} → </del>}{key==='tax_category'?taxLabels[row.after.tax_category]:String(row.after[key])}</td>)}</tr>)}</tbody></table></div><button className="primary full" disabled={busy} onClick={commit}>Apply reviewed changes</button></>:<ul className="notice error" role="alert">{preview.errors?.map((e,i)=><li key={i}>{e.row?`${e.row}: `:''}{e.message}</li>)}</ul>}<button className="text-button" disabled={busy} onClick={()=>setPreview(null)}>Close preview</button></div>}
    </section>
  </div></>;
}
