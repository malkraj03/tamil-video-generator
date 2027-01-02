import * as T from 'three';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {box,mat,sphere} from './model_helpers.js';

const {scenes} = window.storyboard;
const renderer = new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});
renderer.setSize(innerWidth,innerHeight);
document.body.replaceChildren(renderer.domElement);
const scene = new T.Scene();
scene.background = new T.Color(0x0d1a25);
const env = new T.PMREMGenerator(renderer);
scene.environment = env.fromScene(new RoomEnvironment(),.04).texture;
scene.environmentIntensity=.42;
const camera = new T.PerspectiveCamera(36,innerWidth/innerHeight,.05,100);
const key = new T.DirectionalLight(0xffe4ba,1.45);
key.position.set(4,6,4);
scene.add(key,new T.HemisphereLight(0xcbeaff,0x354053,.32));
const steel=mat(0xcddae0,{metalness:.94,roughness:.19});
const dark=mat(0x202831,{metalness:.62,roughness:.34});
const rubber=mat(0x15191e,{roughness:.83});
const enamel=mat(0xe44015,{metalness:.53,roughness:.29});
const teal=mat(0x007a92,{metalness:.54,roughness:.29});
const oil=mat(0xff9b09,{emissive:0x783000,roughness:.32});
const white=new T.MeshBasicMaterial({color:0xfff3ba});
function group(parent=scene){
  const node=new T.Group();
  parent.add(node);
  return node;
}
function cyl(parent,x,y,z,r,h,m){
  const mesh=new T.Mesh(new T.CylinderGeometry(r,r,h,64),m);
  mesh.position.set(x,y,z);
  parent.add(mesh);
  return mesh;
}
const garage=group(), body=group(), section=group(), car=group(garage);
const grid=new T.MeshBasicMaterial({color:0x183546});
for(let i=-24;i<=24;i++){
  box(section,.009,20,.01,i*.42,3,-3.8,grid);
  box(section,30,.009,.01,0,i*.42,-3.8,grid);
}
box(garage,35,.2,25,0,-.1,0,mat(0x182431));
for(let i=-6;i<=6;i++) box(garage,15,.007,.015,0,0,i*.86,dark);
box(car,14,1.74,2,0,3.84,-.6,teal,.14);
box(car,13,.32,1.96,0,2.81,-.58,dark);
box(car,13,.04,.05,0,3.18,.42,steel);
box(car,14,.075,.02,0,4.42,.42,steel);
box(car,.026,1.51,.02,.86,3.93,.42,dark);
box(car,.64,.093,.09,.35,4.18,.49,steel);
const wheel=group(car);
wheel.position.set(3.42,1.62,.92);
for(const [radius,depth,z,m] of [[1.62,.8,0,rubber],[1.18,.1,.405,steel],[1.07,.12,.42,dark],[.29,.2,.53,steel]]){
  cyl(wheel,0,0,z,radius,depth,m).rotation.x=Math.PI/2;
}
for(let k=0;k<48;k++){
  const arm=group(wheel);
  arm.rotation.z=k*Math.PI/24;
  box(arm,.123,.027,.74,0,1.618,0,rubber);
  if(k%6===0){
    box(arm,.144,.91,.1,0,.65,.54,steel);
    cyl(arm,0,.2,.65,.046,.07,dark).rotation.x=Math.PI/2;
  }
}
const ram=group(),pump=group(),handle=group();
const X=1.02;
box(scene,3.66,.19,1.24,0,.105,0,dark);
cyl(body,X,1.1,0,.65,1.87,enamel);
cyl(body,X,2.02,0,.69,.16,dark);
cyl(body,X,1.89,0,.664,.06,steel);
cyl(body,0,.68,0,.31,1.04,enamel);
cyl(body,0,1.18,0,.34,.13,dark);
cyl(ram,X,1.92,0,.31,1.28,steel);
cyl(ram,X,2.565,0,.43,.17,dark);
cyl(pump,0,1.53,0,.14,.78,steel);
handle.position.set(.41,1.92,0);
box(handle,2.15,.088,.15,-.99,0,0,steel);
box(handle,.69,.147,.2,-1.74,0,0,dark);
box(scene,.105,1.68,.14,.41,1.11,-.1,steel);
cyl(scene,.41,1.92,.025,.092,.23,enamel).rotation.x=Math.PI/2;
// Sectional training model: the two bore diameters are 1:2, areas 1:4.
const tankX=-1.17;
for(const [x,r,h] of [[tankX,.41,1.54],[0,.22,1.24],[X,.44,2.06]]){
  for(const sign of [-1,1]) box(section,.085,h-.39,.62,x+sign*(r+.042),(.39+h)/2,0,steel,.012);
  box(section,r*2,.063,.58,x,.402,0,dark);
}
box(section,3.44,.32,.36,.02,.35,-.02,steel);
box(section,2.39,.138,.11,-.08,.35,.205,oil);
for(const [x,r] of [[tankX,.15],[0,.146],[X,.17]]) box(section,r,.23,.16,x,.445,.26,oil);
const fluids=[tankX,0,X].map((x,i)=>box(section,[.81,.44,.88][i],1,.55,x,1,0,oil,.014));
const heads=[0,X].map((x,i)=>{
  const head=group(section);
  box(head,i?.88:.44,.128,.62,x,0,0,steel);
  box(head,i?.89:.45,.044,.64,x,-.048,0,dark);
  return head;
});
const valves=[-.67,.48].map(x=>{
  box(section,.48,.32,.11,x+.06,.35,.304,dark,.02);
  box(section,.48,.244,.05,x+.06,.35,.378,oil);
  for(const sign of [-1,1]) box(section,.069,.09,.11,x-.08,.35+sign*.085,.424,steel,.009);
  return sphere(section,.094,[x,.35,.445],steel);
});
const arrows=Array.from({length:5},()=>{
  const arrow=new T.Mesh(new T.ConeGeometry(.049,.113,12),white);
  section.add(arrow);
  return arrow;
});
const faces=[.22,.44].map((r,j)=>{
  const disc=cyl(section,j?X:0,1.3,.65,r,.045,j?teal:enamel);
  disc.rotation.x=Math.PI/2;
  return disc;
});
const smooth=x=>T.MathUtils.smoothstep(x,0,1);
window.exposeFrame=t=>{
  const i=Math.max(0,scenes.findLastIndex(s=>s.start_seconds<=t));
  const s=scenes[i], u=Math.min(1,(t-s.start_seconds)/s.rendered_duration_seconds);
  const v=smooth(u), exterior=i<4||i>=16;
  garage.visible=body.visible=exterior;
  section.visible=!exterior;
  // A complete push moves .36 of plunger travel but only .09 of ram travel.
  let down=0, strokes=0, intake=false, delivery=false;
  if(i<4){
    down=i===0?0:i===1?v:i===2?1-v:0;
    strokes=i===0?0:i===1?v:1;
  } else if(i<=5){
    down=i===4?1-v:v; strokes=i===4?0:v;
    intake=i===4; delivery=i===5;
  } else if(i<=7){
    down=1-smooth(((i-6)+u)/2); intake=true; strokes=1;
  } else if(i<=9){
    down=smooth(((i-8)+u)/2); strokes=1+down; delivery=true;
  } else if(i<=13){
    // The last shot repeats the same power stroke in slow motion.
    down=i===10?1-v:i===11?0:v;
    strokes=2+(i>=12?v:0); intake=i===10; delivery=i>=12;
  } else if(i<=15){
    const refill=i===14?smooth((u-.63)/.37):1;
    down=1-refill; strokes=3; intake=refill>0;
  } else {
    down=i===16?1-v:0; strokes=3;
  }
  const rise=.09*strokes;
  ram.position.y=car.position.y=rise;
  pump.position.y=-.36*down;
  handle.rotation.z=Math.atan(.36*down/.41);
  const small=1.15-.36*down, large=1.32+rise;
  heads[0].position.y=small; heads[1].position.y=large;
  faces.forEach((disc,j)=>{
    disc.visible=i===11;
    disc.position.y=T.MathUtils.lerp(j?large:small,1.75,smooth(2*u));
    disc.rotation.x=Math.PI*.5*smooth(1.75*u);
  });
  [1.45-.36*(.22/.41)**2*(strokes+1-down),small-.052,large-.052].forEach((top,j)=>{
    fluids[j].scale.y=top-.45; fluids[j].position.y=(top+.45)/2;
  });
  valves[0].position.x=-.67+(intake?.155:0);
  const outlet=i===14?1-smooth((u-.4)/.23):Number(delivery);
  valves[1].position.x=.48+.155*outlet;
  arrows.forEach((arrow,k)=>{
    const f=(t*.39+k/5)%1;
    arrow.visible=intake||delivery;
    const x=intake?tankX:0, end=intake?0:X;
    if(f<.24){
      arrow.position.set(x,T.MathUtils.lerp(intake?1.06:small-.11,.35,f/.24),.49);
      arrow.rotation.z=Math.PI;
    }else if(f<.74){
      const ax=T.MathUtils.lerp(x,end,(f-.24)/.5);
      arrow.position.set(ax,.35,.49);
      arrow.rotation.z=-Math.PI/2;
      if(valves.some(valve=>Math.abs(valve.position.x-ax)<.13)) arrow.visible=false;
    }else{
      arrow.position.set(end,T.MathUtils.lerp(.35,intake?small-.12:large-.13,(f-.74)/.26),.49);
      arrow.rotation.z=0;
    }
  });
  let tx=0,ty=.95,d=11.6,angle=.035*Math.sin(t*.56);
  if(exterior){tx=.83;ty=1.14;d=17.3-.6*Math.sin(t*.74);angle=-.12+.07*Math.cos(t*.65);}
  if(i===6||i===7){tx=-.57;ty=.56;d=6.2-.42*v;}
  if(i===8||i===9){tx=.36;ty=.56;d=8.2-.61*v;}
  if(i===11){tx=.51;ty=1.25;d=9.8-2.2*v;}
  if(i===13){tx=.51;ty=.89;d=8.3-.54*v;}
  if(i===14||i===15){tx=.51;ty=.38;d=i===14?6.55-2.73*v:3.82+1.02*v;}
  camera.position.set(tx+d*Math.sin(angle),ty+(exterior?1.22:.26),d*Math.cos(angle));
  camera.lookAt(tx,ty,0);
  renderer.render(scene,camera);
};
window.exposeFrame(0);
window.animationReady=true;
