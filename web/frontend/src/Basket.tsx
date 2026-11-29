import {useCallback, useEffect, useLayoutEffect, useRef, useState} from 'react';
import type {KeyboardEvent} from 'react';
import {api, checkPhotoSize, errorMessage, localPhotoLimit, photoRequest, serverMessage, yen} from './api';
import {Overlay} from './Overlay';
import type {Frame, Product, Quote, RecognitionProvider} from './types';

type Captured = Frame & {blob: Blob};
async function canvasFrame(source: CanvasImageSource, width: number, height: number): Promise<Captured> {
  if(!width || !height) throw new Error('カメラの準備中です。');
  const scale=Math.min(1,1280/Math.max(width,height));
  const canvas=document.createElement('canvas'); canvas.width=Math.round(width*scale); canvas.height=Math.round(height*scale);
  const context=canvas.getContext('2d'); if(!context)throw new Error('画像を処理できません。');
  context.drawImage(source,0,0,canvas.width,canvas.height);
  const blob=await new Promise<Blob>((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(new Error('撮影できませんでした。')),'image/jpeg',.85));
  return {blob,url:URL.createObjectURL(blob),width:canvas.width,height:canvas.height};
}

type BasketProps = {
  products: Product[];
  configured: boolean;
  maxProducts?: number;
  provider?: RecognitionProvider;
  providerReason?: string | null;
  disabledProvider?: RecognitionProvider;
  photoLimit?: number;
  onProviderChange?: (provider: RecognitionProvider) => void;
  refreshModels?: () => void;
};

const providerLabels: Record<RecognitionProvider, string> = {
  jev: 'TypeSafe Jev',
  openjev: 'Local OpenJev',
};

