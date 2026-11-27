import {afterEach, describe, expect, it, vi} from 'vitest';
import {act, cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {App} from './App';
import {Basket} from './Basket';
import {Overlay, validDetection} from './Overlay';
import {demoDetections} from './demo';
import {yen} from './api';
import type {Product, Quote} from './types';

const product:Product={id:'milk',jan_code:'0490123456789',name:'Milk',price_jpy:198,tax_category:'reduced',category:'食品',image_name:'milk.jpg',photo_ready:true,created_at:'test'};
const response=(value:unknown)=>({ok:true,json:async()=>value}) as Response;
afterEach(()=>{cleanup();vi.unstubAllGlobals();vi.restoreAllMocks();});

describe('basket UI',()=>{
  it('shows a large demo total and three contours with no network calls',()=>{
    const fetch=vi.fn();vi.stubGlobal('fetch',fetch);
    const {container}=render(<Basket demo products={[]} configured={false}/>);
    expect(screen.getByTestId('camera-total').textContent).toBe('—');
    fireEvent.click(screen.getByRole('button',{name:'Show demo total'}));
    expect(screen.getByTestId('camera-total').textContent).toBe(yen(574));
    expect(container.querySelectorAll('.contours polygon')).toHaveLength(3);
    expect(container.querySelectorAll('.detection-label')).toHaveLength(3);
    expect(screen.getByText('UI DEMO · simulated results')).toBeTruthy();
    expect(fetch).not.toHaveBeenCalled();
  });
  it('clears demo amounts and contours when returning to the real camera',async()=>{
    vi.stubGlobal('fetch',vi.fn(async(path:string)=>response(path==='/api/status'?{recognition_configured:false}:[])));
    const {container}=render(<App/>);
    fireEvent.click(screen.getByRole('button',{name:'Try the demo →'}));
    fireEvent.click(screen.getByRole('button',{name:'Show demo total'}));
    expect(screen.getByTestId('camera-total').textContent).toBe(yen(574));
    fireEvent.click(screen.getByRole('button',{name:'Return to camera'}));
    expect(screen.getByTestId('camera-total').textContent).toBe('—');
    expect(container.querySelector('.detection-layer')).toBeNull();
    await waitFor(()=>expect(screen.getByRole('button',{name:'Capture and calculate'}).hasAttribute('disabled')).toBe(true));
  });
  it('renders zero as a number and invalidates a manual quote after an edit',async()=>{
    vi.stubGlobal('fetch',vi.fn(async()=>response({source:'manual',total_jpy:0,items:[]})));
    render(<Basket demo={false} products={[product]} configured={false}/>);
    fireEvent.click(screen.getByRole('button',{name:'Calculate from quantities'}));
    await waitFor(()=>expect(screen.getByTestId('camera-total').textContent).toBe(yen(0)));
    fireEvent.change(screen.getByLabelText('Milk quantity'),{target:{value:'2'}});
    expect(screen.getByTestId('camera-total').textContent).toBe('—');
    expect(screen.queryByLabelText('Product recognition overlay')).toBeNull();
  });
  it('does not relabel an incomplete amount as a complete total',async()=>{
    vi.stubGlobal('createImageBitmap',vi.fn(async()=>({width:640,height:480,close:vi.fn()})));
    vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue({drawImage:vi.fn()} as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype,'toBlob').mockImplementation(cb=>cb(new Blob(['image'],{type:'image/jpeg'})));
    vi.spyOn(URL,'createObjectURL').mockReturnValue('blob:test-frame');
    vi.spyOn(URL,'revokeObjectURL').mockImplementation(()=>{});
    const quote:Quote={source:'openjev',total_jpy:198,items:[],complete_estimate:false,review_reasons:['Verify the quantity'],detections:[]};
    vi.stubGlobal('fetch',vi.fn(async()=>response(quote)));
    render(<Basket demo={false} products={[product]} configured/>);
    fireEvent.change(screen.getByLabelText('Choose photo'),{target:{files:[new File(['data'],'basket.jpg',{type:'image/jpeg'})]}});
    await waitFor(()=>expect(screen.getByTestId('camera-total').textContent).toBe(yen(198)));
    expect(screen.getAllByText('Partial estimate')).toHaveLength(2);
    expect(screen.getByAltText('Basket frame used for recognition')).toBeTruthy();
  });
  it('discards a late response after changing mode',async()=>{
    vi.stubGlobal('createImageBitmap',vi.fn(async()=>({width:640,height:480,close:vi.fn()})));
    vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue({drawImage:vi.fn()} as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype,'toBlob').mockImplementation(cb=>cb(new Blob(['image'],{type:'image/jpeg'})));
    vi.spyOn(URL,'createObjectURL').mockReturnValue('blob:test-frame');
    vi.spyOn(URL,'revokeObjectURL').mockImplementation(()=>{});
    let finish!:(r:Response)=>void;
    const fetch=vi.fn(()=>new Promise<Response>(resolve=>{finish=resolve;}));vi.stubGlobal('fetch',fetch);
    const {rerender}=render(<Basket key="live" demo={false} products={[product]} configured/>);
    fireEvent.change(screen.getByLabelText('Choose photo'),{target:{files:[new File(['data'],'basket.jpg',{type:'image/jpeg'})]}});
    await waitFor(()=>expect(fetch).toHaveBeenCalledTimes(1));
    rerender(<Basket key="demo" demo products={[]} configured={false}/>);
    await act(async()=>finish(response({source:'openjev',total_jpy:999,items:[],detections:[]})));
    expect(screen.getByTestId('camera-total').textContent).toBe('—');
  });
});

describe('normalized geometry',()=>{
  it('shares the full image coordinate system and rejects invalid geometry',()=>{
    const valid=demoDetections[0];
    expect(validDetection(valid)).toBe(true);
    expect(validDetection({...valid,box:{...valid.box,left:NaN}})).toBe(false);
    expect(validDetection({...valid,polygon:[{x:-1,y:.3},{x:.1,y:.2},{x:.2,y:.4}]})).toBe(false);
    const {container}=render(<Overlay detections={[valid,{...valid,instance_id:'invalid',box:{...valid.box,right:2}}]}/>);
    expect(container.querySelector('svg')?.getAttribute('viewBox')).toBe('0 0 1000 1000');
    expect(container.querySelector('svg')?.getAttribute('preserveAspectRatio')).toBe('none');
    expect(container.querySelectorAll('polygon')).toHaveLength(1);
    expect(container.querySelector('polygon')?.getAttribute('points')).toContain('130,300');
  });
  it('distinguishes a bounding box fallback from a contour',()=>{
    const {container}=render(<Overlay detections={[{...demoDetections[0],geometry:'box',polygon:undefined}]}/>);
    expect(container.querySelector('.box-fallback')).toBeTruthy();
    expect(screen.getByText('Estimated bounds')).toBeTruthy();
  });
});
