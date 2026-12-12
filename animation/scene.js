import * as THREE from 'three';
import { mat, box, tube, sphere } from './model_helpers.js';
import { ease, installTimeline, orbitPose } from './presentation.js';

const stage = document.querySelector('#stage');
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(1);
renderer.setSize(innerWidth, innerHeight);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.18;
stage.prepend(renderer.domElement);
const scene = new THREE.Scene();
scene.background = new THREE.Color('#edf0e9');
scene.fog = new THREE.Fog('#edf0e9', 12, 35);
const camera = new THREE.PerspectiveCamera(34, innerWidth / innerHeight, .1, 60);
scene.add(new THREE.HemisphereLight('#eaf7ff', '#9f8769', 2.5));
const key = new THREE.DirectionalLight('#fff0d8', 4.1);
key.position.set(4, 8, 5);
key.castShadow = true;
key.shadow.mapSize.set(2048, 2048);
Object.assign(key.shadow.camera, { left:-6, right:6, top:7, bottom:-5, near:.5, far:20 });
key.shadow.bias = -.0002;
key.shadow.normalBias = .025;
scene.add(key);
const fill = new THREE.DirectionalLight('#b8e9ff', 1.6);
fill.position.set(-4, 4, -5);
scene.add(fill);

const white = mat('#edf1e9', { roughness:.3 });
const blue = mat('#174459', { metalness:.25, roughness:.27 });
const dark = mat('#18232a', { metalness:.3, roughness:.25 });
const silver = mat('#a9b8b9', { metalness:.6, roughness:.32 });
const orange = mat('#d85c2b', { metalness:.35, roughness:.3 });
const cold = mat('#26bddd', { metalness:.25, roughness:.25 });
// Original room and refrigerator geometry; no third-party scene assets.
box(scene, 30,.12,30, 0,-.08,0,mat('#cabba0'),.01);
for(let x=-8;x<9;x++) box(scene,.008,.002,18,x*.75,-.016,0,mat('#b6a78c'),.001);
const wall=new THREE.Mesh(new THREE.PlaneGeometry(18,7),mat('#dedfd4'));
wall.position.set(0,3.4,-3.1);wall.receiveShadow=true;scene.add(wall);
box(scene,2.5,1.05,.8,-2.8,.53,-2.2,mat('#8ba49a'));
box(scene,2.65,.09,.95,-2.8,1.1,-2.2,mat('#e4ddd0'));
for(let i=0;i<3;i++) {
  box(scene,.75,.85,.045,-3.6+i*.8,.56,-1.77,mat('#a0b2a6'));
  box(scene,.22,.025,.04,-3.6+i*.8,.85,-1.73,silver);
}
const fridge = new THREE.Group(); scene.add(fridge);
const walls = [];
walls.push(box(fridge,.12,2.95,1.2,-.82,1.65,0,white));
walls.push(box(fridge,.12,2.95,1.2,.82,1.65,0,white));
walls.push(box(fridge,1.75,.12,1.2,0,3.08,0,white));
walls.push(box(fridge,1.75,.12,1.2,0,.22,0,white));
for (const side of walls.slice(0,2)) {
  side.material=white.clone();side.material.transparent=true;
}
const back = box(fridge,1.52,2.8,.12,0,1.65,-.54,white.clone());
back.material.transparent = true;
for(const y of [.8,1.4,2.15]) {
  box(fridge,1.49,.045,.97,0,y,.02,mat('#d0e1dd',{transparent:true,opacity:.7}));
  box(fridge,1.49,.055,.045,0,y,.5,silver);
}
for(const x of [-.65,.65]) box(fridge,.18,.17,.8,x,.1,0,dark);
sphere(fridge,.14,[-.34,1.56,.15],mat('#e69836'));
sphere(fridge,.12,[-.04,1.54,.24],mat('#bd5544'));
const bottle=new THREE.Mesh(new THREE.CylinderGeometry(.085,.085,.37,20),white);
bottle.position.set(.35,1.6,.15);bottle.castShadow=true;fridge.add(bottle);
box(fridge,.1,.06,.1,.35,1.81,.15,cold);
const door = new THREE.Group();door.position.set(-.88,0,.64);fridge.add(door);
box(door,1.75,2.95,.15,.88,1.65,.04,blue);
box(door,1.6,2.8,.04,.88,1.65,-.065,white);
box(door,.04,2.7,.07,1.5,1.65,.18,silver);
box(door,1.73,.025,.17,.88,2.2,.04,dark);
const mechanism = new THREE.Group();fridge.add(mechanism);
const compressor = sphere(mechanism,.25,[.38,.45,-.77],dark,[1.25,1,1]);
box(mechanism,.7,.07,.5,.38,.2,-.73,dark);
for(const x of [-.9,.9]) box(mechanism,.035,2.35,.035,x,1.75,-.77,dark);
const hotPoints = [[.5,.58,-.8],[.83,.7,-.8],[.83,2.8,-.8]];
for(let i=0;i<7;i++) {
  const y=2.8-i*.25;
  hotPoints.push([i%2 ? .7 : -.7,y,-.8]);
  hotPoints.push([i%2 ? .7 : -.7,y-.12,-.8]);
}
hotPoints.push([-.72,.9,-.8],[-.72,.85,-.28],[-.65,2.5,-.28]);
const hotCurve = tube(mechanism,hotPoints,orange);
for(let x=-.63;x<.68;x+=.11) box(mechanism,.014,1.7,.025,x,1.95,-.82,silver);
const coldPoints = [[-.65,2.5,-.28]];
for(let i=0;i<4;i++) {
  const y=2.5-i*.17;
  coldPoints.push([i%2 ? -.62 : .62,y,-.3]);
  coldPoints.push([i%2 ? -.62 : .62,y-.08,-.3]);
}
coldPoints.push([-.65,1.75,-.3],[-.65,.6,-.3],[.2,.45,-.7],[.38,.45,-.8]);
const coldCurve = tube(mechanism,coldPoints,cold);
const valve = box(mechanism,.13,.18,.12,-.65,2.5,-.28,mat('#c3a45c'));
const glow = new THREE.PointLight('#4de0ff', .8, 2);
glow.position.set(0,2.3,.15);scene.add(glow);
const particles=[];
const flowAxis=new THREE.Vector3(0,0,1);
for(const [curve,color] of [[hotCurve,'#ffd987'],[coldCurve,'#c2fcff']]) {
  for(let i=0;i<18;i++) {
    const dot = sphere(mechanism,.037,[0,0,0],mat(color,{emissive:color,emissiveIntensity:.5}));
    particles.push({dot,curve,offset:i/18});
  }
}
const heatArrows=[];
for(let i=0;i<6;i++) {
  const arrow = new THREE.ArrowHelper(new THREE.Vector3(0,.15,-1).normalize(),
    new THREE.Vector3(-.55+(i%3)*.55,1.4+Math.floor(i/3)*.6,-.9),.45,0xe9703a,.13,.07);
  scene.add(arrow);heatArrows.push(arrow);
}
const labels = [
  { text:'ABSORBS HEAT',position:[0,2.6,.3],kind:'cold',phases:[1] },
  { text:'COMPRESSOR',position:[.4,.32,-.95],kind:'',phases:[2] },
  { text:'RELEASES HEAT',position:[0,2.45,-1.05],kind:'hot',phases:[3] },
  { text:'LOWER PRESSURE',position:[-.7,2.65,-.15],kind:'cold',phases:[4] },
];
for(const label of labels) {
  label.element=document.createElement('div');label.element.className='part '+label.kind;
  label.element.textContent=label.text;stage.append(label.element);
}
const board = window.storyboard;
const cameraKeys = [
  {pos:[5.3,4,8.6],look:[0,1.95,0]},
  {pos:[2.8,3.2,6.4],look:[0,2.35,-.15]},
  {pos:[2.8,1.6,-3.4],look:[.3,.7,-.5]},
  {pos:[-3.5,3.3,-7.2],look:[0,1.9,-.7]},
  {pos:[3.5,3.6,7.5],look:[0,2.1,-.1]},
];
const renderFrame = (t,beatIndex,beat,p,local) => {
  const index=Math.max(0,beatIndex);
  orbitPose(camera,cameraKeys,index,local);
  const open=ease((t-.45)/2.5);
  door.rotation.y=-1.8*open-.05*Math.sin(Math.PI*ease((t-2.2)/1.35));
  const explode=ease((p-.16)/.12)*(1-ease((p-.76)/.12));
  walls[0].position.x=-.82-.25*explode;
  walls[1].position.x=.82+.25*explode;
  for(const side of walls.slice(0,2)) {
    side.material.opacity=1-.96*explode;
    side.material.depthWrite=side.material.opacity>.8;
  }
  back.material.opacity=1-.91*explode;
  back.material.depthWrite=back.material.opacity>.8;
  compressor.scale.set(1.25*(1+.018*Math.sin(t*10)),1,1);
  for(const {dot,curve,offset} of particles) {
    const u=(t*.09+offset)%1;
    dot.position.copy(curve.getPointAt(u));
    dot.quaternion.setFromUnitVectors(flowAxis,curve.getTangentAt(u));
    dot.scale.set(.78,.78,1.8);
  }
  for(let i=0;i<heatArrows.length;i++) {
    const arrow=heatArrows[i];arrow.visible=index===3;
    const age=(t*.55+i*.17)%1;
    arrow.position.z=-.88-.46*age;
    arrow.position.y=1.4+Math.floor(i/3)*.6+.16*age*age;
    const opacity=Math.sin(Math.PI*age)**2;
    for(const part of [arrow.line,arrow.cone]) {
      part.material.transparent=true;part.material.opacity=opacity;
    }
  }
  scene.updateMatrixWorld(true);camera.updateMatrixWorld();
  for(const label of labels) {
    label.element.style.display=label.phases.includes(beatIndex)?'block':'none';
    const projected=new THREE.Vector3(...label.position).project(camera);
    const margin=label.element.offsetWidth/2+innerWidth*.04;
    label.element.style.left=`${THREE.MathUtils.clamp((projected.x*.5+.5)*innerWidth,margin,innerWidth-margin)}px`;
    label.element.style.top=`${THREE.MathUtils.clamp(-projected.y*.5+.5,.31,.74)*100}%`;
  }
  renderer.render(scene,camera);
};
installTimeline(board,renderFrame);
