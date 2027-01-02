import * as T from 'three';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import {box,mat,sphere} from './model_helpers.js';

const renderer=new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});
renderer.setSize(innerWidth,innerHeight);
renderer.shadowMap.enabled=true;
renderer.shadowMap.type=T.PCFSoftShadowMap;
renderer.toneMapping=T.ACESFilmicToneMapping;
document.body.replaceChildren(renderer.domElement);
const scene=new T.Scene(),camera=new T.PerspectiveCamera(40,innerWidth/innerHeight,.015,115);
scene.environment=new T.PMREMGenerator(renderer).fromScene(new RoomEnvironment(),.04).texture;
const sun=new T.DirectionalLight(0xffd09b,3.6);
sun.position.set(-4,6,-5);sun.castShadow=true;
sun.shadow.mapSize.set(2048,2048);
Object.assign(sun.shadow.camera,{left:-5,right:5,bottom:-5,top:5,near:.2,far:22});
sun.shadow.normalBias=.002;
const fill=new T.DirectionalLight(0x93d9ff,1.95);
fill.position.set(4,3,4);
scene.add(sun,fill,new T.HemisphereLight(0xe8f6ff,0x674332,.68));
const pi=Math.PI,TAU=2*pi,clamp=x=>T.MathUtils.clamp(x,0,1);
let seed=939;
const rand=()=>((seed=Math.imul(1664525,seed)+1013904223>>>0)/4294967296);
function group(parent,x=0,y=0,z=0){
  const o=new T.Group();parent.add(o);o.position.set(x,y,z);return o;
}
function mesh(parent,geo,m,x=0,y=0,z=0){
  const o=new T.Mesh(geo,m);o.position.set(x,y,z);o.castShadow=o.receiveShadow=true;
  parent.add(o);return o;
}
function rod(parent,r,len,m,x=0,y=0,z=0){
  const o=mesh(parent,new T.CylinderGeometry(r,r,len,64),m,x,y,z);
  o.rotation.z=pi/2;return o;
}
function hoop(parent,r,w,m,x=0){
  const o=mesh(parent,new T.TorusGeometry(r,w,12,80),m,x);
  o.rotation.y=pi/2;return o;
}
function pattern(scale){
  const data=new Uint8Array(512*512);
  for(let i=0;i<data.length;i++)data[i]=rand()*255;
  const tex=new T.DataTexture(data,512,512,T.RedFormat);
  tex.wrapS=tex.wrapT=T.RepeatWrapping;tex.repeat.set(scale,scale);
  tex.generateMipmaps=true;tex.minFilter=T.LinearMipmapLinearFilter;tex.magFilter=T.LinearFilter;
  tex.needsUpdate=true;return tex;
}
const alloy=color=>mat(color,{metalness:.77,roughness:.31});
const chrome=alloy(0xe0e9f3),iron=alloy(0x46515c),bronze=alloy(0xe19335);
const tyre=mat(0x191e25,{roughness:.87,bumpMap:pattern(3),bumpScale:.003});
const yellow=mat(0xffb000,{emissive:0x6f3500}),blue=mat(0x05bfdc,{emissive:0x005876});
const body=mat(0x96311b,{metalness:.46,roughness:.24}),glass=alloy(0x233648);
const white=mat(0xfff8df,{emissive:0x877354}),stop=mat(0xcc1609,{emissive:0x921500});
const vehicle=group(scene),shell=group(vehicle),front=group(shell,0,0,-2.24);
const half=.96,R=.43,bend=4.45;
function wheel(parent,side){
  const w=group(parent,side*half),paint=side>0?yellow:blue;
  rod(w,.406,.237,tyre);
  for(const s of [-1,1]){
    hoop(w,.345,.062,tyre,s*.084);hoop(w,.279,.018,chrome,s*.137);
    hoop(w,.326,.006,paint,s*.149);
    rod(w,.252,.03,iron,s*.13);
    for(let j=0;j<7;j++){
      const spoke=box(w,.035,.215,.043,s*.158,0,0,chrome,.011);
      const a=j*TAU/7;spoke.position.set(s*.158,.16*Math.cos(a),.16*Math.sin(a));spoke.rotation.x=a;
    }
  }
  rod(w,.078,.36,chrome);
  rod(w,.046,.369,paint);
  const tread=[];
  for(let j=0;j<54;j++)for(let k=-1;k<=1;k++){
    const a=(j+.21*(k===0))*TAU/54;
    tread.push(new T.BoxGeometry(.081,.027,.037).rotateY(k*.26).translate(k*.087,.416,0).rotateX(a));
  }
  mesh(w,mergeGeometries(tread),tyre);
  box(w,.304,.016,.066,0,.432,0,paint,.004);
  for(const s of [-1,1])box(w,.012,.161,.047,s*.154,.348,0,paint,.005);
  return w;
}
const wheels=[-1,1].map(s=>wheel(vehicle,s)),fronts=[-1,1].map(s=>wheel(front,s));
box(shell,1.61,.36,3.77,0,.225,-1.12,body,.15);
box(shell,1.94,.24,3.72,0,.46,-1.12,body,.117);
box(shell,1.65,.56,1.94,0,.753,-1.03,glass,.23);
box(shell,1.59,.108,1.78,0,1.026,-1.03,body,.052);
box(shell,1.65,.1,.13,0,.133,.795,chrome);
box(shell,1.35,.18,.044,0,.396,.748,iron);
box(shell,1.93,.058,.24,0,.6,.641,body);
box(shell,1.85,.045,.04,0,.286,.775,chrome);
box(shell,1.49,.041,.1,0,.6,.149,iron);
box(shell,1.33,.026,.049,0,1.083,-.28,chrome);
for(let j=0;j<5;j++)box(shell,1.31,.005,.018,0,.682+j*.068,-.053,iron);
for(const s of [-1,1]){
  for(const z of [-1.75,-.97,-.31])box(shell,.048,.51,.068,s*.802,.761,z,body);
  box(shell,.46,.097,.05,s*.578,.408,.789,stop);
  box(shell,.22,.052,.236,s*.97,.534,0,body);
  box(shell,.22,.052,.236,s*.97,.534,-2.24,body);
  for(let j=0;j<7;j++)box(shell,.013,.084,.008,s*(.405+j*.056),.408,.817,body);
  rod(shell,.065,.136,chrome,s*.562,.052,.713).rotation.y=pi/2;
  rod(shell,.052,.14,tyre,s*.562,.052,.718).rotation.y=pi/2;
  box(shell,.12,.054,.23,s*.96,.7,-1.73,body);
  box(shell,.17,.025,.041,s*.8,.62,.11,chrome);
}
const road=group(scene,-bend,-R),asphalt=mat(0x292e34,{bumpMap:pattern(5),bumpScale:.028});
const floor=mesh(road,new T.PlaneGeometry(85,85),mat(0x766239,{bumpMap:pattern(12),bumpScale:.04}),0,-.023);
floor.rotation.x=-pi/2;
function strip(parent,r,width,m,h,arc=TAU){
  const o=mesh(parent,new T.RingGeometry(r-width/2,r+width/2,208,1,0,arc),m,0,h);
  o.rotation.x=-pi/2;o.castShadow=false;return o;
}
strip(road,bend,3.85,asphalt,0);
for(const s of [-1,1]){
  strip(road,bend+s*1.74,.06,white,.006);
  for(let j=0;j<31;j++){
    const a=j*TAU/31,r=bend+s*2.05;
    const post=group(road,r*Math.cos(a),0,-r*Math.sin(a));post.rotation.y=a;
    box(post,.09,.49,.084,0,.22,0,iron);
    box(post,.097,.106,.09,0,.394,0,white);
  }
}
const trees=[mat(0x263d31),mat(0x656826),mat(0x964b23)];
const leaves=new T.IcosahedronGeometry(1,3);
const positions=leaves.attributes.position;
for(let j=0;j<positions.count;j++){
  const v=new T.Vector3().fromBufferAttribute(positions,j);
  v.multiplyScalar(.95+.13*Math.sin(v.x*17+v.z*13)*Math.cos(v.y*21)+.092*Math.cos(v.z*33+v.x*16));
  positions.setXYZ(j,v.x,v.y,v.z);
}
leaves.computeVertexNormals();
for(let j=0;j<95;j++){
  const a=j*2.4,r=10+rand()*17,h=1.5+rand()*4;
  const x=r*Math.cos(a),z=r*Math.sin(a);
  mesh(road,new T.CylinderGeometry(.086,.16,h,7),iron,x,h*.46,z);
  const canopy=mesh(road,leaves,trees[j%3],x,h,z);
  canopy.rotation.y=a;canopy.scale.set(1.77,1.89,1.31);
}
const tracks=[-1,1].map(s=>strip(road,bend+s*half,.111,s>0?yellow:blue,.013));
const startLine=box(road,2.3,.009,.069,bend,.018,0,white);
const ice=box(scene,1.12,.038,2.9,half,-R+.003,0,mat(0x93d1e1,{roughness:.16,bumpMap:pattern(1),bumpScale:.026}));
const witness=box(scene,3.16,.008,.06,0,-R+.025,.66,white);
const solid=rod(vehicle,.068,1.9,chrome);
const drive=group(vehicle),carrier=group(drive),shaft=group(drive);
const extension=group(vehicle);
for(const s of [-1,1])rod(extension,.044,.42,iron,s*.725);
const sides=[-1,1].map(s=>{
  const node=group(drive);
  rod(node,.058,.69,chrome,s*.618);
  rod(node,.066,.13,s<0?blue:yellow,s*.497);
  box(node,.127,.012,.021,s*.497,.067,0,white,.003);
  return node;
});
// Revolve a bevel tooth profile about local +X. All four pitch cones meet at 45 degrees.
function gear(parent,m,phase){
  const g=group(parent),points=[],indices=[],count=16;
  const profile=[[.31,.09],[.31,.276],[.279,.279],[.18,.18],[.18,.09],[.31,.09]];
  for(let i=0;i<=count*8;i++){
    const a=i*TAU/(count*8)+phase;
    const tooth=[1,1,.45,0,0,0,.45,1][i%8]-.5;
    for(let k=0;k<profile.length;k++){
      let [x,r]=profile[k];
      if(k===2||k===3){const offset=r*.148*tooth;x-=offset;r+=offset;}
      points.push(x,r*Math.cos(a),r*Math.sin(a));
      if(i&&k){
        const n=i*profile.length+k;
        indices.push(n-7,n-1,n,n-7,n,n-6);
      }
    }
  }
  const geo=new T.BufferGeometry();
  geo.setAttribute('position',new T.Float32BufferAttribute(points,3));geo.setIndex(indices);geo.computeVertexNormals();
  m.side=T.DoubleSide;
  mesh(g,geo,m);rod(g,.098,.145,m,.25);
  hoop(g,.248,.006,chrome,.311);
  return g;
}
const bevels=sides.map((node,j)=>{
  const g=gear(node,chrome,0);g.rotation.z=j?0:pi;
  hoop(g,.16,.015,j?yellow:blue,.315);return g;
});
const spiders=[-1,1].map(s=>{
  const pivot=group(carrier);pivot.rotation.z=s*pi/2;
  const g=gear(pivot,bronze,pi/16);
  sphere(g,.038,[.328,.19,0],white);
  sphere(g,.022,[.213,.2,0],white);
  return g;
});
const pin=rod(carrier,.032,.81,iron);pin.rotation.z=0;
const cage=group(carrier);
for(const s of [-1,1]){
  hoop(cage,.389,.024,iron,s*.35);
  box(cage,.758,.048,.073,0,s*.39,0,iron);
  rod(cage,.083,.061,iron,s*.36);
  for(let j=0;j<8;j++){
    const a=j*TAU/8;
    rod(cage,.019,.047,chrome,s*.356,.389*Math.cos(a),.389*Math.sin(a));
  }
}
hoop(cage,.425,.032,chrome,-.354);
for(let j=0;j<48;j++){
  const a=j*TAU/48;
  box(cage,.072,.047,.033,-.361,.455*Math.cos(a),.455*Math.sin(a),iron,.005).rotation.x=a;
}
shaft.position.set(-.508,0,-.48);
rod(shaft,.046,1.45,chrome,0,0,-.71).rotation.y=pi/2;
rod(shaft,.097,.115,iron,0,0,.015).rotation.y=pi/2;
for(let j=0;j<12;j++){
  const a=j*TAU/12;
  box(shaft,.034,.038,.11,.109*Math.cos(a),.109*Math.sin(a),.016,bronze,.004).rotation.z=a;
}
const studio=mesh(scene,new T.PlaneGeometry(60,60),mat(0x0b161e,{roughness:.4}),0,-.67);
studio.rotation.x=-pi/2;
const scenes=window.storyboard.scenes;
window.exposeFrame=t=>{
  const i=scenes.findLastIndex(s=>s.start_seconds<=t),sc=scenes[i];
  const u=clamp((t-sc.start_seconds)/sc.rendered_duration_seconds),b=i+u;
  const ease=(a,c)=>T.MathUtils.smoothstep(b,a,c);
  const cut=i===5||(i>=7&&i<=12)||i===16,slip=i>=14;
  const angle=slip?0:i<5?t*.171:(i===13?u*1.47:(t-scenes[5].start_seconds)*.245);
  const dark=cut?0x112434:slip?0x99b3c6:0xedb879;
  scene.background=new T.Color(dark);scene.fog=new T.FogExp2(dark,cut?.105:i===3?.017:.055);
  scene.environmentIntensity=cut?.82:.56;
  sun.color.setHex(slip?0xc7e6ff:0xffd09b);
  road.visible=!cut;studio.visible=cut;
  road.rotation.y=-angle;
  ice.visible=witness.visible=slip&&!cut;
  shell.visible=i<5||i===13||i===14||i===15||i===18;
  solid.visible=i<7;drive.visible=i>=7;
  extension.visible=i>=13&&!cut;
  drive.scale.setScalar(cut?1:.62);
  startLine.visible=i<5;
  for(const tr of tracks){
    tr.visible=(i<5||i===6||i===13);
    tr.geometry.setDrawRange(0,Math.floor(clamp((angle-.006)/TAU)*208)*6);
  }
  const split=.126*(1-ease(7.9,8.48));
  const caseAngle=i===5?-t*1.6:cut?(slip?-(t-sc.start_seconds)*.62:-.58*Math.max(0,t-scenes[9].start_seconds)):
                     slip?-2.9*(t-scenes[14].start_seconds):-angle*bend/R;
  const delta=slip?caseAngle:cut?-.41*Math.max(0,t-scenes[11].start_seconds):i===5||i===6?0:-angle*half/R;
  carrier.rotation.x=caseAngle;shaft.rotation.z=caseAngle*4;
  cage.visible=shaft.visible=i>=9;
  pin.visible=i>=8;
  for(let j=0;j<2;j++){
    const s=j?1:-1;
    wheels[j].rotation.x=sides[j].rotation.x=caseAngle+s*delta;
    fronts[j].rotation.x=slip?0:-angle*Math.hypot(bend+s*half,2.24)/R;
    fronts[j].rotation.y=slip?0:Math.atan2(2.24,bend+s*half);
    fronts[j].rotation.order='YXZ';
    sides[j].position.x=s*split*ease(7,7.52);
    bevels[j].visible=i>=8;
    spiders[j].visible=b>8.33;
    spiders[j].position.x=.25*(1-ease(8.33,8.93));
    spiders[j].rotation.x=-delta;
  }
  let eye=[2.5,2.1,5.5],at=[0,0,-.7];
  if(i===0)eye=[1.4-u,.93+.56*u,5.82];
  if(i===1||i===2){eye=[.48-1.6*u,6.6+2*u,3.86];at=[-.12,0,.14];}
  camera.up.set(0,1,0);
  if(i===3){
    const a=angle/2;
    at=[-bend+3.4*Math.cos(a),0,3.4*Math.sin(a)];
    eye=[at[0],17+2*u,at[2]];
    camera.up.set(Math.sin(a),0,-Math.cos(a));
  }
  if(i===4){eye=[2.34,.83+u,4.2];at=[.32,0,.24];}
  if(i===5||i===7||i===17){eye=[.63*Math.cos(t),1.17,6.42-.41*u];at=[0,0,0];}
  if(i===6){eye=[2.1,.48+u*.45,2.42];at=[.74,-.12,.06];}
  if(i===8){eye=[.39-.72*u,.64,2.93-.32*u];at=[0,0,0];}
  if(i===9){eye=[-1.41+.69*u,1.59,2.78];at=[-.26,0,-.19];}
  if(i===10||i===11||i===12||i===16){
    eye=[.49*Math.sin(t*.8),.76*Math.cos(t*.5),2.55-.26*u];at=[0,0,0];
  }
  if(i===11){
    const a=caseAngle+.72;
    eye=[.37-.68*u,2.41*Math.cos(a),2.41*Math.sin(a)];
    camera.up.set(0,Math.sin(a),-Math.cos(a));
  }
  if(i===13){eye=[.34-u,3.2+4*u,5.7];at=[0,0,0];}
  if(i===14||i===18){eye=[2.55-.6*u,1.17,5.15+u];at=[.18,0,.01];}
  if(i===15){eye=[2.31,.49,.94+u];at=[.96,-.13,0];}
  camera.position.set(...eye);camera.lookAt(...at);
  renderer.render(scene,camera);
};
window.exposeFrame(0);
window.animationReady=true;
