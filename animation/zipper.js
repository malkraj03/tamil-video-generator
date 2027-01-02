import * as T from 'three';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {box,mat} from './model_helpers.js';

const renderer=new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});
renderer.setSize(innerWidth,innerHeight);
renderer.toneMapping=T.ACESFilmicToneMapping;
renderer.toneMappingExposure=.82;
renderer.shadowMap.enabled=true;
renderer.shadowMap.type=T.PCFSoftShadowMap;
document.body.replaceChildren(renderer.domElement);
const scene=new T.Scene(),camera=new T.PerspectiveCamera(36,innerWidth/innerHeight,.02,45);
scene.background=new T.Color(0x101824);
scene.environment=new T.PMREMGenerator(renderer).fromScene(new RoomEnvironment(),.04).texture;
scene.environmentIntensity=.41;
const light=new T.DirectionalLight(0xffecd0,1.65);
light.position.set(-3,4,6);
light.castShadow=true;
light.shadow.mapSize.set(2048,2048);
Object.assign(light.shadow.camera,{left:-4,right:4,bottom:-8,top:8,near:.2,far:20});
light.shadow.normalBias=.004;
scene.add(light,new T.HemisphereLight(0xe4f5ff,0x3b3946,.55));
const brass=mat(0xf0b55c,{metalness:.84,roughness:.29});
const silver=mat(0xc0d4df,{metalness:.87,roughness:.26});
const amber=mat(0xff9c23,{metalness:.55,roughness:.24,emissive:0x7a2300});
const gun=mat(0x41546b,{metalness:.72,roughness:.32});
const group=parent=>{const g=new T.Group();parent.add(g);return g;};
const smooth=x=>T.MathUtils.smoothstep(x,0,1);
const mix=T.MathUtils.lerp;
function solid(parent,shape,depth,z,material,bevel=.012){
  const geometry=new T.ExtrudeGeometry(shape,{depth,bevelSegments:3,bevelSize:bevel,
    bevelThickness:bevel,curveSegments:10});
  const mesh=new T.Mesh(geometry,material);
  mesh.castShadow=mesh.receiveShadow=true;
  mesh.position.z=z;
  parent.add(mesh);
  return mesh;
}
// A notch and a raised nib share the centreline of the closed chain.
const tooth=new T.Shape();
tooth.moveTo(-.54,-.099);
tooth.lineTo(-.077,-.099);
tooth.bezierCurveTo(-.067,-.01,.067,-.01,.077,-.099);
tooth.lineTo(.13,-.099);
tooth.lineTo(.13,.099);
tooth.lineTo(.056,.099);
tooth.bezierCurveTo(.045,.18,-.045,.18,-.056,.099);
tooth.lineTo(-.54,.099);
tooth.closePath();
const prototype=group(scene);
solid(prototype,tooth,.16,-.08,brass);
box(prototype,.22,.265,.205,-.45,0,0,brass,.036);
box(prototype,.035,.167,.012,-.39,0,.104,brass,.006);
scene.remove(prototype);
const teeth=[];
for(let n=-39;n<=39;n++){
  const g=prototype.clone();
  const side=n%2===0?-1:1;
  g.scale.x=-side;
  for(const m of g.children)m.material=side<0?brass:silver;
  scene.add(g);
  teeth.push({g,n,side});
}
// Build the woven tape and stitching as a single moving surface per side.
const swatch=document.createElement('canvas');
swatch.width=swatch.height=512;
const ctx=swatch.getContext('2d');
ctx.fillStyle='#113347';ctx.fillRect(0,0,512,512);
for(let i=0;i<512;i+=6){
  ctx.fillStyle='#1e4758';ctx.fillRect(i,0,3,512);
  ctx.fillStyle='#081a3060';ctx.fillRect(0,i,512,3);
}
for(const x of [8,28,160,196]){
  ctx.fillStyle='#0b2032';ctx.fillRect(x-4,0,9,512);
  ctx.fillStyle=x<100?'#477085':'#e8b168';
  for(let j=0;j<512;j+=32)ctx.fillRect(x-2,j,4,23);
}
const weave=new T.CanvasTexture(swatch);
weave.colorSpace=T.SRGBColorSpace;
weave.wrapS=weave.wrapT=T.RepeatWrapping;
weave.repeat.set(2,10);
weave.anisotropy=4;
const tapes=[-1,1].map(side=>{
  const m=new T.Mesh(new T.PlaneGeometry(4,20,16,200),mat(0xffffff,{
    side:T.DoubleSide,map:weave,bumpMap:weave,bumpScale:.008,roughness:.94}));
  m.receiveShadow=true;
  scene.add(m);
  return {side,pos:m.geometry.attributes.position};
});
const slider=group(scene),cap=group(slider);
const shell=new T.Shape();
shell.moveTo(-.62,-1.12);shell.lineTo(.62,-1.12);
shell.bezierCurveTo(.58,.3,1.26,.35,1.26,1.03);
shell.quadraticCurveTo(1.26,1.24,1.04,1.24);
shell.lineTo(-1.04,1.24);shell.quadraticCurveTo(-1.26,1.24,-1.26,1.03);
shell.bezierCurveTo(-1.26,.35,-.58,.3,-.62,-1.12);
solid(slider,shell,.08,-.24,gun,.026);
solid(cap,shell,.09,.165,gun,.03);
const wedge=new T.Shape();
wedge.moveTo(0,.02);
wedge.bezierCurveTo(-.09,.26,-.45,.78,-.45,1.04);
wedge.bezierCurveTo(-.45,1.26,.45,1.26,.45,1.04);
wedge.bezierCurveTo(.45,.78,.09,.26,0,.02);
const diamond=solid(slider,wedge,.3,-.15,brass,.014);
for(const side of [-1,1]){
  const path=[];
  for(let j=0;j<=50;j++){
    const y=-1.09+j*.044;
    path.push(new T.Vector3(side*(.594+.64*smooth((y+.47)/1.62)),y,.126));
  }
  const rim=new T.Mesh(new T.TubeGeometry(new T.CatmullRomCurve3(path),50,.044,10,false),silver);
  slider.add(rim);
}
for(const y of [-.45,.76])box(cap,.27,.18,.33,0,y,.38,gun);
box(cap,.28,1.38,.14,0,.15,.56,gun,.05);
const pull=group(cap);
pull.position.set(0,.08,.41);
const tab=new T.Shape();
tab.moveTo(-.33,.3);tab.lineTo(.33,.3);tab.lineTo(.42,-1.48);
tab.bezierCurveTo(.42,-1.98,-.42,-1.98,-.42,-1.48);tab.closePath();
const hole=new T.Path();
hole.moveTo(-.218,.15);hole.lineTo(-.25,-1.41);
hole.bezierCurveTo(-.25,-1.72,.25,-1.72,.25,-1.41);
hole.lineTo(.218,.15);hole.closePath();
tab.holes.push(hole);
solid(pull,tab,.087,-.04,brass,.034);
const {scenes}=window.storyboard;
window.exposeFrame=t=>{
  const i=Math.max(0,scenes.findLastIndex(s=>s.start_seconds<=t)),s=scenes[i];
  const u=(t-s.start_seconds)/s.rendered_duration_seconds;
  const phase=(a,b)=>smooth((t-scenes[a].start_seconds)/(scenes[b].start_seconds-scenes[a].start_seconds));
  const lift=phase(11,12)-(i===14?smooth((u-.2)*2.5):0);
  const sliderY=2.3+2.6*phase(0,2)-7.9*phase(2,3)+8.7*phase(3,5)
    -5.7*phase(10,11)+2.35*phase(11,13)-4.7*phase(13,14)+(i===14?6*smooth(u):0);
  slider.position.y=sliderY;
  pull.rotation.z=.18*Math.sin(t*2.7);
  pull.rotation.x=-.2-.12*Math.sin(t*4);
  cap.position.set(3.8*lift,0,.86*lift);
  cap.visible=lift<.99;
  diamond.material=i===13?amber:brass;
  const apart=phase(5,6)-(i===9?smooth(u*1.55):i>9?1:0);
  const tug=i<2?.23*Math.sin(t*3.1)**2:0;
  const spread=y=>.64*smooth((y-sliderY+.47)/1.62)+.48*apart;
  for(const {side,pos} of tapes){
    for(let j=0;j<pos.count;j++){
      const y=pos.getY(j),v=(j%17)/16;
      pos.setX(j,side*(.47+4*v+spread(y)+tug*(1-Math.exp(-v*6))));
      pos.setZ(j,-.036+v*.13*Math.sin(y*2+v*13+tug*6));
    }
    pos.needsUpdate=true;
  }
  for(const {g,n,side} of teeth){
    const y=n*.24,focus=n===0;
    const height=focus ? .4*(phase(5,6)-phase(6,7)) : 0;
    g.position.set(side*spread(y),y,height);
    g.rotation.set(focus ? .37*Math.sin(t*2)*height : 0,0,0);
    const color=focus&&i>=5&&i<=9?amber:side<0?brass:silver;
    for(const m of g.children)m.material=color;
  }
  let x=0,y=0,d=10,pan=.2*Math.sin(t*.72),tilt=.25;
  if(i<2){y=sliderY-1.48;d=12.5-1.6*phase(0,2);}
  else if(i<4){y=sliderY+.15;d=11.6+.7*Math.cos(t);}
  else if(i===4){y=3.7*(1-smooth(u));d=10-4.2*smooth(u);}
  else if(i<=6){x=-.7*apart;d=5.8-3.12*apart+.18*Math.sin(t*2);tilt=.38*Math.sin(t*1.6);}
  else if(i<=9){d=5.65-2.7*phase(9,10);tilt=.12;pan=.11*Math.sin(t*1.4);y=.07*Math.cos(t*2);}
  else if(i===10){y=sliderY*smooth(u);d=3+8.6*smooth(u);}
  else {y=sliderY+.12-(i===14?2.1*smooth(u):0);d=11.6-3.2*phase(11,12)+3.4*(i===14?smooth(u):0);tilt=.18;}
  camera.position.set(x+d*pan,y-d*tilt,d);
  camera.lookAt(x,y,0);
  renderer.render(scene,camera);
};
window.exposeFrame(0);
window.animationReady=true;
