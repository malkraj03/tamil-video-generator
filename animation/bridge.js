import * as T from 'three';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {box,mat,cylinder} from './model_helpers.js';

const {scenes}=window.storyboard;
const renderer=new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});
renderer.setSize(innerWidth,innerHeight);
renderer.shadowMap.enabled=true;
renderer.shadowMap.type=T.PCFSoftShadowMap;
document.body.replaceChildren(renderer.domElement);
const scene=new T.Scene(),camera=new T.PerspectiveCamera(39,innerWidth/innerHeight,.018,120);
scene.background=new T.Color(0xc5e0ee);
scene.fog=new T.FogExp2(0xc5e0ee,.042);
scene.environment=new T.PMREMGenerator(renderer).fromScene(new RoomEnvironment(),.04).texture;
scene.environmentIntensity=.32;
const sun=new T.DirectionalLight(0xffedcf,2.1);
sun.position.set(-3,5,-3);
sun.castShadow=true;
sun.shadow.mapSize.set(2048,2048);
Object.assign(sun.shadow.camera,{left:-4,right:4,bottom:-4,top:4,near:.1,far:18});
sun.shadow.normalBias=.002;
scene.add(sun,new T.HemisphereLight(0xe0f4ff,0x63737a,.73));
function group(parent){
  const node=new T.Group();
  parent.add(node);
  return node;
}
const steel=mat(0xc7d5db,{metalness:.82,roughness:.32});
const brushed=mat(0x678499,{metalness:.76,roughness:.44});
const dark=mat(0x233345,{metalness:.52,roughness:.45});
const gold=mat(0xffac08,{emissive:0x7f3300});
const pale=mat(0xece9d8);
const teal=mat(0x236777,{metalness:.4});
const rubber=mat(0x13191e,{roughness:.85});
// Seeded surface grain stays fixed to the slab during the thermal movement.
function grain(color,repeat){
  const pixels=new Uint8Array(256*256);
  let seed=28;
  for(let i=0;i<pixels.length;i++){
    seed=Math.imul(seed,1664525)+1013904223|0;
    pixels[i]=100+(seed>>>25);
  }
  const map=new T.DataTexture(pixels,256,256,T.RedFormat);
  map.wrapS=map.wrapT=T.RepeatWrapping;
  map.repeat.set(repeat,repeat);
  map.magFilter=T.LinearFilter;
  map.needsUpdate=true;
  return mat(color,{roughness:.85,bumpMap:map,bumpScale:.009});
}
const asphalt=grain(0x343a40,9), concrete=grain(0xb7b6ae,4);
const sides=[],plates=[],marks=[];
// Dark recessed collector below the open finger joint, clear of the moving ends.
box(scene,1.06,.04,3.94,0,-.79,0,mat(0x0b1720));
for(const sign of [-1,1]){
  const deck=group(scene), plate=group(deck);
  sides.push(deck);
  plates.push(plate);
  box(deck,18,.32,4.2,sign*9,-.225,0,concrete);
  box(deck,17.74,.065,4.2,sign*9.13,-.0325,0,asphalt,.004);
  for(const z of [-1.6,-.55,.55,1.6]){
    box(deck,18,.62,.09,sign*9,-.695,z,teal);
    for(const y of [-.42,-1]) box(deck,18,.06,.38,sign*9,y,z,teal);
  }
  for(const z of [-1.91,1.91]){
    box(deck,18,.19,.32,sign*9,.095,z,concrete);
    box(deck,17.7,.005,.062,sign*9.15,.002,z*.87,pale);
    for(let j=0;j<13;j++) box(deck,.08,.6,.08,sign*(.15+1.45*j),.46,z,dark);
    for(const y of [.42,.74]) box(deck,18,.072,.085,sign*9,y,z,steel);
  }
  box(plate,.26,.065,3.5,sign*.13,-.0325,0,steel,.005);
  for(let k=0;k<20;k++){
    const z=-1.71+k*.176+(sign===1?.088:0);
    box(plate,.52,.065,.072,-sign*.257,-.0325,z,sign<0?steel:brushed,.011);
    const socket=cylinder(plate,.032,.004,dark);
    socket.position.set(sign*.13,.001,z);
    const head=new T.Mesh(new T.CylinderGeometry(.022,.022,.008,6),steel);
    head.position.set(sign*.13,.003,z);
    plate.add(head);
  }
  marks.push(box(deck,.085,.004,3.45,sign*.315,.002,0,sign===-1?gold:pale,.001));
}
for(const x of [-9,0,9]){
  box(scene,2.5,.52,4.1,x,-1.43,0,concrete);
  for(const z of [-1.15,1.15]){
    const pier=cylinder(scene,.42,5.8,concrete);
    pier.position.set(x,-4.55,z);
  }
}
for(const x of [-.78,.78]) for(const z of [-1.6,-.55,.55,1.6])
  box(scene,.36,.14,.36,x,-1.1,z,dark);
