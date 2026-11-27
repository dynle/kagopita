import {useCallback, useEffect, useRef, useState} from 'react';
import {api, errorMessage, yen} from './api';
import {Overlay} from './Overlay';
import {DemoScene, demoQuote} from './demo';
import type {Frame, Product, Quote} from './types';

type Captured = Frame & {blob: Blob};
async function canvasFrame(source: CanvasImageSource, width: number, height: number): Promise<Captured> {
  if(!width || !height) throw new Error('The camera is not ready yet.');
  const scale=Math.min(1,1280/Math.max(width,height));
  const canvas=document.createElement('canvas'); canvas.width=Math.round(width*scale); canvas.height=Math.round(height*scale);
  const context=canvas.getContext('2d'); if(!context)throw new Error('Image processing is unavailable.');
  context.drawImage(source,0,0,canvas.width,canvas.height);
  const blob=await new Promise<Blob>((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(new Error('Could not capture the frame.')),'image/jpeg',.85));
  return {blob,url:URL.createObjectURL(blob),width:canvas.width,height:canvas.height};
}

export function Basket({demo,products,configured,maxProducts=7}:{demo:boolean;products:Product[];configured:boolean;maxProducts?:number}) {
  const video=useRef<HTMLVideoElement>(null), media=useRef<MediaStream|null>(null);
  const mounted=useRef(true), generation=useRef(0), request=useRef<AbortController|null>(null), inflight=useRef(false), timer=useRef<ReturnType<typeof setTimeout>|null>(null);
  const [camera,setCamera]=useState(false), [starting,setStarting]=useState(false), [busy,setBusy]=useState(false);
  const [auto,setAuto]=useState(false), autoRef=useRef(false);
  const [frame,setFrame]=useState<Frame|null>(null), [dimensions,setDimensions]=useState({width:4,height:3});
  const [quote,setQuote]=useState<Quote|null>(null), [error,setError]=useState('');
  const [quantities,setQuantities]=useState<Record<string,string>>({});
  const missing=products.filter(p=>!p.photo_ready).length;
  const ready=configured && products.length>0 && products.length<=maxProducts && missing===0;
  const reason=!configured?'Local OpenJev is disabled. Try the demo or enter quantities manually.':!products.length?'Register products in the catalog first.':products.length>maxProducts?`OpenJev supports up to ${maxProducts} product types.`:missing?`${missing} products need reference photos.`:'';
  const stopAuto=useCallback(()=>{autoRef.current=false;setAuto(false);if(timer.current)clearTimeout(timer.current);},[]);
  const invalidate=useCallback(()=>{generation.current++;request.current?.abort();setQuote(null);setError('');},[]);
  const stopCamera=useCallback(()=>{stopAuto();invalidate();media.current?.getTracks().forEach(track=>{track.onended=null;track.stop();});media.current=null;setCamera(false);setFrame(null);if(video.current)video.current.srcObject=null;},[stopAuto,invalidate]);
  useEffect(()=>{mounted.current=true;const hidden=()=>{if(document.hidden)stopCamera();};document.addEventListener('visibilitychange',hidden);return()=>{mounted.current=false;generation.current++;autoRef.current=false;if(timer.current)clearTimeout(timer.current);request.current?.abort();media.current?.getTracks().forEach(track=>{track.onended=null;track.stop();});document.removeEventListener('visibilitychange',hidden);};},[stopCamera]);
  useEffect(()=>()=>{if(frame?.url.startsWith('blob:'))URL.revokeObjectURL(frame.url);},[frame]);
  async function startCamera() {
    setStarting(true);invalidate();setFrame(null);
    const token=++generation.current;
    try {
      if(!navigator.mediaDevices?.getUserMedia) throw new Error('Live camera access requires HTTPS or localhost.');
      const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'},width:{ideal:1280}},audio:false});
      if(!mounted.current || token!==generation.current){stream.getTracks().forEach(t=>t.stop());return;}
      media.current=stream;
      if(video.current){video.current.srcObject=stream;await video.current.play();setDimensions({width:video.current.videoWidth||4,height:video.current.videoHeight||3});}
      if(!mounted.current || token!==generation.current){stream.getTracks().forEach(t=>t.stop());return;}
      stream.getTracks().forEach(track=>{track.onended=()=>{stopCamera();setError('The camera disconnected.');};});
      setCamera(true);
    } catch(e){if(mounted.current&&token===generation.current){media.current?.getTracks().forEach(t=>t.stop());media.current=null;setCamera(false);setError(`Could not start the camera. ${errorMessage(e)}`);}}
    finally {if(mounted.current)setStarting(false);}
  }
  async function analyze(upload?: File) {
    if(inflight.current)return;
    if(demo){setQuote(demoQuote);return;}
    if(!ready)return;
    inflight.current=true;setBusy(true);invalidate();const token=generation.current;
    const controller=new AbortController();request.current=controller;
    let snapshot:Captured|undefined;
    try {
      if(upload){if(upload.size>8*1024*1024)throw new Error('Choose an image of 8 MB or less.');const bitmap=await createImageBitmap(upload);try{snapshot=await canvasFrame(bitmap,bitmap.width,bitmap.height);}finally{bitmap.close();}}
      else {if(!video.current)throw new Error('Turn on the camera first.');snapshot=await canvasFrame(video.current,video.current.videoWidth,video.current.videoHeight);}
      if(!mounted.current||token!==generation.current){URL.revokeObjectURL(snapshot.url);return;}
      setFrame(snapshot);const body=new FormData();body.append('photo',snapshot.blob,'basket.jpg');
      const result=await api<Quote>('/api/basket/recognize',{method:'POST',body,signal:controller.signal});
      if(mounted.current&&token===generation.current){setQuote(result);setQuantities(Object.fromEntries(result.items.map(i=>[i.product_id,String(i.quantity)])));}
    } catch(e){if(mounted.current&&token===generation.current){stopAuto();setQuote(null);setError(errorMessage(e));}}
    finally {inflight.current=false;if(mounted.current){setBusy(false);if(autoRef.current&&media.current&&!document.hidden)timer.current=setTimeout(()=>analyze(),3000);}}
  }
  async function manualQuote() {
    if(inflight.current)return;
    stopAuto();invalidate();setFrame(null);const token=generation.current;
    try {
      const items=products.flatMap(p=>{const text=quantities[p.id]??'0';const n=Number(text);if(text.trim()===''||!Number.isInteger(n)||n<0||n>99)throw new Error('Enter a whole quantity from 0 to 99.');return n?[{product_id:p.id,quantity:n}]:[];});
      inflight.current=true;setBusy(true);const controller=new AbortController();request.current=controller;
      const result=await api<Quote>('/api/basket/quote',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({items}),signal:controller.signal});
      if(mounted.current&&token===generation.current)setQuote(result);
    } catch(e){if(mounted.current&&token===generation.current)setError(errorMessage(e));}
    finally{inflight.current=false;if(mounted.current)setBusy(false);}
  }
  const warnings=[...(quote?.review_reasons??[]),...(quote?.localization_warnings??[])];
  const aspect=demo?4/3:frame?frame.width/frame.height:dimensions.width/dimensions.height;
  const totalLabel=demo?'Demo total':quote?.source==='manual'?'Manual total':quote?.complete_estimate===false?'Partial estimate':'Estimated total';
  return <div className="checkout-grid"><section className="camera-card" aria-label="Camera and recognition results">
    <div className="camera-heading"><span className="camera-title">Basket camera</span><span className="scene-status">{demo?'UI DEMO · simulated results':frame?'Analyzed frame':camera?'● LIVE':'Camera idle'}</span></div>
    <div className="scene" style={{aspectRatio:aspect}}>
      {demo?<DemoScene/>:<><video ref={video} className="scene-media" autoPlay muted playsInline hidden={!!frame||!camera} onLoadedMetadata={()=>{if(video.current)setDimensions({width:video.current.videoWidth||4,height:video.current.videoHeight||3});}}/>{frame&&<img className="scene-media" src={frame.url} alt="Basket frame used for recognition"/>}{!camera&&!frame&&<div className="camera-empty"><span>⌑</span><h2>Point the camera at your basket</h2><p>Turn on the camera or choose a photo.<br/>Try the demo without a model server.</p></div>}</>}
      {quote&&quote.source!=='manual'&&<Overlay detections={quote.detections??[]}/>}
      <div className="camera-total" aria-live="polite"><span>{totalLabel}</span><strong data-testid="camera-total">{busy?'…':quote?yen(quote.total_jpy):'—'}</strong></div>
      {busy&&<div className="analyzing"><span className="spinner"/>Analyzing</div>}
    </div>
    <div className="camera-controls">{demo?<button className="primary" onClick={()=>analyze()}>{quote?'Show demo again':'Show demo total'}</button>:<>
      {!camera?<button className="secondary" disabled={starting||busy} onClick={startCamera}>{starting?'Connecting…':'Start camera'}</button>:<button className="secondary" onClick={stopCamera}>Stop camera</button>}
      <button className="primary" disabled={!ready||!camera||busy} onClick={()=>{stopAuto();analyze();}}>Capture and calculate</button>
      <label className={`upload-button ${!ready||busy?'disabled':''}`}>Choose photo<input type="file" accept="image/jpeg,image/png" capture="environment" disabled={!ready||busy} onChange={e=>{const f=e.target.files?.[0];e.target.value='';stopAuto();if(f)analyze(f);}}/></label>
    </> }</div>
    {!demo&&<div className="camera-options"><label><input type="checkbox" checked={auto} disabled={!ready||!camera||(busy&&!auto)} onChange={e=>{if(e.target.checked){autoRef.current=true;setAuto(true);analyze();}else stopAuto();}}/> Continuous analysis <small>3 seconds after each response</small></label>{frame&&camera&&<button className="text-button" onClick={()=>{stopAuto();invalidate();setFrame(null);}}>Live view</button>}</div>}
    <p className="camera-help">{demo?'This demo uses an illustration with preset outlines. It runs without saving data or calling the API.':reason||'Analysis uses the captured frame and reference photos on the local OpenJev server.'}</p>
    {error&&<p role="alert" className="notice error">{error}</p>}
  </section><aside className="receipt-card"><p className="eyebrow">YOUR BASKET</p><div className="receipt-title"><h2>Basket details</h2><span>{quote?.items.reduce((sum,i)=>sum+i.quantity,0)??0} items</span></div>
    {quote?<><div className="receipt-lines">{quote.items.length?quote.items.map(i=><div className="receipt-line" key={i.product_id}><div><strong>{i.name}</strong><small>{yen(i.unit_price_jpy)} × {i.quantity}</small></div><b>{yen(i.subtotal_jpy)}</b></div>):<p className="empty-note">No products detected. Check that the basket is empty.</p>}</div><div className="receipt-total"><span>{totalLabel}</span><strong>{yen(quote.total_jpy)}</strong><small>Tax included</small></div><p className="review-note">{demo?'Sample receipt for the demo.':'Verify the products and quantities before checkout.'}</p></>:<div className="receipt-empty"><span>▤</span><p>Capture your basket<br/>to see its contents here.</p></div>}
    {warnings.length>0&&<ul className="warnings">{warnings.map((w,i)=><li key={i}>{w}</li>)}</ul>}
    {quote?.elapsed_ms!==undefined&&<p className="footnote">Analysis {(quote.elapsed_ms/1000).toFixed(1)} s · {quote.model}</p>}
    {!demo&&<details className="manual"><summary>Enter quantities manually</summary>{products.length?products.map(p=><label className="quantity-row" key={p.id}><span>{p.name}<small>{yen(p.price_jpy)}</small></span><input aria-label={`${p.name} quantity`} type="number" min="0" max="99" step="1" value={quantities[p.id]??'0'} disabled={busy} onChange={e=>{stopAuto();invalidate();setQuantities(q=>({...q,[p.id]:e.target.value}));}}/></label>):<p className="footnote">Register products in the catalog first.</p>}<button className="secondary full" disabled={busy||!products.length} onClick={manualQuote}>Calculate from quantities</button></details>}
  </aside></div>;
}
