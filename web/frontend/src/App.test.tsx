import {afterEach, describe, expect, it, vi} from 'vitest';
import {act, cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {App} from './App';
import {ApprovalScreen} from './Account';
import {Basket} from './Basket';
import {Overlay, validDetection} from './Overlay';
import {photoRequest, yen} from './api';
import type {Detection, Product, Quote} from './types';

const product:Product={id:'milk',jan_code:'0490123456789',name:'Milk',price_jpy:198,tax_category:'reduced',category:'食品',image_name:'milk.jpg',photo_ready:true,created_at:'test'};
const response=(value:unknown)=>({ok:true,json:async()=>value}) as Response;
afterEach(()=>{cleanup();vi.unstubAllGlobals();vi.restoreAllMocks();});

describe('account UI', () => {
  it('shows the login form and gives members checkout, account points and logout', async () => {
    vi.stubGlobal('isSecureContext', true);
    const user = {user_id:'one', login_id:'member1', name:'山田 花子', points:0, role:'member'};
    const fetch = vi.fn(async (path: string) => {
      if (path === '/api/auth/session' || path === '/api/auth/logout') return response({user:null});
      if (path === '/api/auth/login') return response({user});
      if (path === '/api/status') return response({});
      if (path === '/api/products') return response([]);
      throw new Error(`Unexpected request: ${path}`);
    });
    vi.stubGlobal('fetch', fetch);
    render(<App />);
    const login = await screen.findByRole('button', {name:'ログイン'});
    expect(screen.getByRole('button', {name:'会員登録'})).toBeTruthy();
    expect(fetch).toHaveBeenCalledTimes(1);
    fireEvent.change(screen.getByLabelText('ログインID'), {target:{value:'member1'}});
    fireEvent.change(screen.getByLabelText('パスワード'), {target:{value:'member-password'}});
    fireEvent.submit(login.closest('form')!);
    await screen.findByRole('heading', {name:'お会計'});
    expect(screen.queryByRole('button', {name:/商品マスター/})).toBeNull();
    fireEvent.click(screen.getByRole('button', {name:'会員情報を開く'}));
    expect(screen.getByRole('heading', {name:'会員情報'})).toBeTruthy();
    expect(screen.queryByRole('heading', {name:'お会計'})).toBeNull();
    expect(screen.getByText('0 pt')).toBeTruthy();
    expect(screen.queryByRole('button', {name:'マスターパスワード変更'})).toBeNull();
    fireEvent.click(screen.getByRole('button', {name:'前の画面に戻る'}));
    expect(screen.getByRole('heading', {name:'お会計'})).toBeTruthy();
    fireEvent.click(screen.getByRole('button', {name:'会員情報を開く'}));
    fireEvent.click(screen.getByRole('button', {name:'ログアウト'}));
    expect(await screen.findByRole('button', {name:'ログイン'})).toBeTruthy();
  });

  it('keeps applicants signed out until the owner confirms the request', async () => {
    const fetch = vi.fn(async (path: string) => {
      if (path === '/api/auth/session') return response({user:null, admin_signup_enabled:false});
      if (path === '/api/auth/signup') return response({pending:true});
      throw new Error('Unexpected sign-in');
    });
    vi.stubGlobal('fetch', fetch);
    render(<App />);
    fireEvent.click(await screen.findByRole('button', {name:'会員登録'}));
    fireEvent.change(screen.getByLabelText('お名前'), {target:{value:'申請者'}});
    fireEvent.change(screen.getByLabelText('ログインID'), {target:{value:'pending'}});
    for (const field of ['パスワード', 'パスワード（確認）']) {
      fireEvent.change(screen.getByLabelText(field), {target:{value:'example-password'}});
    }
    fireEvent.submit(screen.getByRole('button', {name:'登録する'}).closest('form')!);
    await screen.findByText(/管理者の承認後にログインできます/);
    expect(screen.getByRole('button', {name:'ログイン'})).toBeTruthy();
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it('requires a deliberate approval click and sends the token in the POST body', async () => {
    const fetch = vi.fn(async () => response({approved:true}));
    vi.stubGlobal('fetch', fetch);
    render(<ApprovalScreen token="test-token" />);
    expect(fetch).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', {name:'登録を承認する'}));
    await screen.findByText(/承認しました/);
    expect(fetch).toHaveBeenCalledWith('/api/auth/approve', expect.objectContaining({
      method:'POST', body:JSON.stringify({token:'test-token'}),
    }));
  });

  it('hides administrator signup on the hosted site', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => response({user:null, admin_signup_enabled:false})));
    render(<App />);
    fireEvent.click(await screen.findByRole('button', {name:'会員登録'}));
    expect(screen.queryByRole('checkbox', {name:'管理者として登録'})).toBeNull();
    expect(screen.getByRole('button', {name:'登録する'})).toBeTruthy();
  });

  it('asks for the master password on administrator signup and shows admin controls', async () => {
    vi.stubGlobal('isSecureContext', true);
    const user = {user_id:'admin1', login_id:'admin1', name:'管理者', points:0, role:'admin'};
    vi.stubGlobal('fetch', vi.fn(async (path: string, request?: RequestInit) => {
      if (path === '/api/auth/session') return response({user:null});
      if (path === '/api/auth/signup') {
        expect(JSON.parse(String(request?.body))).toMatchObject({admin:true, master_password:'fixture-master'});
        return response({user});
      }
      if (path === '/api/status') return response({});
      if (path === '/api/products') return response([]);
      throw new Error(`Unexpected request: ${path}`);
    }));
    render(<App />);
    fireEvent.click(await screen.findByRole('button', {name:'会員登録'}));
    expect(screen.queryByLabelText('マスターパスワード')).toBeNull();
    fireEvent.click(screen.getByRole('checkbox', {name:'管理者として登録'}));
    fireEvent.change(screen.getByLabelText('お名前'), {target:{value:'管理者'}});
    fireEvent.change(screen.getByLabelText('ログインID'), {target:{value:'admin1'}});
    fireEvent.change(screen.getByLabelText('パスワード', {exact:true}), {target:{value:'admin-password'}});
    fireEvent.change(screen.getByLabelText('パスワード（確認）'), {target:{value:'admin-password'}});
    fireEvent.change(screen.getByLabelText('マスターパスワード'), {target:{value:'fixture-master'}});
    fireEvent.submit(screen.getByRole('button', {name:'登録する'}).closest('form')!);
    expect(await screen.findByRole('button', {name:/商品マスター/})).toBeTruthy();
    fireEvent.click(screen.getByRole('button', {name:'会員情報を開く'}));
    expect(screen.queryByLabelText('現在のパスワード')).toBeNull();
    fireEvent.click(screen.getByRole('button', {name:'マスターパスワード変更'}));
    expect(screen.getByLabelText('現在のパスワード')).toBeTruthy();
    expect(screen.getByLabelText('新しいパスワード（8文字以上）')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', {name:'キャンセル'}));
    expect(screen.queryByLabelText('現在のパスワード')).toBeNull();
  });
});

describe('basket UI',()=>{
  it('minimizes and captures from fullscreen, then resets and preserves the preview size', async () => {
    vi.stubGlobal('isSecureContext', true);
    const stream: MediaStream = Object.assign(new MediaStream(), {getTracks: () => []});
    let connect!: (stream: MediaStream) => void;
    const getUserMedia = vi.fn(async () => stream)
      .mockImplementationOnce(() => new Promise<MediaStream>(resolve => { connect = resolve; }));
    vi.stubGlobal('navigator', {mediaDevices: {getUserMedia}});
    let videoWidth = 1280;
    let videoHeight = 720;
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(async function (this: HTMLMediaElement) {
      Object.defineProperties(this, {
        videoWidth: {configurable:true, get:() => videoWidth},
        videoHeight: {configurable:true, get:() => videoHeight},
      });
    });
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({drawImage:vi.fn()} as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(cb => cb(new Blob(['image'], {type:'image/jpeg'})));
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:test-frame');
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
    const fetch = vi.fn(async (_path: string, options: RequestInit) => {
      expect((options.body as FormData).get('provider')).toBe('jev');
      return response({source:'jev', total_jpy:198, items:[]});
    });
    vi.stubGlobal('fetch', fetch);
    render(<Basket products={[product]} configured provider="jev" />);
    expect(screen.queryByRole('button', {name:'撮影して計算'})).toBeNull();
    fireEvent.click(screen.getByRole('button', {name:'カメラ起動'}));
    const loadingPreview = screen.getByRole('dialog', {name:'カメラプレビュー'});
    expect(loadingPreview.textContent).toContain('カメラ起動中');
    expect(screen.queryByText('買い物かごを映してください')).toBeNull();
    await act(async () => connect(stream));
    const shutter = await screen.findByRole('button', {name:'撮影して計算'});
    const scene = shutter.closest<HTMLElement>('.scene')!;
    const initialAspectRatio = scene.style.aspectRatio;
    expect(parseFloat(initialAspectRatio)).toBeCloseTo(1280 / 720);
    expect(screen.getByRole('dialog', {name:'カメラプレビュー'})).toBe(scene);
    expect(document.documentElement.style.overflow).toBe('hidden');
    fireEvent.click(screen.getByRole('button', {name:'カメラを縮小'}));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.documentElement.style.overflow).toBe('');
    expect(fetch).not.toHaveBeenCalled();
    expect(getUserMedia).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', {name:'全画面'}));
    expect(screen.getByRole('dialog')).toBe(scene);
    fireEvent.click(shutter);
    await waitFor(() => expect(screen.getByTestId('camera-total').textContent).toBe(yen(198)));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.documentElement.style.overflow).toBe('');

    const reset = screen.getByRole('button', {name:'ライブに戻る'});
    expect(reset.closest('.scene')).toBe(scene);
    fireEvent.click(reset);
    expect(screen.getByTestId('camera-total').textContent).toBe('—');
    expect(screen.queryByAltText('撮影画像')).toBeNull();
    expect(getUserMedia).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', {name:'カメラ停止'}));
    videoWidth = 0;
    videoHeight = 0;
    fireEvent.click(screen.getByRole('button', {name:'カメラ起動'}));
    await screen.findByRole('button', {name:'カメラ停止'});
    expect(scene.style.aspectRatio).toBe(initialAspectRatio);

  });
  it('uses the default model and remembers a different selection across reloads', async () => {
    const preferences = new Map<string, string>();
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => preferences.get(key) ?? null,
      setItem: (key: string, value: string) => preferences.set(key, value),
    });
    const status = {
      recognition_provider: 'jev',
      recognition_models: {
        jev: {available:true, max_products:20},
        openjev: {available:false, reason:'Local OpenJev is offline. Start the model server and refresh model status.', max_products:7},
      },
    };
    const user = {user_id:'one', login_id:'member1', name:'山田 花子', points:0, role:'member'};
    vi.stubGlobal('fetch', vi.fn(async (path: string) => {
      if (path === '/api/auth/session') return response({user});
      return response(path === '/api/status' ? status : [product]);
    }));
    const first = render(<App />);
    await screen.findByText('TypeSafe Jev · 利用可');
    const jev = screen.getByRole<HTMLInputElement>('radio', {name:'TypeSafe Jev'});
    expect(jev.checked).toBe(true);
    fireEvent.click(screen.getByRole('radio', {name:'Local OpenJev'}));
    expect(screen.getByText('Local OpenJevを起動し、状態を更新してください。')).toBeTruthy();
    expect(screen.getByLabelText<HTMLInputElement>('写真を選ぶ').disabled).toBe(true);
    first.unmount();
    render(<App />);
    await screen.findByText('Local OpenJevを起動し、状態を更新してください。');
    expect(screen.getByRole<HTMLInputElement>('radio', {name:'Local OpenJev'}).checked).toBe(true);
  });
  it('shows TypeSafe Jev on Vercel when the browser has saved Local OpenJev', async () => {
    const setItem = vi.fn();
    vi.stubGlobal('localStorage', {getItem: () => 'openjev', setItem});
    const user = {user_id:'one', login_id:'member1', name:'Member', points:0, role:'member'};
    vi.stubGlobal('fetch', vi.fn(async (path: string) => response(
      path === '/api/auth/session' ? {user, admin_signup_enabled:false} :
      path === '/api/status' ? {
        recognition_provider: 'jev',
        recognition_models: {
          jev: {available:true, max_products:20},
          openjev: {available:false, disabled:true, max_products:7},
        },
      } : [product],
    )));
    render(<App />);
    await screen.findByText('TypeSafe Jev · 利用可');
    const jev = screen.getByRole<HTMLInputElement>('radio', {name:'TypeSafe Jev'});
    const openjev = screen.getByRole<HTMLInputElement>('radio', {name:'Local OpenJev'});
    expect(jev.checked).toBe(true);
    expect(openjev.disabled).toBe(true);
    expect(setItem).not.toHaveBeenCalled();
  });

  it('checks the full serialized photo request before sending it', async () => {
    const limit = 4 * 1024 * 1024;
    const oversized = new FormData();
    oversized.append('photo', new Blob([new Uint8Array(limit)]), 'photo.jpg');
    await expect(photoRequest(oversized, limit)).rejects.toThrow('送信データが4 MBを超えています。');
    const form = new FormData();
    form.append('photo', new Blob(['image']), 'photo.jpg');
    const request = await photoRequest(form, limit);
    const parsed = await new Response(request.body, {headers: request.headers}).formData();
    expect(await (parsed.get('photo') as Blob).text()).toBe('image');
  });

  it.each([200, 429])('stops continuous recognition at the quota (HTTP %i)', async status => {
    vi.stubGlobal('isSecureContext', true);
    const stream = Object.assign(new MediaStream(), {getTracks: () => []});
    vi.stubGlobal('navigator', {mediaDevices: {getUserMedia: async () => stream}});
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(async function (this: HTMLMediaElement) {
      Object.defineProperties(this, {videoWidth: {value:640}, videoHeight: {value:480}});
    });
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({drawImage:vi.fn()} as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(cb => cb(new Blob(['image'])));
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:test-frame');
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
    const quota = 'Member daily recognition limit reached.';
    const fetch = vi.fn(async (path: string) => {
      if (path !== '/api/basket/recognize') return response({total_jpy:198, source:'manual', items:[]});
      if (status === 200) return response({total_jpy:396, source:'jev', items:[], recognition_limit:quota});
      return {ok:false, status, json:async () => ({detail:quota})} as Response;
    });
    vi.stubGlobal('fetch', fetch);
    render(<Basket products={[product]} configured provider="jev" photoLimit={4 * 1024 * 1024}/>);
    fireEvent.click(screen.getByRole('button', {name:'カメラ起動'}));
    await screen.findByRole('button', {name:'撮影して計算'});
    fireEvent.click(screen.getByRole('button', {name:'カメラを縮小'}));
    const auto = screen.getByRole<HTMLInputElement>('checkbox', {name:/連続認識/});
    fireEvent.click(auto);
    await screen.findByText('本日の認識は1人10回までです。日本時間の午前0時に再開します。');
    expect(auto.checked).toBe(false);
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId('camera-total').textContent).toBe(status === 200 ? yen(396) : '—');
    fireEvent.click(screen.getByRole('button', {name:'合計を計算'}));
    await waitFor(() => expect(screen.getByTestId('camera-total').textContent).toBe(yen(198)));
  });

  it('renders zero as a number and invalidates a manual quote after an edit',async()=>{
    vi.stubGlobal('fetch',vi.fn(async()=>response({source:'manual',total_jpy:0,items:[]})));
    render(<Basket products={[product]} configured={false}/>);
    fireEvent.click(screen.getByRole('button',{name:'合計を計算'}));
    await waitFor(()=>expect(screen.getByTestId('camera-total').textContent).toBe(yen(0)));
    fireEvent.change(screen.getByLabelText('Milkの数量'),{target:{value:'2'}});
    expect(screen.getByTestId('camera-total').textContent).toBe('—');
    expect(screen.queryByLabelText('商品の認識位置')).toBeNull();
  });
  it('does not relabel an incomplete amount as a complete total',async()=>{
    vi.stubGlobal('createImageBitmap',vi.fn(async()=>({width:640,height:480,close:vi.fn()})));
    vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue({drawImage:vi.fn()} as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype,'toBlob').mockImplementation(cb=>cb(new Blob(['image'],{type:'image/jpeg'})));
    vi.spyOn(URL,'createObjectURL').mockReturnValue('blob:test-frame');
    vi.spyOn(URL,'revokeObjectURL').mockImplementation(()=>{});
    const quote:Quote={source:'openjev',total_jpy:198,items:[],complete_estimate:false,review_reasons:['Milk: Verify the quantity manually.'],detections:[]};
    vi.stubGlobal('fetch',vi.fn(async()=>response(quote)));
    render(<Basket products={[product]} configured/>);
    fireEvent.change(screen.getByLabelText('写真を選ぶ'),{target:{files:[new File(['data'],'basket.jpg',{type:'image/jpeg'})]}});
    await waitFor(()=>expect(screen.getByTestId('camera-total').textContent).toBe(yen(198)));
    expect(screen.getAllByText('一部未確認')).toHaveLength(2);
    expect(screen.getByText('Milk：数量を確認してください。')).toBeTruthy();
    expect(screen.getByAltText('撮影画像')).toBeTruthy();
  });
  it('discards a late response after leaving the camera',async()=>{
    vi.stubGlobal('createImageBitmap',vi.fn(async()=>({width:640,height:480,close:vi.fn()})));
    vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue({drawImage:vi.fn()} as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype,'toBlob').mockImplementation(cb=>cb(new Blob(['image'],{type:'image/jpeg'})));
    vi.spyOn(URL,'createObjectURL').mockReturnValue('blob:test-frame');
    vi.spyOn(URL,'revokeObjectURL').mockImplementation(()=>{});
    let finish!:(r:Response)=>void;
    const fetch=vi.fn(()=>new Promise<Response>(resolve=>{finish=resolve;}));vi.stubGlobal('fetch',fetch);
    const {rerender}=render(<Basket key="live" products={[product]} configured/>);
    fireEvent.change(screen.getByLabelText('写真を選ぶ'),{target:{files:[new File(['data'],'basket.jpg',{type:'image/jpeg'})]}});
    await waitFor(()=>expect(fetch).toHaveBeenCalledTimes(1));
    rerender(<Basket key="different" products={[]} configured={false}/>);
    await act(async()=>finish(response({source:'openjev',total_jpy:999,items:[],detections:[]})));
    expect(screen.getByTestId('camera-total').textContent).toBe('—');
  });
});

