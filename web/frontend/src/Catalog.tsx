import {useEffect, useRef, useState} from 'react';
import {api, checkPhotoSize, errorMessage, localPhotoLimit, photoRequest, serverMessage, taxLabels, yen} from './api';
import type {ImportPreview, Product, ProductInput, Tax} from './types';

export function Catalog({products, refresh, photoLimit = localPhotoLimit}: {
  products: Product[]; refresh: () => Promise<void>; photoLimit?: number;
}) {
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
      else {
        const image = data.get('photo');
        if (image instanceof Blob && photoLimit !== localPhotoLimit) checkPhotoSize(image, photoLimit);
        await api('/api/products', {method: 'POST', ...await photoRequest(data, photoLimit)});
      }
      reset();await saved('商品を保存しました。');
    } catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function attach(product:Product,file:File) {
    if(busy)return;const body=new FormData();body.append('photo',file);setBusy(true);setError('');setMessage('');
    try{if(photoLimit !== localPhotoLimit) checkPhotoSize(file, photoLimit);await api(`/api/products/${product.id}/photo`,{method:'PUT',...await photoRequest(body, photoLimit)});await saved(`${product.name}の写真を保存しました。`);}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function importPreview(event:React.FormEvent) {
    event.preventDefault();if(!importFile||busy)return;setBusy(true);setError('');setMessage('');setPreview(null);
    try{const body=new FormData();body.append('file',importFile);setPreview(await api<ImportPreview>('/api/catalog/import/preview',{method:'POST',body}));}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function commit() {
    if(!preview?.token||busy)return;setBusy(true);setError('');const body=new FormData();body.append('token',preview.token);
    try{const result=await api<{counts:{new:number;update:number};backup_name:string|null}>('/api/catalog/import/commit',{method:'POST',body});reset();await saved(`追加 ${result.counts.new}件・更新 ${result.counts.update}件${result.backup_name?'（バックアップ済み）':''}`);}
    catch(e){setPreview(null);setError(`${errorMessage(e)} 商品一覧を確認し、再度プレビューしてください。`);}finally{setBusy(false);}
  }
  const missing=products.filter(p=>!p.photo_ready).length;
  const shown=products.filter(p=>(!missingOnly||!p.photo_ready)&&`${p.name} ${p.jan_code} ${p.category}`.toLowerCase().includes(search.toLowerCase()));
  return <><div aria-live="polite">{message&&<p className="notice success">{message}</p>}{error&&<p className="notice error" role="alert">{error}</p>}</div><div className="catalog-grid">
    <section className="card"><h2>{editing?'商品編集':'商品登録'}</h2>
      <form ref={form} key={editing?.id??'new'} onSubmit={submit}><fieldset disabled={busy}>
        {!editing?<><label className="photo-picker">{photoUrl?<img src={photoUrl} alt="商品写真のプレビュー"/>:<span><b>イメージ名称</b><small>撮影・写真選択（JPEG／PNG、{photoLimit / (1024 * 1024)} MBまで）</small></span>}<input name="photo" type="file" accept="image/jpeg,image/png" capture="environment" required onChange={e=>setPhoto(e.target.files?.[0]??null)}/></label></>:<p className="footnote">写真は商品一覧から変更できます。</p>}
        <label>商品JANコード<input name="jan_code" defaultValue={editing?.jan_code} pattern="([0-9]{8}|[0-9]{13})" maxLength={13} inputMode="numeric" required placeholder="8桁または13桁"/></label>
        <label>商品名称<input name="name" defaultValue={editing?.name} maxLength={120} required placeholder="例：牛乳 1L"/></label>
        <div className="field-grid"><label>単価 <small>税込・円</small><input name="price_jpy" defaultValue={editing?.price_jpy} type="number" min="0" max="10000000" step="1" inputMode="numeric" required placeholder="198"/></label><label>税区分<select name="tax_category" defaultValue={editing?.tax_category??'standard'}>{Object.entries(taxLabels).map(([value,label])=><option value={value} key={value}>{label}</option>)}</select></label></div>
        <label>部門・カテゴリー<input name="category" defaultValue={editing?.category} maxLength={80} list="categories" placeholder="例：食品 / 乳製品" required/></label><datalist id="categories"><option value="食品 / 乳製品"/><option value="飲料"/><option value="食品 / 菓子"/><option value="日用品"/></datalist>
        <button className="primary full" type="submit">{busy?'保存中…':editing?'変更を保存':'登録'}</button>{editing&&<button className="secondary full" type="button" onClick={reset}>キャンセル</button>}
      </fieldset></form>
    </section>
    <section className="card"><div className="section-heading"><div><h2>商品一覧 <span className="count">{products.length}</span></h2></div><a href="/api/catalog.csv" download className="text-link">CSV出力 ↗</a></div>
      <label className="search-label">商品検索<input type="search" value={search} onChange={e=>setSearch(e.target.value)} placeholder="商品名・JAN・分類"/></label><label className="check-label"><input type="checkbox" checked={missingOnly} onChange={e=>setMissingOnly(e.target.checked)}/> 写真未登録のみ <small>{missing}件</small></label>
      <div className="product-list">{shown.length?shown.map(p=><article className="product-row" key={p.id}>{p.photo_ready?<img src={`/api/products/${p.id}/photo?v=${p.image_name}`} alt={p.name} loading="lazy"/>:<span className="photo-missing">写真未登録</span>}<div className="product-info"><strong>{p.name}</strong><small>{p.jan_code}</small><small>{p.category} · {taxLabels[p.tax_category]}</small><b>{yen(p.price_jpy)}</b>
        <details className="catalog-metadata">
          <summary>詳細</summary>
          <small>ID · {p.id}</small>
          <small>イメージ名称 · {p.image_name || 'なし'}</small>
          <small>登録日時 · {p.created_at}</small>
        </details></div><div className="product-actions"><button disabled={busy} className="secondary compact" aria-label={`${p.name}を編集`} onClick={()=>{setEditing(p);setPhoto(null);setError('');form.current?.scrollIntoView({behavior:'smooth',block:'start'});}}>編集</button><label className={`upload-button small ${busy?'disabled':''}`}>{p.photo_ready?'写真変更':'写真追加'}<input aria-label={`${p.name}の写真`} type="file" accept="image/jpeg,image/png" capture="environment" disabled={busy} onChange={e=>{const file=e.target.files?.[0];e.target.value='';if(file)attach(p,file);}}/></label></div></article>):<div className="empty-note">{products.length?'該当する商品がありません。':'商品がありません。登録またはCSV取込ができます。'}</div>}</div>
    </section>
    <section className="card import-card"><h2>CSV取込</h2><p className="muted">同じJANは写真を保持。CSVにない商品は残ります。</p><a className="text-link" href="/api/catalog-template.csv" download>CSVひな形 ↗</a><form onSubmit={importPreview}><label>商品CSV<input type="file" accept=".csv,text/csv" disabled={busy} required onChange={e=>{setImportFile(e.target.files?.[0]??null);setPreview(null);}}/></label><p className="footnote">UTF-8／CP932・2 MB／1,000行まで</p><button className="secondary full" disabled={busy||!importFile}>プレビュー</button></form>
      {preview&&<div className="import-preview">{preview.valid?<><p className="notice success" role="status">追加 {preview.counts?.new}件・更新 {preview.counts?.update}件・変更なし {preview.counts?.unchanged}件・写真未登録 {preview.needs_photo}件</p><div className="table-scroll" tabIndex={0} role="region" aria-label="CSV変更内容"><table><thead><tr>{['変更','商品JANコード','商品名称','単価','税区分','部門・カテゴリー'].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{preview.rows?.map(row=><tr key={row.after.jan_code}><td>{{new:'追加',update:'更新',unchanged:'変更なし'}[row.action]}</td>{(['jan_code','name','price_jpy','tax_category','category'] as const).map(key=><td key={key}>{row.before&&row.before[key]!==row.after[key]&&<del>{String(row.before[key])} → </del>}{key==='tax_category'?taxLabels[row.after.tax_category]:String(row.after[key])}</td>)}</tr>)}</tbody></table></div><button className="primary full" disabled={busy} onClick={commit}>取り込む</button></>:<ul className="notice error" role="alert">{preview.errors?.map((e,i)=><li key={i}>{e.row?`${e.row}行目：`:''}{serverMessage(e.message, 'CSVの内容を確認してください。')}</li>)}</ul>}<button className="text-button" disabled={busy} onClick={()=>setPreview(null)}>閉じる</button></div>}
    </section>
  </div></>;
}