export function Basket({
  products, configured, maxProducts = 7, provider = 'openjev',
  providerReason, disabledProvider, photoLimit = localPhotoLimit, onProviderChange, refreshModels,
}: BasketProps) {
  const video=useRef<HTMLVideoElement>(null), media=useRef<MediaStream|null>(null);
  const mounted=useRef(true), generation=useRef(0), request=useRef<AbortController|null>(null), inflight=useRef(false), timer=useRef<ReturnType<typeof setTimeout>|null>(null);
  const sceneRef = useRef<HTMLDivElement>(null);
  const minimizeRef = useRef<HTMLButtonElement>(null);
  const [fullScreen, setFullScreen] = useState(false);
  const [camera,setCamera]=useState(false), [starting,setStarting]=useState(false), [busy,setBusy]=useState(false);
  const [auto,setAuto]=useState(false), autoRef=useRef(false);
  const [frame,setFrame]=useState<Frame|null>(null), [dimensions,setDimensions]=useState({width:4,height:3});
  const [quote,setQuote]=useState<Quote|null>(null), [error,setError]=useState('');
  const [quantities,setQuantities]=useState<Record<string,string>>({});
  const cameraUnavailable = !window.isSecureContext
    ? 'カメラにはHTTPS接続が必要です。写真は選べます。'
    : typeof navigator.mediaDevices?.getUserMedia !== 'function'
      ? 'このブラウザーではカメラを使えません。写真を選んでください。'
      : '';
  const missing=products.filter(p=>!p.photo_ready).length;
  const ready=configured && products.length>0 && products.length<=maxProducts && missing===0;
  const providerLabel=providerLabels[provider];
  const reason=!configured?(serverMessage(providerReason, `${providerLabel}は利用できません。モデルを切り替えるか、数量を入力してください。`)):!products.length?'商品を登録してください。':products.length>maxProducts?`${providerLabel}は最大${maxProducts}種類までです。`:missing?`写真未登録：${missing}件`:'';
  const stopAuto=useCallback(()=>{autoRef.current=false;setAuto(false);if(timer.current)clearTimeout(timer.current);},[]);
  const invalidate=useCallback(()=>{generation.current++;request.current?.abort();setQuote(null);setError('');},[]);
  const stopCamera=useCallback(()=>{stopAuto();invalidate();media.current?.getTracks().forEach(track=>{track.onended=null;track.stop();});media.current=null;setCamera(false);setFullScreen(false);setFrame(null);if(video.current)video.current.srcObject=null;},[stopAuto,invalidate]);
  useEffect(()=>{mounted.current=true;const hidden=()=>{if(document.hidden)stopCamera();};document.addEventListener('visibilitychange',hidden);return()=>{mounted.current=false;generation.current++;autoRef.current=false;if(timer.current)clearTimeout(timer.current);request.current?.abort();media.current?.getTracks().forEach(track=>{track.onended=null;track.stop();});document.removeEventListener('visibilitychange',hidden);};},[stopCamera]);
  useEffect(()=>()=>{if(frame?.url.startsWith('blob:'))URL.revokeObjectURL(frame.url);},[frame]);
  useLayoutEffect(() => {
    if (!fullScreen) return;
    const root = document.documentElement;
    const previousOverflow = root.style.overflow;
    root.style.overflow = 'hidden';
    minimizeRef.current?.focus({preventScroll: true});
    return () => {
      root.style.overflow = previousOverflow;
      sceneRef.current?.focus({preventScroll: true});
    };
  }, [fullScreen]);

  function openFullScreen() {
    stopAuto();
    setFullScreen(true);
  }

  function handleFullScreenKeys(event: KeyboardEvent<HTMLDivElement>) {
    if (!fullScreen) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      setFullScreen(false);
      return;
    }
    if (event.key !== 'Tab') return;
    const buttons = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('button:not(:disabled)'));
    const first = buttons[0];
    const last = buttons[buttons.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  }

  function rememberVideoDimensions(element: HTMLVideoElement) {
    const {videoWidth: width, videoHeight: height} = element;
    if (!width || !height || !media.current || element.srcObject !== media.current) return;
    setDimensions(previous => previous.width === width && previous.height === height ? previous : {width, height});
  }

  function resetCapture() {
    stopAuto();
    invalidate();
    setFrame(null);
  }

  async function startCamera() {
    if (cameraUnavailable || starting) return;
    setStarting(true);
    invalidate();
    setFrame(null);
    openFullScreen();
    const token = generation.current;
    try {
      const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'},width:{ideal:1280}},audio:false});
      if(!mounted.current || token!==generation.current){stream.getTracks().forEach(t=>t.stop());return;}
      media.current=stream;
      const element = video.current;
      if (element) {
        element.srcObject = stream;
        await element.play();
      }
      if(!mounted.current || token!==generation.current){stream.getTracks().forEach(t=>t.stop());return;}
      if (element) rememberVideoDimensions(element);
      stream.getTracks().forEach(track=>{track.onended=()=>{stopCamera();setError('カメラの接続が切れました。');};});
      setCamera(true);
    } catch (error) {
      if (mounted.current && token === generation.current) {
        stopCamera();
        setError(`カメラを起動できません。${errorMessage(error)}`);
      }
    }
    finally {if(mounted.current)setStarting(false);}
  }
  async function analyze(upload?: File) {
    if(inflight.current)return;
    if(!ready)return;
    inflight.current=true;setBusy(true);invalidate();const token=generation.current;
    const controller=new AbortController();request.current=controller;
    let snapshot:Captured|undefined;
    try {
      if(upload){checkPhotoSize(upload, photoLimit);const bitmap=await createImageBitmap(upload);try{snapshot=await canvasFrame(bitmap,bitmap.width,bitmap.height);}finally{bitmap.close();}}
      else {if(!video.current)throw new Error('カメラを起動してください。');snapshot=await canvasFrame(video.current,video.current.videoWidth,video.current.videoHeight);}
      if(!mounted.current||token!==generation.current){URL.revokeObjectURL(snapshot.url);return;}
      setFrame(snapshot);
      setFullScreen(false);
      const body=new FormData();body.append('photo',snapshot.blob,'basket.jpg');body.append('provider',provider);
      const result=await api<Quote>('/api/basket/recognize',{method:'POST',...await photoRequest(body, photoLimit),signal:controller.signal});
      if (mounted.current && token === generation.current) {
        setQuote(result);
        setQuantities(Object.fromEntries(result.items.map(i => [i.product_id, String(i.quantity)])));
        if (result.recognition_limit) {
          stopAuto();
          setError(serverMessage(result.recognition_limit, '本日の認識上限に達しました。'));
        }
      }
    } catch(e){if(mounted.current&&token===generation.current){stopAuto();setQuote(null);setError(errorMessage(e));}}
    finally {inflight.current=false;if(mounted.current){setBusy(false);if(autoRef.current&&media.current&&!document.hidden)timer.current=setTimeout(()=>analyze(),3000);}}
  }
  async function manualQuote() {
    if(inflight.current)return;
    stopAuto();invalidate();setFrame(null);const token=generation.current;
    try {
      const items=products.flatMap(p=>{const text=quantities[p.id]??'0';const n=Number(text);if(text.trim()===''||!Number.isInteger(n)||n<0||n>99)throw new Error('数量は0〜99の整数で入力してください。');return n?[{product_id:p.id,quantity:n}]:[];});
      inflight.current=true;setBusy(true);const controller=new AbortController();request.current=controller;
      const result=await api<Quote>('/api/basket/quote',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({items}),signal:controller.signal});
      if(mounted.current&&token===generation.current)setQuote(result);
    } catch(e){if(mounted.current&&token===generation.current)setError(errorMessage(e));}
    finally{inflight.current=false;if(mounted.current)setBusy(false);}
  }
  function changeProvider(next: RecognitionProvider) {
    if (next === provider || inflight.current || starting) return;
    stopAuto();
    invalidate();
    setFrame(null);
    setQuantities({});
    onProviderChange?.(next);
  }

  const warnings = [
    ...(quote?.review_reasons ?? []).map(message => serverMessage(message, '認識結果を確認してください。')),
    ...(quote?.localization_warnings ?? []).map(message => serverMessage(message, '商品の位置を確認できません。')),
  ];
  const aspect=frame?frame.width/frame.height:dimensions.width/dimensions.height;
  const totalLabel=quote?.source==='manual'?'手入力の合計':quote?.complete_estimate===false?'一部未確認':'合計（概算）';
  return <div className="checkout-grid"><section className="camera-card" aria-label="カメラと認識結果">
    {onProviderChange && <div className="model-picker">
      <fieldset disabled={busy || starting}>
        <legend>認識モデル</legend>
        <div className="model-options">
          {(Object.keys(providerLabels) as RecognitionProvider[]).map(model => (
            <label key={model}>
              <input type="radio" name="recognition-model" checked={model === provider} disabled={model === disabledProvider}
                onChange={() => changeProvider(model)} />
              <span>{providerLabels[model]}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <p className="camera-help">{provider === 'jev'
        ? '写真をTypeSafeに送信・API利用料あり'
        : 'ローカル処理・API利用料なし'}</p>
      {!configured && refreshModels && <button type="button" className="text-button" onClick={refreshModels}>状態を更新</button>}
    </div>}
    <div className="camera-heading"><span className="camera-title">カメラ</span><span className="scene-status">{frame?'撮影結果':camera?'● ライブ':'待機中'}</span></div>
    <div className="camera-viewport" style={{aspectRatio:aspect}}>
      <div ref={sceneRef} tabIndex={-1}
        className={`scene${camera ? ' scene-with-shutter' : ''}${fullScreen ? ' scene-fullscreen' : ''}`}
        style={{aspectRatio:aspect}} role={fullScreen ? 'dialog' : undefined}
        aria-modal={fullScreen || undefined} aria-label="カメラプレビュー" onKeyDown={handleFullScreenKeys}>
        {fullScreen && (
          <button ref={minimizeRef} type="button" className="camera-minimize"
            aria-label="カメラを縮小" onClick={() => setFullScreen(false)}>
            <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none"
              stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M4 4l6 6m0-5v5H5m15 10l-6-6m0 5v-5h5"/>
            </svg>
          </button>
        )}
        <video ref={video} className={`scene-media${camera ? '' : ' camera-inactive'}`} autoPlay muted playsInline
          aria-hidden="true" onLoadedMetadata={event => rememberVideoDimensions(event.currentTarget)}
          onResize={event => rememberVideoDimensions(event.currentTarget)}/>
        {frame && <img className="scene-media" src={frame.url} alt="撮影画像"/>}
        {!fullScreen&&!camera&&!frame&&<div className="camera-empty"><span>⌑</span><h2>買い物かごを映してください</h2><p>カメラを起動するか、写真を選んでください。</p></div>}
        {quote&&(quote.detections?.length||quote.item_outlines?.length)?<Overlay detections={quote.detections??[]} outlines={quote.item_outlines}/>:null}
        {!fullScreen && <div className="camera-total" aria-live="polite"><span>{totalLabel}</span><strong data-testid="camera-total">{busy?'…':quote?yen(quote.total_jpy):'—'}</strong></div>}
        {fullScreen && !starting && (error || !ready) && (
          <p className="fullscreen-camera-note" role="status">{error || reason}</p>
        )}
        {camera && frame && !busy && (
          <button type="button" className="camera-reset" aria-label="ライブに戻る" onClick={resetCapture}>
            <span aria-hidden="true">↺</span>
          </button>
        )}
        {camera && <button type="button" className="camera-shutter" aria-label="撮影して計算"
          disabled={!ready || busy} onClick={() => { stopAuto(); void analyze(); }}>
          <span aria-hidden="true"/>
        </button>}
        {fullScreen && starting && <div className="analyzing" role="status"><span className="spinner"/>カメラ起動中…</div>}
        {busy&&<div className="analyzing"><span className="spinner"/>認識中</div>}
      </div>
    </div>
    <div className="camera-controls">
      {!camera?<button className="secondary" disabled={starting||busy||!!cameraUnavailable} onClick={startCamera}>{starting?'起動中…':'カメラ起動'}</button>:<button className="secondary" onClick={stopCamera}>カメラ停止</button>}
      {camera && !fullScreen && <button type="button" className="secondary"
        disabled={busy || !!frame} onClick={openFullScreen}>全画面</button>}
      <label className={`upload-button ${!ready||busy?'disabled':''}`}>写真を選ぶ<input type="file" accept="image/jpeg,image/png" capture="environment" disabled={!ready||busy} onChange={e=>{const f=e.target.files?.[0];e.target.value='';stopAuto();if(f)analyze(f);}}/></label>
    </div>
    <div className="camera-options"><label><input type="checkbox" checked={auto} disabled={!ready||!camera||(busy&&!auto)} onChange={e=>{if(e.target.checked){autoRef.current=true;setAuto(true);analyze();}else stopAuto();}}/> 連続認識 <small>認識完了から3秒後に再撮影</small></label></div>
    <p className="camera-help">{reason}</p>
    {quote?.item_outlines?.length ? <p className="camera-help">商品の輪郭（推定）</p> : null}
    {quote?.outline_notice && <p className="camera-help">{serverMessage(quote.outline_notice, '輪郭を表示できません。')}</p>}
    {cameraUnavailable&&<p className="camera-help">{cameraUnavailable}</p>}
    {error&&<p role="alert" className="notice error">{error}</p>}
  </section><aside className="receipt-card"><div className="receipt-title"><h2>商品明細</h2><span>{quote?.items.reduce((sum,i)=>sum+i.quantity,0)??0}点</span></div>
    {quote?<><div className="receipt-lines">{quote.items.length?quote.items.map(i=><div className="receipt-line" key={i.product_id}><div><strong>{i.name}</strong><small>{yen(i.unit_price_jpy)} × {i.quantity}</small></div><b>{yen(i.subtotal_jpy)}</b></div>):<p className="empty-note">商品が見つかりません。かごを確認してください。</p>}</div><div className="receipt-total"><span>{totalLabel}</span><strong>{yen(quote.total_jpy)}</strong><small>税込</small></div><p className="review-note">商品と数量を確認してください。</p></>:<div className="receipt-empty"><span>▤</span><p>撮影すると明細が表示されます。</p></div>}
    {warnings.length>0&&<ul className="warnings">{warnings.map((w,i)=><li key={i}>{w}</li>)}</ul>}
    {quote?.elapsed_ms!==undefined&&<p className="footnote">{quote.source === 'jev' || quote.source === 'openjev' ? providerLabels[quote.source] : quote.model} · {(quote.elapsed_ms/1000).toFixed(1)}秒</p>}
    <details className="manual"><summary>数量を手入力</summary>{products.length?products.map(p=><label className="quantity-row" key={p.id}><span>{p.name}<small>{yen(p.price_jpy)}</small></span><input aria-label={`${p.name}の数量`} type="number" min="0" max="99" step="1" value={quantities[p.id]??'0'} disabled={busy} onChange={e=>{stopAuto();invalidate();setQuantities(q=>({...q,[p.id]:e.target.value}));}}/></label>):<p className="footnote">商品を登録してください。</p>}<button className="secondary full" disabled={busy||!products.length} onClick={manualQuote}>合計を計算</button></details>
  </aside></div>;
}
