import * as T from 'three';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {box,mat,cylinder,segment} from './model_helpers.js';

const renderer=new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});
renderer.setSize(innerWidth,innerHeight);
renderer.toneMapping=T.ACESFilmicToneMapping;
renderer.shadowMap.enabled=true;
renderer.shadowMap.type=T.PCFSoftShadowMap;
document.body.replaceChildren(renderer.domElement);
const scene=new T.Scene(),cam=new T.PerspectiveCamera(38,innerWidth/innerHeight,.04,160);
scene.environment=new T.PMREMGenerator(renderer).fromScene(new RoomEnvironment(),.04).texture;
scene.environmentIntensity=.42;
scene.background=new T.Color(0xffddae);
scene.fog=new T.FogExp2(0xf3debd,.022);
const sun=new T.DirectionalLight(0xffdda9,2.9);
sun.position.set(-9,13,4);
sun.castShadow=true;
sun.shadow.mapSize.set(2048,2048);
Object.assign(sun.shadow.camera,{left:-16,right:16,top:13,bottom:-13,near:.1,far:42});
sun.shadow.normalBias=.008;
scene.add(sun,new T.HemisphereLight(0xbce6ff,0x445461,1.16));
const V=T.Vector3,lerp=T.MathUtils.lerp,smooth=u=>T.MathUtils.smoothstep(u,0,1);
const steel=mat(0x496776,{metalness:.48}),road=mat(0x38414b),stone=mat(0xb3aaa0);
const black=mat(0x132331),white=mat(0xede8d9),glass=mat(0x164566,{metalness:.4});
const red=mat(0xb53221),gold=mat(0xf0a129),teal=mat(0x15817c);
const glow=color=>new T.MeshBasicMaterial({color,toneMapped:false});
const amber=glow(0xffb713),cyan=glow(0x84ffff),foam=glow(0xe3ffff);
function group(parent=scene,x=0,y=0,z=0){
  const node=new T.Group();node.position.set(x,y,z);parent.add(node);return node;
}
function beam(g,a,b,m=steel,r=.045){
  const part=cylinder(g,r,1,m);
  segment(part,new V(...a),new V(...b));
  return part;
}
// A continuous truss over the main passage, with a lower approach beside it.
const centre=group(),debris=group(),cars=group(),harbour=group();
function deck(g,x,w,y){
  box(g,w,.17,1.32,x,y,0,road);
  for(const sign of [-1,1]){
    box(g,w,.22,.095,x,y+.06,sign*.63,stone);
    box(g,w,.18,.08,x,y-.16,sign*.5,steel);
  }
  for(let j=0;j<w-.6;j+=.8)box(g,.39,.012,.035,x-w/2+j+.29,y+.09,0,white,.004);
}
function truss(g,w,n){
  deck(g,0,w,0);
  const height=x=>.55+1.6*(2*x/w)**2;
  for(let j=0;j<=n;j++){
    const x=w*(j/n-.5),next=x+w/n;
    beam(g,[x,height(x),-.75],[x,height(x),.75]);
    for(const z of [-.75,.75]){
      beam(g,[x,-.37,z],[x,height(x),z]);
      if(j===n)continue;
      beam(g,[x,height(x),z],[next,height(next),z],steel,.068);
      beam(g,[x,-.37,z],[next,-.37,z],steel,.065);
      beam(g,[x,j%2?-.37:height(x),z],[next,j%2?height(next):-.37,z]);
    }
  }
}
centre.position.y=4.15;
truss(centre,11,14);
for(const side of [-1,1]){
  for(let j=0;j<4;j++){
    const x=side*(5.5+5.5*j),y=4.15-j*.46;
    const pier=group(j===0&&side===1?centre:scene,x,j===0&&side===1?-4.15:0);
    box(pier,.77,4.4,2.26,0,-1.75,0,stone);
    for(const z of [-.53,.53])box(pier,.42,y-.49,.44,0,(y-.49)/2,z,stone);
    box(pier,.72,.32,1.74,0,y-.4,0,stone);
    const span=group(scene,x+side*2.75,y-.23);
    span.rotation.z=-side*Math.atan(.46/5.5);
    deck(span,0,5.55,0);
    for(const z of [-.52,.52]){
      box(span,5.5,.4,.13,0,-.32,z,steel);
      for(let k=-4;k<=4;k++)box(span,.04,.42,.18,k*.57,-.31,z,steel,.008);
    }
  }
}
for(let j=0;j<13;j++){
  const car=group(cars);
  box(car,.56,.15,.23,0,.1,0,[red,white,gold,black][j%4]);
  box(car,.32,.105,.21,0,.217,0,glass);
  for(const x of [-.19,.19])box(car,.089,.076,.252,x,.043,0,black);
}
for(const side of [-1,1]){
  const broken=group(debris,side*2.65,side===1?.69:1.78,side*.42);
  truss(broken,side===1?5.73:7.18,7);
  broken.rotation.set(.14*side,.14*side,side*(side===1?.41:.66));
}
for(let j=0;j<25;j++){
  const h=1.6+2.7*Math.cos(7*j)**2;
  box(harbour,2.45,h,3,3*j-36,h/2-.1,-30+Math.sin(j)*2,mat(0x536570));
}
for(const x of [-18,-13,-9,5,10,15]){
  const crane=group(harbour,x,0,-21);
  for(const dx of [-.82,.82])beam(crane,[dx,0,0],[dx*.6,6,0],gold,.12);
  box(crane,2.7,.34,1.1,0,4.6,0,gold);
  beam(crane,[-1.9,5,0],[3.8,6.8,0],gold,.15);
  beam(crane,[0,7.6,0],[3.8,6.8,0],black,.03);
  beam(crane,[0,4.6,0],[0,7.6,0],gold,.1);
  beam(crane,[3.4,6.66,0],[3.4,3.5,0],black,.026);
}
function ship(kind,length,width,paint){
  const g=group(),big=kind==='cargo',barge=kind==='barge';
  const w=width/2,l=length/2,h=big ? .68 : barge ? .23 : .36;
  const outline=new T.Shape();
  outline.moveTo(-w,l);outline.lineTo(-w,-l*.63);
  outline.quadraticCurveTo(-w,-l,0,-l);
  outline.quadraticCurveTo(w,-l,w,-l*.63);outline.lineTo(w,l);outline.closePath();
  for(const [y,d,m] of [[big?-1.08:-.39,big?1.09:.4,red],[.01,h,paint],[h+.01,.044,stone]]){
    const mesh=new T.Mesh(new T.ExtrudeGeometry(outline,{depth:d,bevelSegments:2,bevelSize:.014,bevelThickness:.014}),m);
    mesh.rotation.x=-Math.PI/2;mesh.position.y=y;mesh.castShadow=mesh.receiveShadow=true;g.add(mesh);
  }
  if(barge){
    for(let j=-2;j<=2;j++)box(g,width*.84,.11,.61,0,h+.1,j*.75,steel,.02);
    for(const x of [-.18,.18])beam(g,[x,h+.21,-1.85],[x,h+.21,1.85],gold,.038);
    for(const x of [-w,w])box(g,.04,.15,length*.83,x,h+.11,-l*.12,white);
  }else{
    const a=big?1.45:.72,z=big?-l*.74:-.15;
    box(g,a,a*.78,.69,0,h+a*.41,z,white);
    box(g,a*1.21,.19,.72,0,h+a*.8,z,glass);
    box(g,a*1.26,.065,.8,0,h+a*.8+.13,z,white);
    for(let j=-3;j<=3;j++)box(g,.023,.19,.74,j*a*.17,h+a*.8,z,white);
    beam(g,[0,h+a*.8,z],[0,h+a*.8+.52,z],steel,.027);
    if(big){
      const paints=[red,gold,teal,white,steel];
      for(let j=0;j<5;j++)for(let k=0;k<4;k++)for(let r=0;r<2+(j+k)%2;r++)
        box(g,.416,.295,.829,(k-1.5)*.44,h+.215+r*.32,-1.47+j*.89,paints[(j*3+k+r)%5],.012);
    }else{
      for(const x of [-w,w])for(const a of [-.67,0,.58]){
        const tyre=new T.Mesh(new T.TorusGeometry(.104,.041,8,20),black);
        tyre.rotation.y=Math.PI/2;tyre.position.set(x,.17,a);g.add(tyre);
      }
      box(g,.86,.33,.13,0,.35,l,black);
    }
  }
  return g;
}
const cargo=ship('cargo',6.6,1.92,black),survey=ship('survey',2.08,1.1,gold);
const convoy=group(),tug=ship('tug',2.25,1.2,teal),barge=ship('barge',4.7,1.54,black);
convoy.add(tug,barge);barge.position.z=3.49;
const waterGeo=new T.PlaneGeometry(94,88,190,176);
waterGeo.rotateX(-Math.PI/2);
const water=new T.Mesh(waterGeo,mat(0x075367,{roughness:.23,metalness:.21,transparent:true,side:T.DoubleSide}));
water.receiveShadow=true;scene.add(water);
const bed=group();
box(bed,80,.5,66,0,-3.42,0,mat(0x415b58));
for(let j=0;j<130;j++){
  const x=-14+12*(.5+.5*Math.cos(j*13.2)),z=12*Math.sin(j*32.3);
  const rock=new T.Mesh(new T.DodecahedronGeometry(.25+.29*Math.sin(j)**2),stone);
  rock.position.set(x,-3.12,z);bed.add(rock);
}
const lane=-8.25;
const sonar=group();
for(let j=-6;j<=6;j++)beam(sonar,[0,-.41,0],[j*.32,-3.1,0],cyan,.013);
const guides=group();
for(const x of [-2,2])for(let j=0;j<10;j++)
  box(guides,.058,.04,.92,x,.08,j*1.85-8.8,amber);
