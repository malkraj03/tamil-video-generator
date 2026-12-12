import * as THREE from 'three';
import {mat,box,tube} from './model_helpers.js';
import {ease,installTimeline,mix} from './presentation.js';

// A single repair bench: the cassette that leaves the deck is the one we turn over.
document.body.classList.add('tape-shop');
const renderer=new THREE.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});
renderer.setSize(innerWidth,innerHeight);
renderer.toneMapping=THREE.ACESFilmicToneMapping;
document.querySelector('#stage').prepend(renderer.domElement);
const scene=new THREE.Scene();scene.background=new THREE.Color('#142528');
scene.fog=new THREE.FogExp2('#162729',.08);
const camera=new THREE.PerspectiveCamera(37,innerWidth/innerHeight,.05,30);
scene.add(new THREE.HemisphereLight('#aac9d1','#68472a',1.3));
function lamp(x,y,z,color,power) {
  const l=new THREE.PointLight(color,power);l.position.set(x,y,z);scene.add(l);
}
lamp(-1,2.8,1.4,'#ffbd74',18);lamp(1.8,1.9,-.4,'#55bed6',13);
const wood=mat('#72503b'),brass=mat('#ae8451',{metalness:.45}),black=mat('#202c2d');
const enamel=mat('#405a57',{roughness:.34}),ivory=mat('#e9d8b1');
function print(parent,text,x,y,z,w,h,paper,ink,font='bold 64px monospace') {
  const c=document.createElement('canvas');c.width=768;c.height=192;
  const ctx=c.getContext('2d');ctx.fillStyle=paper;ctx.fillRect(0,0,768,192);
  ctx.fillStyle=ink;ctx.font=font;ctx.textAlign='center';ctx.textBaseline='middle';
  ctx.fillText(text,384,96,730);
  const tex=new THREE.CanvasTexture(c);tex.colorSpace=THREE.SRGBColorSpace;
  const plane=new THREE.Mesh(new THREE.PlaneGeometry(w,h),mat('white',{map:tex}));
  plane.position.set(x,y,z);parent.add(plane);return plane;
}
box(scene,8,.15,3,0,.5,0,wood);
// Laminate grain, radio grilles, cables and a rain-streaked shop window.
for(let i=0;i<49;i++)box(scene,5,.001,.004,0,.576,-1.05+i*.05,mat(i%3?'#77543e':'#5e4232'),0);
box(scene,6,4,.12,0,2,-2,mat('#374746'));
box(scene,2.7,1.6,.08,0,2,-1.86,mat('#2c515b',{emissive:'#254a51',emissiveIntensity:.65}));
for(const x of [-1.34,0,1.34])box(scene,.055,1.7,.12,x,2,-1.77,wood);
for(const y of [1.17,2.84])box(scene,2.8,.055,.12,0,y,-1.77,wood);
const drops=[];
for(let i=0;i<50;i++) {
  const x=Math.sin(i*71.61)*1.31;
  drops.push(box(scene,.004,.04+.06*Math.abs(Math.sin(i)),.002,x,2,-1.79,mat('#729599'),0));
}
for(const side of [-1,1]) {
  box(scene,.95,.7,.47,side*1.35,.94,-.86,wood);
  for(let i=0;i<18;i++)box(scene,.016,.5,.03,side*1.35-.4+i*.044,.94,-.61,black);
}
print(scene,'MEERA RADIO WORKS',0,2.58,-1.66,1.95,.26,'#e3b06e','#392e26');
tube(scene,[[.7,.76,-.2],[1,.59,-.1],[1.25,.59,.15],[1.43,.61,-.45]],black,.014);
const deck=new THREE.Group();scene.add(deck);
box(deck,1.68,.88,.52,0,1.04,-.2,enamel,.05);
box(deck,1.57,.73,.025,0,1.04,.075,black);
box(deck,.89,.55,.025,-.22,1.09,.105,mat('#121c1b'));
print(deck,'FIELD RECORDER   /   STEREO',0,1.42,.073,1.22,.06,'#455651','#ffdb98');
for(let i=0;i<6;i++)box(deck,.155,.074,.14,-.56+i*.205,.68,.13,i===1?brass:ivory);
print(deck,'VU     -20   -10    0   +3',.51,1.19,.108,.36,.14,'#f6d29a','#48362b');
const needle=new THREE.Group();needle.position.set(.51,1.13,.118);deck.add(needle);
box(needle,.008,.099,.004,0,.049,0,black,.002);
for(let i=0;i<9;i++)box(deck,.34,.012,.01,.51,.85+i*.024,.098,brass,.004);
const tape=new THREE.Group();scene.add(tape);
box(tape,.82,.48,.092,0,0,0,mat('#a85836'),.032);
const reels=[];
for(const side of [1,-1]) {
  const face=new THREE.Group();face.rotation.y=side===1?0:Math.PI;tape.add(face);
  print(face,side===1?'A   /   AMMA':'B   /   Take 17',0,.126,.052,.72,.135,'#eee1bd','#393028',
    side===1?'bold 78px monospace':'italic 84px Georgia');
  box(face,.69,.139,.009,0,-.03,.053,black);
  for(const x of [-.206,.206]) {
    const hub=new THREE.Group();hub.position.set(x,-.03,.062);face.add(hub);reels.push(hub);
    const ring=new THREE.Mesh(new THREE.RingGeometry(.031,.059,28),ivory);hub.add(ring);
    for(let i=0;i<3;i++){
      const tooth=box(hub,.012,.084,.004,0,0,.002,brass,.003);tooth.rotation.z=i*Math.PI/3;
    }
  }
  for(const x of [-.36,.36])for(const y of [-.186,.19])
    box(face,.024,.007,.004,x,y,.054,brass,.003);
}
installTimeline(window.storyboard,(t,i,beat,p,q)=>{
  drops.forEach((d,n)=>{d.position.y=2.77-((t*(.16+.06*(n%3))+n*.37)%1.52)});
  const flip=i===0?0:i===1?ease((q-.10)/.67):1;
  const out=i===1?ease(q/.22):i===2?1-ease(q/.24):0;
  tape.position.set(-.22,1.09+.16*out,.17+.46*out);
  tape.rotation.set(.10*out,Math.PI*flip,.055*Math.sin(Math.PI*flip));
  const play=i!==1;
  // Keep the spools stationary while Meera is reading the label.
  const beats=window.storyboard.beats;
  const spoolTime=Math.min(t,beats[0].end)+Math.max(0,t-beats[2].start);
  reels.forEach(r=>{r.rotation.z=-spoolTime*2.6});
  needle.rotation.z=play?.38*Math.sin(t*9)+.15*Math.sin(t*13):.65;
  const shot=[
    [[.59,1.72,2.85],[.27,1.42,2.27],[-.05,1.27,-.09]],
    [[-.24,1.32,2.52],[-.13,1.35,2.46],[-.22,1.22,.5]],
    [[.62,1.34,2.58],[.35,1.33,2.36],[.05,1.13,.11]],
  ][i];
  const drift=ease(q);
  camera.position.set(...shot[0].map((v,j)=>mix(v,shot[1][j],drift)));
  camera.lookAt(...shot[2]);renderer.render(scene,camera);
});