box(scene,100,.1,100,0,-6,0,mat(0x1b7186,{metalness:.35,roughness:.27}));
for(let j=0;j<36;j++){
  const h=2+Math.sin(j*47)*1.8;
  box(scene,1.3,h+6,1.2,j*1.64-30,h/2-3,-15-Math.cos(j)*3,mat(0x809da6));
}
// Isolated rolling wheel is a close-up of the contact, not a vehicle simulation.
const wheel=group(scene);
function axle(radius,depth,m,z=0){
  const mesh=new T.Mesh(new T.CylinderGeometry(radius,radius,depth,80),m);
  mesh.rotation.x=Math.PI/2;
  mesh.position.z=z;
  mesh.castShadow=true;
  wheel.add(mesh);
}
axle(.337,.272,rubber);
for(let i=-2;i<=2;i++) axle(.35,.047,rubber,i*.054);
axle(.226,.282,steel);
axle(.204,.286,dark);
axle(.065,.305,steel);
for(let j=0;j<10;j++){
  const pivot=group(wheel);
  pivot.rotation.z=j*Math.PI/5;
  box(pivot,.033,.17,.024,0,.13,.146,steel,.006);
}
const ease=x=>T.MathUtils.smoothstep(x,0,1);
const lerp=T.MathUtils.lerp;
window.exposeFrame=t=>{
  const i=Math.max(0,scenes.findLastIndex(s=>s.start_seconds<=t));
  const s=scenes[i],u=(t-s.start_seconds)/s.rendered_duration_seconds;
  const phase=(a,b)=>ease((t-scenes[a].start_seconds)/(scenes[b].start_seconds-scenes[a].start_seconds));
  const warmth=.28*phase(4,6)+.72*phase(6,7)-phase(8,9)+.2*phase(12,13)+.8*phase(13,14);
  const gap=.85-.265*warmth;
  const edge=.425-gap;
  sides[0].position.x=edge;
  sides[1].position.x=.425;
  const lift=phase(2,3)-phase(10,11);
  for(const plate of plates){
    plate.position.y=lift*1.75;
    plate.visible=lift<.999;
  }
  for(const marker of marks) marker.visible=i>=3 && i<=10;
  sun.color.setHex(0xc1e2ff).lerp(new T.Color(0xffc06a),warmth);
  sun.intensity=1.7+warmth*1.15;
  wheel.visible=i<2||i===14;
  const x=i===0?lerp(-.95,.15,u):i===1?lerp(.15,3,u):lerp(-2.05,2.2,u);
  wheel.position.set(x,.35,.14);
  wheel.rotation.z=-x/.35;
  const center=.425-gap/2;
  let target=[center,0,.1],eye=[.28,2.9,1.95];
  if(i<2||i===14){
    target=[.19*x,.1,.15];
    eye=[.64-.84*u,1.22+.94*u,2.45+.35*u];
    if(i===1){
      target=[0,0,.22*Math.sin(u*4)];
      eye=[.12-.24*u,4.6-.95*u,1.45];
    }
  }else if(i===2||i===10){
    target=[center,.42*lift,0];
    eye=[1.18-.75*u,3.36,3.55];
  }else if(i===4||i===5){
    target=[0,-.44,0];
    eye=i===4?[5-3*u,4.65,14.8-6.8*u]:[1.98-u,4.6,7.95-1.4*u];
  }else if(i===3||i===9){
    eye=[-1.35+u,3.4,3.7-.72*u];
  }else if(i<=8){
    const z=.24*Math.sin(t*.8);
    eye=[0,4.85,z+.68];
    target=[0,0,z];
  }else{
    const z=.19*Math.cos(t*.8);
    eye=[center+.04*Math.cos(t),i===11?3.68-1.23*ease(u):2.45+.22*Math.sin(t),z+.65];
    target=[center,0,z];
  }
  camera.position.set(...eye);
  camera.lookAt(...target);
  renderer.render(scene,camera);
};
window.exposeFrame(0);
window.animationReady=true;