guides.position.x=lane;
const buoys=group();
for(const sign of [-1,1])for(const z of [-6,-2,2,6,10]){
  const buoy=group(buoys,lane+sign*1.66,0,z);
  const body=cylinder(buoy,.142,.27,sign<0?red:teal);
  body.position.y=.075;
  box(buoy,.052,.38,.052,0,.34,0,white);
  box(buoy,.085,.085,.085,0,.55,0,amber);
}
const gauge=group(scene,lane,0,1.35);
const width=box(gauge,4.64,.048,.048,0,1.67,0,amber);
const height=box(gauge,.06,3.35,.06,0,1.69,0,amber);
const depth=box(gauge,.06,3,.06,0,-1.52,0,cyan);
const wakes=group();
for(const s of [-1,1])for(let j=0;j<19;j++){
  const dash=box(wakes,.044,.025,.25,s*(.63+j*.055),.052,-1.22-j*.2,foam,.011);
  dash.rotation.y=-s*.25;
}
const {scenes}=window.storyboard;
window.exposeFrame=t=>{
  const i=Math.max(0,scenes.findLastIndex(s=>s.start_seconds<=t)),s=scenes[i];
  const u=(t-s.start_seconds)/s.rendered_duration_seconds;
  const phase=(a,b)=>smooth((i+u-a)/(b-a));
  const intact=i<3||(i===3&&u<.69);
  centre.visible=cars.visible=intact;debris.visible=!intact;
  cars.children.forEach((car,j)=>{
    const x=((j*3.2+t*2.8)%39-19.5)*(j%2?1:-1);
    car.position.set(x,4.24-Math.max(0,Math.abs(x)-5.5)*.46/5.5,j%2?.31:-.31);
  });
  cargo.visible=i<=6||i>=12;
  cargo.position.set(i<3?0:5.14,.029*Math.sin(t*2),i<3?-6.1+t*.87:i===3?lerp(-10,-3.39,smooth(u/.69)):-3.39);
  survey.visible=i>=7&&i<=11;
  survey.position.set(lane,.026*Math.sin(t*2.4),i===9?lerp(-3.8,4,u):i===7?lerp(-3,1,u):i===8?1+u:1.1);
  sonar.visible=i===9;
  sonar.position.copy(survey.position);sonar.rotation.y=.22*Math.sin(t*3);
  convoy.visible=i>=13;
  convoy.position.set(lane,.028*Math.sin(2*t),lerp(-9.6,6.7,(i+u-13)/3));
  wakes.visible=convoy.visible;wakes.position.copy(convoy.position);
  wakes.scale.z=1+.065*Math.sin(6*t);
  guides.visible=i===12;guides.scale.z=.08+.92*smooth(u);
  buoys.visible=i>=12;buoys.position.y=.047*Math.sin(2.3*t);
  const cut=phase(7.32,7.95)-phase(10.19,10.84);
  bed.visible=cut>0;
  water.material.opacity=1-.86*cut;
  scene.fog.color.setHex(0xf3debd).lerp(new T.Color(0x166376),cut);
  scene.background.copy(scene.fog.color);
  const pos=waterGeo.attributes.position;
  for(let k=0;k<pos.count;k++){
    const x=pos.getX(k),z=pos.getZ(k);
    pos.setY(k,.031*Math.sin(x*3+z*4+t*2.7)+.023*Math.cos(z*3-t*2+x*.7));
  }
  pos.needsUpdate=true;waterGeo.computeVertexNormals();
  gauge.visible=i===8||i===10||i===11;
  width.visible=i===11&&u>.46;height.visible=i===10||i===11;
  depth.visible=i===8||i===10;
  width.scale.x=Math.max(.001,smooth((u-.46)*2));
  height.scale.y=i===10?Math.max(.001,smooth(u)):1;
  height.position.y=1.69*height.scale.y;
  depth.scale.y=i===8?Math.max(.001,smooth(u*1.5)):1;
  depth.position.y=-1.52*depth.scale.y;
  let eye,at;
  if(i===0){eye=[3-u*2,8.8-3.4*u,10-u];at=[0,2.95,0];}
  else if(i===1){eye=[3.2-u*4,6-u*2,12.7];at=[0,2.35,0];}
  else if(i===2){eye=[-3+u*4,10+6*u,7.5];at=[0,1,1];}
  else if(i===3){eye=[7-5*u,8,15];at=[3.8,2.1,-1.9];}
  else if(i===4){eye=[4-u*6,6+6*u,16];at=[.4,1.85,0];}
  else if(i===5){eye=[1-8*u,20-4*u,9];at=[-2-3*u,1,0];}
  else if(i===6){eye=[-5-3*u,3.1,15-4*u];at=[lane,1.8,0];}
  else if(i===7){eye=[lane+2*(1-u),12-10*u,4+7*u];at=[lane,0,1];}
  else if(i===8){eye=[lane+2-4*u,.6,9];at=[lane,-.87,1.3];}
  else if(i===9){eye=[lane+2*Math.sin(u*4),1.5,12];at=[lane,-1,0];}
  else if(i===10||i===11){eye=[lane+1.05*Math.cos(t*.7),2.4,15-1.1*Math.sin(.7*t)];at=[lane,i===10?lerp(-.6,1.7,u):1.7,0];}
  else if(i===12){eye=[lane+1.5,18-6*u,9];at=[lane,0,.4];}
  else if(i===13){eye=[lane+2.3,4.4,convoy.position.z-5.8];at=[lane,.38,convoy.position.z+.17];}
  else if(i===14){eye=[lane-3.3+2*u,8.2,11.5];at=[lane,.72,convoy.position.z+2.1];}
  else {eye=[lane+1+5*u,5.7+6*u,19.3+9*u];at=[lane+2.8*u,1.5,4.3];}
  cam.position.set(...eye);cam.lookAt(...at);
  renderer.render(scene,cam);
};
window.exposeFrame(0);
window.animationReady=true;
