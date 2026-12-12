import * as THREE from 'three';
import {mat,box,sphere,cylinder,tube} from './model_helpers.js';
import {makeCharacter} from './characters.js';
import {ease,mix,orbitPose,installTimeline} from './presentation.js';

const board=window.storyboard;
const stage=document.querySelector('#stage');
const renderer=new THREE.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});
renderer.setPixelRatio(1);renderer.setSize(innerWidth,innerHeight);
renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFSoftShadowMap;
renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=1.15;
stage.prepend(renderer.domElement);
const scene=new THREE.Scene();scene.background=new THREE.Color('#e6d2b4');
scene.fog=new THREE.Fog('#e6d2b4',10,25);
const camera=new THREE.PerspectiveCamera(38,innerWidth/innerHeight,.05,40);
scene.add(new THREE.HemisphereLight('#fff0da','#987960',2.5));
const sun=new THREE.DirectionalLight('#ffdfb3',3.1);sun.position.set(-3,6,5);
sun.castShadow=true;sun.shadow.mapSize.set(2048,2048);
Object.assign(sun.shadow.camera,{left:-5,right:5,top:6,bottom:-4,near:.1,far:20});
sun.shadow.normalBias=.018;scene.add(sun);
const fill=new THREE.DirectionalLight('#d6e9ed',1.1);fill.position.set(4,3,-1);scene.add(fill);
const wood=mat('#987356',{roughness:.85}),steel=mat('#bac2bf',{metalness:.65,roughness:.3});
const dark=mat('#384442'),cream=mat('#ecdbc2'),ochre=mat('#bc9c74');
box(scene,20,.12,20,0,-.09,0,mat('#b7a68c'));
const wall=new THREE.Mesh(new THREE.PlaneGeometry(12,7),mat('#d4c0a1'));
wall.position.set(0,3.4,-1.8);wall.receiveShadow=true;scene.add(wall);
for(let y=.2;y<3;y+=.3)box(scene,8,.008,.006,0,y,-1.79,mat('#baa78e'),.001);
box(scene,1.6,2.55,.05,.65,1.3,-1.74,mat('#748b86'));
for(let y=.12;y<2.5;y+=.11)box(scene,1.5,.013,.025,.65,y,-1.69,mat('#526f69'),.003);
for(let x=-1.3;x<1.4;x+=.5)box(scene,.46,.15,.8,x,2.5,-.8,mat(x<0?'#a0604c':'#d6b480'));
box(scene,.06,2.4,.06,-1.5,1.2,-.7,dark);
box(scene,.06,2.4,.06,1.5,1.2,-.7,dark);
const bulb=sphere(scene,.075,[-.75,2.2,-.5],mat('#ffe0a0',{emissive:'#ffb657',emissiveIntensity:1}));
const warm=new THREE.PointLight('#ffc879',.7,4);warm.position.copy(bulb.position);scene.add(warm);

function table(x,width,material,height) {
  box(scene,width,.08,.68,x,height,.52,material);
  for(const dx of [-width*.4,width*.4])for(const z of [.25,.79])
    box(scene,.045,height,.045,x+dx,height/2,z,dark);
}
table(-.72,.95,wood,.93);table(.65,1.0,wood,.99);
const pot=cylinder(scene,.23,.21,steel);pot.position.set(-.91,1.07,.51);
const lid=cylinder(scene,.24,.035,steel);lid.position.set(-.91,1.2,.51);
sphere(scene,.045,[-.91,1.25,.51],dark,[1,.6,1]);
const tray=box(scene,.31,.035,.28,-.43,.99,.6,steel,.02);
for(let i=0;i<4;i++)sphere(scene,.065,[-.5+(i%2)*.12,1.02,.53+Math.floor(i/2)*.12],mat('#fcf5e1'),[1,.45,1]);
const steam=[];
for(let i=0;i<7;i++) {
  const puff=sphere(scene,.065,[0,0,0],new THREE.MeshBasicMaterial({color:'#fff6e3',transparent:true,opacity:.15,depthWrite:false}));
  puff.castShadow=false;steam.push(puff);
}
// Board and components stay the same when carried from the workbench into his hands.
const circuit=new THREE.Group();scene.add(circuit);
box(circuit,.34,.21,.025,0,0,0,mat('#318b66'),.012);
for(let i=0;i<5;i++)box(circuit,.012,.022,.01,-.12+i*.06,-.1,.02,mat('#d2b668'),.002);
box(circuit,.085,.08,.025,0,.015,.026,mat('#252e33'),.006);
for(const x of [-.105,.105])box(circuit,.03,.045,.025,x,.035,.026,mat('#617e8b'),.005);
const led=sphere(circuit,.016,[.12,-.04,.03],mat('#70f2a0',{emissive:'#5aff86',emissiveIntensity:.6}));
for(let i=0;i<4;i++)tube(circuit,[[-.13,.07-i*.035,.016],[-.04,.07-i*.035,.016]],mat('#b5bb77'),.003);
for(let i=0;i<3;i++)box(scene,.1,.06,.09,.37+i*.19,1.06,.32,mat('#5e6f69'));