const sampleDetection: Detection = {
  instance_id: 'one', product_id: product.id, name: product.name, unit_price_jpy: product.price_jpy,
  box: {left: .13, top: .3, right: .4, bottom: .6},
  polygon: [{x:.13,y:.3}, {x:.4,y:.32}, {x:.38,y:.6}, {x:.14,y:.58}],
  geometry: 'contour', confidence: 1,
};

describe('normalized geometry',()=>{
  it('shares the full image coordinate system and rejects invalid geometry',()=>{
    const valid=sampleDetection;
    expect(validDetection(valid)).toBe(true);
    expect(validDetection({...valid,box:{...valid.box,left:NaN}})).toBe(false);
    expect(validDetection({...valid,polygon:[{x:-1,y:.3},{x:.1,y:.2},{x:.2,y:.4}]})).toBe(false);
    const {container}=render(<Overlay detections={[valid,{...valid,instance_id:'invalid',box:{...valid.box,right:2}}]}/>);
    expect(container.querySelector('svg')?.getAttribute('viewBox')).toBe('0 0 1000 1000');
    expect(container.querySelector('svg')?.getAttribute('preserveAspectRatio')).toBe('none');
    expect(container.querySelectorAll('polygon')).toHaveLength(1);
    expect(container.querySelector('polygon')?.getAttribute('points')).toContain('130,300');
  });
  it('draws one distinct color per estimated outline without assigning a product label', () => {
    const outlines = [sampleDetection.polygon!, [{x:.6,y:.2}, {x:.8,y:.2}, {x:.8,y:.5}]];
    const {container} = render(<Overlay detections={[]} outlines={outlines} />);
    const polygons = Array.from(container.querySelectorAll('polygon'));
    expect(polygons).toHaveLength(2);
    expect(new Set(polygons.map(p => p.style.stroke)).size).toBe(2);
    expect(container.querySelector('.detection-label')).toBeNull();
  });
  it('distinguishes a bounding box fallback from a contour',()=>{
    const {container}=render(<Overlay detections={[{...sampleDetection,geometry:'box',polygon:undefined}]}/>);
    expect(container.querySelector('.box-fallback')).toBeTruthy();
    expect(screen.getByText('推定範囲')).toBeTruthy();
  });
});
