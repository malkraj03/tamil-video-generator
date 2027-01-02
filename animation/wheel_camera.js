import * as T from 'three';
import {box,mat} from './model_helpers.js';

// Eight identical spokes. Sampling a 40 degree advance looks like -5 degrees;
// a 45 degree advance lands precisely on the previous pattern.
export function setup(scene,camera,starts){
  const wheel=scene.children.find(c=>c.isGroup);
  scene.background.setHex(0x0b1723);
  scene.fog.density=.019;
  const wall=scene.children.find(c=>c.isMesh && c.geometry.type==='BoxGeometry');
  wall.material.color.setHex(0x0a1927);
  scene.environmentIntensity=.32;
  for(const obj of scene.children){
    if(obj.isHemisphereLight) obj.intensity=.54;
    if(obj.isDirectionalLight && obj.castShadow) obj.position.set(-4,6,5);
  }
  const yellow=new T.MeshBasicMaterial({color:0xffc529});
  const trim=mat(0x172331,{metalness:.47,roughness:.33});
  const paint=mat(0x007684,{metalness:.59,roughness:.22});
  const marker=box(wheel,.048,.21,.015,0,.20,.43,yellow,.006);
  const car=new T.Group();
  scene.add(car);
  const body=new T.Shape();
  body.moveTo(-5,.49);
  body.lineTo(-1.15,.49);
  body.absarc(0,1,1.15,Math.PI,0,true);
  body.lineTo(1.15,.49);
  body.lineTo(5,.49);
  body.lineTo(5,3.66);
  body.lineTo(-5,3.66);
  body.closePath();
  const arch=new T.Mesh(new T.ExtrudeGeometry(body,{depth:.26,bevelThickness:.035,
    bevelSize:.025,bevelSegments:5,curveSegments:64}),paint);
  arch.castShadow=true;
  arch.receiveShadow=true;
  car.add(arch);
  const lip=new T.Mesh(new T.TorusGeometry(1.13,.047,12,96,Math.PI),trim);
  lip.position.set(0,1,.28);
  car.add(lip);
  box(car,11,2.9,1,0,1.79,-.85,trim);
  box(car,11,.045,.09,0,2.6,.26,trim);
  box(car,.014,3,.02,1.48,1.7,.267,trim);
  box(car,.53,.09,.08,1.87,2.93,.29,trim);
  for(const side of [-1,1]) box(car,4,.15,.16,side*3.15,.5,.25,trim);
  const lane=Array.from({length:10},()=>box(scene,.88,.006,.11,0,.002,1.13,mat(0xeed795)));
  const pointer=box(scene,.017,.19,.02,0,1.76,.32,new T.MeshBasicMaterial({color:0xffffff}));
  const floor=scene.children.find(c=>c.geometry?.type==='PlaneGeometry');
  floor.material.color.setHex(0x172532);
  const contact=new T.Mesh(new T.CircleGeometry(1,64),new T.MeshBasicMaterial({
    color:0x02070b,transparent:true,opacity:.65}));
  contact.scale.set(.39,.35,1);
  contact.rotation.x=-Math.PI/2;
  contact.position.y=.004;
  scene.add(contact);
  const smooth=x=>T.MathUtils.smoothstep(x,0,1);
  return t=>{
    const i=Math.max(0,starts.findLastIndex(s=>s<=t));
    const u=(t-starts[i])/((starts[i+1]??window.storyboard.duration)-starts[i]);
    const n=Math.round((t-starts[i])*30);
    let angle=n*40;
    if(i>=2 && i<=4) angle=4*Math.round((t-starts[2])*30);
    if(i===5||i===6) angle=40*Math.floor((t-starts[5])*4);
    if(i===7) angle=0;
    if(i>=8 && i<=10) angle=40;
    if(i===11) angle=40*Math.floor(12*u);
    if(i===12) angle=40*Math.floor(20*u);
    if(i>=13) angle=45*Math.round((t-starts[13])*30);
    wheel.rotation.z=-angle*Math.PI/180;
    car.visible=i<=1||i>=13;
    marker.visible=(i>=2 && i<=10)||(i===11&&u<.26)||i===15;
    pointer.visible=i>=7&&i<=12;
    for(const [k,dash] of lane.entries()){
      dash.position.x=(k-4)*3-(angle*Math.PI/180)%3;
      dash.visible=car.visible;
    }
    const detail=i>=7&&i<=10;
    const d=detail ? 3.55-.45*smooth(u) : 6.26-.48*Math.sin(t*.92);
    const a=detail ? .02*Math.sin(t) : (i<=4||i>=13 ? .27 : .075)*Math.sin(t*.84);
    const y=detail ? 1.43+.06*smooth(u) : .63;
    camera.position.set(d*Math.sin(a),y+.22+.18*Math.cos(.94*t),d*Math.cos(a));
    camera.lookAt(0,y,0);
  };
}
