import type {Detection, Quote} from './types';

export const demoDetections: Detection[] = [
  {instance_id:'demo-milk',product_id:'milk',name:'北海道牛乳 1L',unit_price_jpy:198,confidence:1,geometry:'contour',box:{left:.13,top:.21,right:.36,bottom:.81},polygon:[{x:.13,y:.3},{x:.2,y:.21},{x:.3,y:.21},{x:.36,y:.3},{x:.36,y:.81},{x:.13,y:.81}]},
  {instance_id:'demo-tea',product_id:'tea',name:'緑茶 600ml',unit_price_jpy:128,confidence:1,geometry:'contour',box:{left:.46,top:.16,right:.61,bottom:.8},polygon:[{x:.49,y:.16},{x:.58,y:.16},{x:.58,y:.24},{x:.61,y:.3},{x:.61,y:.75},{x:.58,y:.8},{x:.49,y:.8},{x:.46,y:.75},{x:.46,y:.3},{x:.49,y:.24}]},
  {instance_id:'demo-snack',product_id:'snack',name:'ポテトチップス',unit_price_jpy:248,confidence:1,geometry:'contour',box:{left:.69,top:.38,right:.9,bottom:.81},polygon:[{x:.7,y:.38},{x:.88,y:.38},{x:.9,y:.46},{x:.88,y:.76},{x:.9,y:.81},{x:.69,y:.81},{x:.71,y:.75},{x:.69,y:.46}]},
];
export const demoQuote: Quote = {source:'demo',complete_estimate:true,total_jpy:574,items:demoDetections.map(d=>({product_id:d.product_id,name:d.name,quantity:1,unit_price_jpy:d.unit_price_jpy,subtotal_jpy:d.unit_price_jpy})),detections:demoDetections};

// Deliberately illustrated sample scene. No real camera/model output is implied.
export function DemoScene() {
  return <svg viewBox="0 0 1000 750" className="scene-media" role="img" aria-label="デモ用の牛乳・緑茶・ポテトチップスのイラスト">
    <defs><pattern id="basket-grid" width="32" height="32" patternUnits="userSpaceOnUse"><path d="M32 0H0V32" fill="none" stroke="#bcc3ac" strokeWidth="3"/></pattern><filter id="shadow"><feDropShadow dx="5" dy="8" stdDeviation="10" floodOpacity=".16"/></filter></defs>
    <rect width="1000" height="750" fill="#dfe3d6"/>
    <rect x="44" y="45" width="912" height="660" rx="50" fill="#cbd1bd" stroke="#a9b39a" strokeWidth="14"/>
    <rect x="66" y="66" width="868" height="618" rx="32" fill="url(#basket-grid)"/>
    <g filter="url(#shadow)">{demoDetections.map((d,i)=><polygon key={d.instance_id} points={d.polygon!.map(p=>`${p.x*1000},${p.y*750}`).join(' ')} fill={['#f9fbf5','#6e9145','#d59957'][i]} stroke={['#dae2d5','#527334','#bd7e3d'][i]} strokeWidth="3"/>)}</g>
    <path d="M130 225H360V315H130Z" fill="#5682ac"/><path d="M200 157H300L360 225H130Z" fill="#dce6e7"/>
    <text x="245" y="390" textAnchor="middle" fill="#355c80" fontSize="43" fontWeight="700">MILK</text><text x="245" y="432" textAnchor="middle" fill="#54748c" fontSize="20">北海道牛乳</text><text x="245" y="570" textAnchor="middle" fill="#54748c" fontSize="24">1 L</text>
    <rect x="490" y="120" width="90" height="50" rx="8" fill="#e9eddb"/><rect x="463" y="300" width="144" height="160" fill="#f5ecd4"/>
    <text x="535" y="372" textAnchor="middle" fill="#476531" fontSize="30" fontWeight="700">緑茶</text><text x="535" y="418" textAnchor="middle" fill="#476531" fontSize="16">GREEN TEA</text>
    <ellipse cx="795" cy="430" rx="70" ry="83" fill="#f5d495"/><text x="795" y="414" textAnchor="middle" fill="#78502f" fontSize="25" fontWeight="700">POTATO</text><text x="795" y="450" textAnchor="middle" fill="#78502f" fontSize="25" fontWeight="700">CHIPS</text>
  </svg>;
}
