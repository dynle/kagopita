import type {Detection} from './types';
import {yen} from './api';

export function validDetection(d: Detection) {
  const b = d.box;
  return [b.left,b.right,b.top,b.bottom].every(v => Number.isFinite(v) && v >= 0 && v <= 1)
    && b.left < b.right && b.top < b.bottom
    && (d.geometry !== 'contour' || !!d.polygon && d.polygon.length >= 3
      && d.polygon.every(p => Number.isFinite(p.x) && Number.isFinite(p.y) && p.x >= 0 && p.x <= 1 && p.y >= 0 && p.y <= 1));
}

export function Overlay({detections}: {detections: Detection[]}) {
  const visible = detections.filter(validDetection);
  return <div className="detection-layer" aria-label="Product recognition overlay">
    <svg className="contours" viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">
      {visible.map(d => d.geometry === 'contour' && d.polygon
        ? <polygon key={d.instance_id} points={d.polygon.map(p => `${p.x*1000},${p.y*1000}`).join(' ')} />
        : <rect key={d.instance_id} className="box-fallback" x={d.box.left*1000} y={d.box.top*1000} width={(d.box.right-d.box.left)*1000} height={(d.box.bottom-d.box.top)*1000}/>) }
    </svg>
    {visible.map(d => <div key={d.instance_id} className="detection-label" style={{left: `${Math.min(.54, Math.max(.02,d.box.left))*100}%`, top:`clamp(6px, calc(${d.box.top*100}% - 42px), calc(100% - 46px))`}}>
      <span title={d.name}>{d.name}</span><strong>{yen(d.unit_price_jpy)}</strong>
      {d.geometry === 'box' && <small>Estimated bounds</small>}
    </div>)}
  </div>;
}