const tin=new THREE.Group();tin.position.set(-.55,1.03,.61);scene.add(tin);
const tinMat=mat('#b8b8a8',{metalness:.35,roughness:.6});
box(tin,.34,.018,.24,0,0,0,tinMat,.01);
box(tin,.018,.16,.24,-.17,.08,0,tinMat,.008);box(tin,.018,.16,.24,.17,.08,0,tinMat,.008);
box(tin,.34,.16,.018,0,.08,-.12,tinMat,.008);box(tin,.34,.16,.018,0,.08,.12,tinMat,.008);
const tinLid=new THREE.Group();tinLid.position.set(0,.16,-.12);tin.add(tinLid);
box(tinLid,.37,.025,.27,0,0,.12,tinMat,.01);
const coin=cylinder(tin,.033,.008,mat('#ac925e',{metalness:.4}));coin.position.set(-.07,.016,0);

const mom=makeCharacter(scene,'kamala'),son=makeCharacter(scene,'kadhir');
const idli=sphere(mom.arms.right.hand,.055,[0,.015,.035],mat('#fff7e8'),[1,.45,1]);
const phone=new THREE.Group();scene.add(phone);
box(phone,.22,.4,.025,0,0,0,mat('#253639'),.025);
const screen=document.createElement('canvas');screen.width=512;screen.height=1024;
const ctx=screen.getContext('2d');
ctx.fillStyle='#f4ead7';ctx.fillRect(0,0,512,1024);
ctx.fillStyle='#913f35';ctx.fillRect(0,0,512,150);
ctx.fillStyle='white';ctx.font='bold 45px Arial';ctx.fillText('COLLEGE OFFICE',30,95);
ctx.fillStyle='#382d29';ctx.font='bold 57px Arial';ctx.fillText('FEES DUE',35,280);
ctx.font='bold 74px Arial';ctx.fillText('₹50,000',35,420);
ctx.font='40px Arial';ctx.fillText('BY TOMORROW',35,540);
ctx.font='34px Arial';ctx.fillText('Semester payment',35,660);ctx.fillText('required to continue.',35,720);
const phoneScreen=new THREE.Mesh(new THREE.PlaneGeometry(.195,.36),new THREE.MeshBasicMaterial({map:new THREE.CanvasTexture(screen)}));
phoneScreen.position.z=.015;phone.add(phoneScreen);
phone.visible=false;

const positions=[
  {mom:-.66,son:.62},{mom:-.66,son:.62},{mom:-.66,son:.62},
  {mom:-.3,son:.2},{mom:-.55,son:.45},{mom:-.55,son:.45},{mom:-.3,son:.22},
];
const cameras=[
  {pos:[2.3,2.65,5.5],look:[0,1.2,.2]},
  {pos:[2.3,2.6,3.3],look:[.55,1.4,.2]},
  {pos:[1.65,2.1,3.3],look:[.55,1.45,.25]},
  {pos:[1.8,2.3,4.2],look:[0,1.5,.15]},
  {pos:[1.1,2.15,2.3],look:[.45,1.2,.45]},
  {pos:[-1.4,2.25,2.3],look:[-.55,1.1,.5]},
  {pos:[1.2,2.1,3.3],look:[.22,1.4,.2]},
];

