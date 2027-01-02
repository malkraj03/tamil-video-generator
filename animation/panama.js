import * as T from 'three';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {box,mat,cylinder} from './model_helpers.js';

const renderer=new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});
renderer.setSize(innerWidth,innerHeight);
renderer.shadowMap.enabled=true;
renderer.shadowMap.type=T.PCFSoftShadowMap;
renderer.toneMapping=T.ACESFilmicToneMapping;
renderer.toneMappingExposure=.96;
document.body.replaceChildren(renderer.domElement);
const scene=new T.Scene(),camera=new T.PerspectiveCamera(37,innerWidth/innerHeight,.05,150);
scene.background=new T.Color(0xffe4bc);
scene.fog=new T.FogExp2(0xe9ddc4,.018);
scene.environment=new T.PMREMGenerator(renderer).fromScene(new RoomEnvironment(),.04).texture;
scene.environmentIntensity=.37;
const sun=new T.DirectionalLight(0xffdfad,2.6);
sun.position.set(-7,12,6);
sun.castShadow=true;
sun.shadow.mapSize.set(2048,2048);
Object.assign(sun.shadow.camera,{left:-10,right:10,bottom:-11,top:11,near:.3,far:40});
sun.shadow.normalBias=.009;
scene.add(sun,new T.HemisphereLight(0xc9eaff,0x6c8089,1.04));
function group(parent=scene){
  const node=new T.Group();
  parent.add(node);
  return node;
}
const stone=mat(0xb3ad9f),chalk=mat(0xf8f3df),navy=mat(0x13283b);
const iron=mat(0x345365,{metalness:.55}),yellow=mat(0xffb419,{emissive:0x733300});
const glass=mat(0x184564,{metalness:.4,roughness:.17});
const lit=c=>new T.MeshBasicMaterial({color:c,toneMapped:false});
const stripe=lit(0xffd133),foam=lit(0xacfcff);
const mix=T.MathUtils.lerp,ease=u=>T.MathUtils.smoothstep(u,0,1);
const moving=[];
// A solid section face makes the relative levels legible even from directly ahead.
function water(parent,x,z,w,d,floor,colour){
  const pool=group(parent);
  pool.position.set(x,floor,z);
  const body=box(pool,w,1,d,0,.5,0,mat(colour,{roughness:.26,metalness:.13}),.004);
  body.castShadow=false;
  const line=box(pool,w,.026,.016,0,1,d/2,foam,.002);
  const geo=new T.PlaneGeometry(w,d,Math.ceil(w*10),Math.min(96,Math.ceil(d*9)));
  geo.rotateX(-Math.PI/2);
  const top=new T.Mesh(geo,mat(colour,{roughness:.16,metalness:.28}));
  top.receiveShadow=true;
  pool.add(top);
  moving.push(geo);
  return h=>{
    const depth=h-floor;
    body.scale.y=depth;
    body.position.y=depth/2;
    top.position.y=line.position.y=depth;
  };
}
const colours=[0xd25c32,0xa2c6c7,0xc2964e,0x216277,0x923927].map(c=>mat(c));
function freighter(paint){
  const ship=group(),hull=mat(paint,{metalness:.24,roughness:.4});
  const outline=new T.Shape();
  outline.moveTo(-.82,2.55);
  outline.lineTo(-.82,-1.48);
  outline.quadraticCurveTo(-.8,-2.36,0,-2.85);
  outline.quadraticCurveTo(.8,-2.36,.82,-1.48);
  outline.lineTo(.82,2.55);
  outline.closePath();
  for(const [base,height,m] of [[-.46,.48,navy],[.02,.54,hull],[.56,.04,chalk]]){
    const mesh=new T.Mesh(new T.ExtrudeGeometry(outline,{depth:height,bevelSize:.012,bevelThickness:.012,bevelSegments:2}),m);
    mesh.rotation.x=-Math.PI/2;
    mesh.position.y=base;
    mesh.castShadow=mesh.receiveShadow=true;
    ship.add(mesh);
  }
  for(let row=0;row<4;row++)for(let col=0;col<4;col++){
    const layers=2+((row+col)%3===0?1:0);
    for(let k=0;k<layers;k++){
      const x=(col-1.5)*.378,y=.732+k*.265,z=-1.14+row*.81;
      box(ship,.36,.248,.77,x,y,z,colours[(row*3+col+k*2)%5],.011);
      if(k===layers-1)for(let r=-1;r<=1;r++)
        box(ship,.022,.009,.72,x+r*.083,y+.126,z,colours[(row*3+col+k*2)%5],.002);
    }
  }
  box(ship,1.13,.93,.65,0,1.07,-1.98,chalk);
  box(ship,1.6,.25,.71,0,1.59,-1.98,glass);
  box(ship,1.66,.062,.77,0,1.74,-1.98,chalk);
  for(let j=-4;j<=4;j++)box(ship,.025,.24,.73,j*.17,1.59,-1.98,chalk);
  box(ship,.055,.55,.055,0,2,-1.98,iron);
  box(ship,.51,.036,.04,0,2.19,-1.98,chalk);
  for(const x of [-.32,.32]){
    const post=cylinder(ship,.07,.17,iron);post.position.set(x,.7,2.06);
    box(ship,.19,.045,.19,x,.798,2.06,navy);
  }
  return ship;
}
const red=freighter(0xd8321b),blue=freighter(0x0066ee);
blue.rotation.y=Math.PI;
const lockX=-1.83,low=1.1,step=.9,high=low+5*step;
const chamber=water(scene,lockX,0,2.78,8,.08,0x078ca8);
const lower=group(),lowerGate=group(lower),upperGate=group();
water(lower,lockX,16.26,2.78,24,.08,0x067792)(low);
water(scene,lockX,-16.26,2.78,24,.08,0x117b92)(high);
box(scene,3.3,.29,8.2,lockX,-.075,0,iron);
for(const [gate,z] of [[lowerGate,4.13],[upperGate,-4.13]]){
  gate.position.z=z;
  box(gate,2.85,5.87,.22,0,2.95,0,iron);
  for(let j=0;j<12;j++)box(gate,2.87,.078,.28,0,.26+j*.49,0,navy);
  for(const x of [-1.28,0,1.28])box(gate,.1,5.86,.3,x,2.95,0,iron);
  box(gate,2.86,.1,.31,0,5.94,0,yellow);
}
const rails=group();
for(const side of [-1,1]){
  const x=lockX+side*1.56;
  box(scene,.33,6,8.04,x,3,0,stone);
  box(scene,.33,6,24,x,3,-16.26,stone);
  box(lower,.33,1.55,24,x,.775,16.26,stone);
  box(rails,.35,.12,8.04,x,6,0,iron);
  for(let j=-5;j<=5;j++){
    box(rails,.05,.33,.05,x,6.21,j*.74,yellow);
    box(scene,.34,.065,.075,x,3,j*.74,navy);
  }
  box(rails,.047,.055,7.46,x,6.38,0,yellow);
  for(let j=0;j<11;j++)box(scene,.29,.035,.036,x,.65+j*.45,4.04,j%2?chalk:iron);
}
const basins=[],channels=[],pools=group();
const goldLine=box(scene,6.56,.055,.05,0,low+2*step,4.31,stripe);
for(let j=0;j<3;j++){
  const x=.58+j*1.28,base=low+(3-j)*step-.39;
  box(pools,1.24,base,8,x,base/2,0,stone);
  for(const edge of [-.59,.59])box(pools,.1,1.46,8,x+edge,base+.73,0,stone);
  box(pools,1.22,1.46,.12,x,base+.73,-3.94,stone);
  basins.push(water(pools,x,0,1.08,7.99,base,0x08b3ad));
  const passage=group(pools);
  const y=base+.17;
  const left=-1.23;
  box(passage,x-left,.18,.1,(x+left)/2,y,4.11,navy);
  box(passage,x-left,.094,.04,(x+left)/2,y,4.18,mat(0x078990));
  const intake=j===2?low-.22:y;
  if(j===2){
    box(passage,.18,y-intake+.16,.11,left,(y+intake)/2,4.11,navy);
    box(passage,.09,y-intake+.08,.04,left,(y+intake)/2,4.18,mat(0x078990));
  }
  const dots=Array.from({length:8},()=>box(passage,.123,.075,.03,0,y,4.24,foam,.014));
  channels.push({passage,left,x,dots,intake,y});
}
// A low approach and a higher lake supply account for the part not reused.
const sea=group(scene);
water(sea,0,0,100,95,-1,0x155065)(-.29);
for(let k=0;k<52;k++){
  const x=((k*37)%53)-26,z=-12-Math.sin(k*9)*6;
  const peak=new T.Mesh(new T.ConeGeometry(4.3,8+4*Math.sin(k),9),mat(k%2?0x365e50:0x214d4a));
  peak.position.set(x,.3,z);
  if(Math.abs(x-lockX)>6)scene.add(peak);
}
for(let k=0;k<32;k++){
  const ridge=new T.Mesh(new T.DodecahedronGeometry(1),mat(k%2?0x2e6352:0x426c60));
  ridge.scale.set(7,6+4*Math.cos(3*k),6);
  ridge.position.set((k%16-8)*5,0,-37-6*Math.sin(k));
  scene.add(ridge);
}
for(const x of [-6.1,6.45]){
  box(scene,3.5,1,19,x,.1,-3,stone);
  for(let k=0;k<11;k++){
    const trunk=cylinder(scene,.068,1.6,iron);
    trunk.position.set(x+Math.sin(k*3),1.4,k*1.5-11);
    const leaves=new T.Mesh(new T.DodecahedronGeometry(.76),mat(k%2?0x5d883c:0x34795b));
    leaves.position.copy(trunk.position);leaves.position.y=2.25;scene.add(leaves);
  }
  box(scene,1.66,3.74,2.9,x,2.47,-2,chalk);
  box(scene,2.16,.7,3.22,x,4.64,-2,glass);
  box(scene,2.28,.14,3.36,x,5.06,-2,iron);
}
const {scenes}=window.storyboard;
window.exposeFrame=t=>{
  const i=Math.max(0,scenes.findLastIndex(s=>s.start_seconds<=t));
  const u=(t-scenes[i].start_seconds)/scenes[i].rendered_duration_seconds;
  const progress=(a,b)=>ease((i+u-a)/(b-a));
  // Idealised equal-area model. The three stores take one fifth each; the
  // remaining two fifths leave via the lower approach and enter from above.
  const p=i<1?10*u:i<2?5*u:i<3?5+5*u:i<4?0:i<7?5*progress(4,6):
    i<8?0:i<9?2*u:i<11?2+progress(9,10.88):i<13?3+2*progress(11,12.35):
    i<15?5:i<16?5+u:i<17?6+4*u:10;
  const descending=p<5;
  const h=low+step*Math.abs(5-p);
  chamber(h);
  for(let j=0;j<3;j++){
    const filled=T.MathUtils.clamp(p-j,0,1)-T.MathUtils.clamp(p-(7-j),0,1);
    basins[j](low+(3-j+filled)*step);
    const {passage,left,x,dots,intake,y}=channels[j];
    passage.visible=(p>j&&p<j+1)||(p>7-j&&p<8-j);
    dots.forEach((dot,k)=>{
      const v=(k/8+t*.57)%1;
      const travel=(descending?v:1-v)*(x-left+y-intake);
      dot.position.x=left+Math.max(0,travel-(y-intake));
      dot.position.y=Math.min(y,intake+travel);
      dot.rotation.z=travel<y-intake?Math.PI/2:0;
    });
  }
  const section=i<3||(i>=7&&i<=16&&i!==13&&!(i===12&&u>.37));
  lower.visible=!section;
  pools.visible=i===2||i>=7;
  goldLine.visible=i>=10&&i<=15&&section;
  goldLine.position.y=low+step*(i===10?p-1:2);
  goldLine.scale.x=i===10?Math.max(.01,ease(u)):1;
  goldLine.position.x=3.28*(1-goldLine.scale.x);
  lowerGate.position.x=lockX+3.02*(progress(12.34,12.52)-progress(13.73,14));
  upperGate.position.x=lockX+3.02*(1-progress(3.66,4)+progress(17,17.3));
  red.visible=i===0?u<.5:i!==2&&i<13;
  blue.visible=!red.visible;
  red.position.set(lockX,h,i===3?-7.4*(1-progress(3,3.65)):9*progress(12.52,13));
  blue.position.set(lockX,h,i<3?0:8.4*(1-progress(13,13.72))-8*progress(17.3,18));
  let aim=[lockX,h+.4,0],eye=[lockX+5.5,10.7,10];
  if(i===0||i===1||i===2){
    aim=[lockX,3.65,2.8];eye=[lockX+.8*Math.cos(t*.75),6.9,16.15];
    if(i===2){aim=[.1,3.65,1];eye=[1.45,8.8,22.7];}
  }else if(i===3){aim=[lockX,5.55,red.position.z*.7];eye=[lockX+3,12.6,9.8+u];}
  else if(i===4){aim=[lockX,4.2,0];eye=[lockX+2.1-2*u,12.6,11];}
  else if(i===5||i===6){aim=[lockX,3,-1];eye=[lockX+2.7*Math.sin(t*.5),16.5,9.3+u];}
  else if(i===7){aim=[.1,3.3,0];eye=[4.1-3*u,13-5*u,19.9];}
  else if(!section){aim=[lockX,2.45,0];eye=[lockX+2.7*Math.cos(t),13.5,11.8];}
  else {
    aim=[.14,3.4,2.5];eye=[.14,6.4,24.2];
    if(i===14){
      const focus=.5-.5*Math.cos(2*Math.PI*u);
      aim[1]-=.9*focus;
      eye[1]-=.9*focus;
      eye[2]-=1.15*focus;
    }
  }
  if(i===17){aim=[lockX,5.7,blue.position.z*.7];eye=[lockX-4.2*u,12.3,10.7];}
  camera.position.set(...eye);
  camera.lookAt(...aim);
  for(const geo of moving){
    const pos=geo.attributes.position;
    for(let n=0;n<pos.count;n++){
      const x=pos.getX(n),z=pos.getZ(n);
      pos.setY(n,.016+.009*Math.sin(7*x+2*t+5*z)+.008*Math.cos(11*z-3*t+x));
    }
    pos.needsUpdate=true;
    geo.computeVertexNormals();
  }
  renderer.render(scene,camera);
};
window.exposeFrame(0);
window.animationReady=true;