installTimeline(board,(t,index,beat,p,q)=>{
  const previous=positions[Math.max(0,index-1)],next=positions[index],f=ease(q/.23);
  mom.root.position.x=mix(previous.mom,next.mom,f);
  son.root.position.x=mix(previous.son,next.son,f);
  const walk=(q<.23&&previous.mom!==next.mom)?Math.sin(q/.23*Math.PI):0;
  const worry=index>=4?1:index===0?.35:0;
  mom.expression(t,{smile:index===3?1:.4,worry,lookDown:index===5?.2:.03,lookSide:index===3?.3:.08,walk});
  son.expression(t,{smile:index===2||index===3?1:.25,worry,
    shock:index===4?.55:(index===3&&q>.68&&q<.87?.45:0),
    lookDown:index===1||index===4?.17:.02,lookSide:index===3?-.25:0,walk});
  son.bindi.visible=index>3||(index===3&&q>.25);
  mom.reach('left',[-.25,.92,.32]);mom.reach('right',[.2,1.0,.4]);
  son.reach('left',[-.18,1.03,.38]);son.reach('right',[.18,1.04,.42]);
  circuit.visible=index!==3;phone.visible=index>=4;tin.visible=index>=5;idli.visible=false;
  circuit.position.set(.62,1.045,.54);circuit.rotation.x=-Math.PI/2;
  phone.position.set(son.root.position.x+.07,1.19,.49);phone.rotation.x=-1.17;
  if(index===1) {
    son.reach('right',[.14+.025*Math.sin(t*3),1.02,.45]);
    son.reach('left',[-.15,1.03,.45]);
  }
  if(index===2||index===6) {
    // Eyes lead the pickup; both hands stay on the board through the lift and settle.
    const grip=index===2?ease(q/.14):1;
    const lift=index===2?ease((q-.14)/.26):1;
    const arc=Math.sin(Math.PI*lift);
    const settle=index===2?Math.sin(Math.PI*ease((q-.39)/.15)):0;
    const y=mix(1.045,1.22,lift)+.04*arc+.012*settle;
    const z=mix(.47,.41,lift)+.035*arc;
    circuit.position.set(son.root.position.x,y,z);
    circuit.rotation.x=-Math.PI/2*(1-lift)-.09*arc;
    son.reach('left',[-.165,mix(1.03,y,grip),mix(.38,z,grip)]);
    son.reach('right',[.165,mix(1.04,y,grip),mix(.42,z,grip)]);
    son.head.rotation.x+=.17*(1-lift);
    if(index===6){phone.position.set(.63,1.04,.5);phone.rotation.x=-Math.PI/2}
  }
  if(index===3) {
    const targetX=son.root.position.x-mom.root.position.x;
    const touch=ease(q/.2)*(1-ease((q-.35)/.17));
    const feed=ease((q-.52)/.2)*(1-ease((q-.85)/.15));
    const reach=Math.max(touch,feed);
    const height=touch>feed?1.77:1.56;
    mom.reach('right',[mix(.2,targetX,reach),mix(1.0,height,reach),mix(.48,.18,reach)]);
    idli.visible=q>.46&&q<.94;
    const bite=1-.5*ease((q-.78)/.1);
    idli.scale.set(bite,.45*bite,bite);
    son.reach('left',[-.24,.88,.18]);son.reach('right',[.24,.88,.18]);
  }
  if(index===4) {
    son.reach('left',[-.02,1.18,.44]);son.reach('right',[.17,1.18,.44]);
    const notice=ease((q-.04)/.17);
    son.head.rotation.x+=.10*notice-.14*ease((q-.42)/.22);
    mom.head.rotation.y=mix(.08,.38,ease((q-.19)/.25));
  }
  if(index===5) {
    tinLid.rotation.x=-ease(q/.32)*1.9;
    mom.reach('left',[-.19,1.15,.54]);mom.reach('right',[.16,1.2,.53]);
    son.reach('right',[.17,1.17,.44]);
  } else tinLid.rotation.x=0;
  if(index===6) {
    mom.reach('right',[son.root.position.x-mom.root.position.x-.18,1.31,.05]);
    son.head.rotation.x=.12*(1-ease(q));
  }
  for(let i=0;i<steam.length;i++) {
    const age=(t*.27+i/steam.length)%1;
    steam[i].position.set(-.91+.055*Math.sin(t+i),1.24+age*.52,.51+.035*Math.cos(t+i));
    steam[i].scale.setScalar(.6+age*1.3);
    steam[i].material.opacity=.13*(1-age);
  }
  led.material.emissiveIntensity=index===2?.7+.3*Math.sin(t*4):.2;
  orbitPose(camera,cameras,index,q);
  renderer.render(scene,camera);
});
