import * as T from 'three';
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {makeCharacter} from './characters.js';

// Render only the scene. The final compositor typesets the verified transcript.
const {shot, duration, shader, clock} = window.storyboard;
const renderer = new T.WebGLRenderer({antialias:true, preserveDrawingBuffer:true});
renderer.setSize(innerWidth,innerHeight);
renderer.debug.onShaderError = (gl,program,vs,fs) => {
  throw Error(gl.getShaderInfoLog(fs) || gl.getProgramInfoLog(program));
};
document.body.replaceChildren(renderer.domElement);
const scene = new T.Scene();
const camera = new T.PerspectiveCamera(42,innerWidth/innerHeight,.04,100);
const mix = T.MathUtils.lerp;
const rad = T.MathUtils.degToRad;

function performance(part,u) {
  // Look first, then register the clue. Keep the final expression through the cut.
  const turn=T.MathUtils.smoothstep(u,.04,.36);
  const feel=T.MathUtils.smoothstep(u,.22,.72);
  const [side,down]=part.gaze ?? [0,0];
  const face={smile:.12,lookSide:rad(side)*turn,lookDown:rad(down)*turn};
  switch(part.reaction){
    case 'grieving':
      face.worry=.82*feel;
      face.lookDown+=.16*feel;
      break;
    case 'concerned':
      face.worry=.64*feel;
      break;
    case 'surprised':
      face.shock=Math.sin(Math.PI*feel);
      face.lookDown-=.12*face.shock;
      break;
    case 'relieved':
      face.worry=.48*(1-feel);
      face.smile+=.6*feel;
      break;
    case 'amused':
      face.smile+=.84*feel;
      break;
  }
  return face;
}

function beacon() {
  const uniforms = {};
  for (const name of ['size','eye','aim','time','phase','daylight','roll','focal','scene','torchLift','torchPower'])
    uniforms[name] = {value:0};
  const material = new T.RawShaderMaterial({
    uniforms, glslVersion:T.GLSL3,
    vertexShader:'in vec3 position; void main(){gl_Position=vec4(position.xy,0.,1.);}',
    fragmentShader:shader.replace('#version 330','precision highp float; precision highp int;')
  });
  const quad = new T.Mesh(new T.PlaneGeometry(2,2),material);
  quad.frustumCulled=false;
  scene.add(quad);
  return (u,t,linear) => {
    const [a,h,d] = shot.from.map((v,i)=>mix(v,shot.to[i],u));
    const angle=rad(a);
    const values={
      size:[innerWidth,innerHeight], eye:[d*Math.sin(angle),h,d*Math.cos(angle)],
      aim:shot.target, time:t, phase:angle+rad(mix(shot.beam[0],shot.beam[1],u)),
      daylight:shot.light==='dawn'?u:0, roll:.009*Math.sin(1.7*t),
      focal:innerWidth>innerHeight?1.12:1, scene:['night','dawn'].includes(shot.light)?0:10,
      torchLift:shot.light==='raise_torch'?u:Number(shot.light==='flash_twice'),
      torchPower:shot.light==='flash_twice'?Math.max(0,1-Math.min(Math.abs(linear-.24),Math.abs(linear-.56))/.09):0
    };
    for(const [name,value] of Object.entries(values)) uniforms[name].value=value;
  };
}

function fitting(part){
  const group=new T.Group();
  const alloy=new T.MeshStandardMaterial({color:part.color,metalness:.86,roughness:.28});
  const steel=new T.MeshStandardMaterial({color:0xd7e1e8,metalness:.94,roughness:.22});
  const rubber=new T.MeshStandardMaterial({color:0x171a1e,roughness:.86});
  const wheel=part.shape==='wheel';
  function add(geometry,material){
    const mesh=new T.Mesh(geometry,material);
    mesh.castShadow=mesh.receiveShadow=true;
    group.add(mesh);
    return mesh;
  }
  function annulus(inner,outer,depth,material){
    const shape=new T.Shape();
    shape.absarc(0,0,outer,0,2*Math.PI,false);
    const bore=new T.Path();
    bore.absarc(0,0,inner,0,2*Math.PI,true);
    shape.holes.push(bore);
    const body=add(new T.ExtrudeGeometry(shape,{depth,curveSegments:48,
      bevelThickness:.012,bevelSize:.006,bevelSegments:3}),material);
    body.position.z=-depth/2;
  }
  if(wheel){
    annulus(.33,.493,.97,rubber);
    for(const r of [.365,.383,.464,.475]){
      const lip=add(new T.TorusGeometry(r,.004,8,96),rubber);
      lip.position.z=.496;
    }
    for(let n=0;n<72;n++){
      const a=n*Math.PI/36;
      const tread=add(new T.BoxGeometry(.016,.039,.95),rubber);
      tread.position.set(.493*Math.cos(a),.493*Math.sin(a),0);
      tread.rotation.z=a;
    }
    annulus(.30,.34,.91,steel);
    annulus(.038,.095,.9,alloy);
    const hub=add(new T.CylinderGeometry(.048,.048,.94,48),steel);
    hub.rotation.x=Math.PI/2;
    const rotor=add(new T.CylinderGeometry(.235,.235,.12,64),steel);
    rotor.rotation.x=Math.PI/2;
    rotor.position.z=-.04;
  }else{
    annulus(.21,.493,.48,alloy);
    annulus(.21,.27,.97,alloy);
  }
  for(let n=0;n<8;n++){
    const a=n*Math.PI/4, x=Math.cos(a), y=Math.sin(a);
    if(wheel){
      const spoke=add(new RoundedBoxGeometry(.235,.046,.25,2,.009),alloy);
      spoke.position.set(.196*x,.196*y,.29);
      spoke.rotation.z=a;
    }
    const r=wheel ? .069 : .385;
    const radius=wheel ? .014 : .048;
    const bolt=add(new T.CylinderGeometry(radius,radius,wheel ? .96 : .69,6),steel);
    bolt.rotation.x=Math.PI/2;
    bolt.position.set(r*x,r*y,0);
  }
  return group;
}

function stage(){
  renderer.shadowMap.enabled=true;
  renderer.shadowMap.type=T.PCFShadowMap;
  renderer.toneMapping=T.ACESFilmicToneMapping;
  renderer.toneMappingExposure=1.22;
  const night=shot.light==='night', space=shot.set==='space';
  if(shot.parts.some(p=>p.finish==='metal')){
    const pmrem=new T.PMREMGenerator(renderer);
    const room=new RoomEnvironment();
    scene.environment=pmrem.fromScene(room,.045).texture;
    scene.environmentIntensity=night ? .24 : .52;
    room.dispose();
    pmrem.dispose();
  }
  scene.background=new T.Color(space?0x030712:night?0x152741:0x9cb6c9);
  scene.fog=new T.FogExp2(scene.background,space ? .008 : .052);
  scene.add(new T.HemisphereLight(0xc6e3ff,0x594439,night ? .68 : 1.36));
  const sun=new T.DirectionalLight(0xffd39f,night?1.7:3.3);
  sun.position.set(-4,7,3);
  sun.castShadow=true;
  sun.shadow.mapSize.set(1024,1024);
  Object.assign(sun.shadow.camera,{left:-5,right:5,top:5,bottom:-5,near:.5,far:22});
  sun.shadow.normalBias=.012;
  scene.add(sun);
  const rim=new T.DirectionalLight(0xa6dfff,2.5);
  rim.position.set(2,3,-5);
  scene.add(rim);
  if(!space){
    const floor=new T.Mesh(new T.PlaneGeometry(90,90),new T.MeshStandardMaterial({
      color:shot.set==='workshop'?0x674632:0x495451,roughness:.68}));
    floor.rotation.x=-Math.PI/2;
    floor.receiveShadow=true;
    scene.add(floor);
    if(shot.set==='workshop'){
      const wall=new T.Mesh(new T.BoxGeometry(32,12,.1),new T.MeshStandardMaterial({color:0x324352}));
      wall.position.set(0,4,-4);
      wall.receiveShadow=true;
      scene.add(wall);
    }
  } else {
    const stars=new T.BufferGeometry();
    const points=[];
    for(let i=0;i<3100;i++){
      const z=1-2*i/3100,r=Math.sqrt(1-z*z);
      points.push(38*r*Math.cos(i*2.4),38*z,38*r*Math.sin(i*2.4));
    }
    stars.setAttribute('position',new T.Float32BufferAttribute(points,3));
    scene.add(new T.Points(stars,new T.PointsMaterial({size:.042,color:0xe0efff})));
  }
  const geometries={
    box:new RoundedBoxGeometry(1,1,1,3,.045), sphere:new T.SphereGeometry(.5,48,32),
    cylinder:new T.CylinderGeometry(.5,.5,1,48), cone:new T.ConeGeometry(.5,1,48),
    ring:new T.TorusGeometry(.42,.08,16,64), pipe:new T.CylinderGeometry(.5,.5,1,48,1,true)
  };
  const actors=shot.parts.map(part=>{
    const actor=['woman','man'].includes(part.shape)
      ?makeCharacter(scene,part.shape==='woman'?'kamala':'lead'):null;
    const metal=part.finish==='metal', lit=part.finish==='lamp';
    const assembly=['wheel','flange'].includes(part.shape)?fitting(part):null;
    const mesh=actor?.root || assembly || new T.Mesh(geometries[part.shape],new T.MeshStandardMaterial({
      color:part.color, metalness:metal ? .63 : .04, roughness:metal ? .29 : .68,side:T.DoubleSide,
      emissive:lit?part.color:0,emissiveIntensity:lit?2:0
    }));
    if(lit) mesh.add(new T.PointLight(part.color,3,5));
    mesh.castShadow=mesh.receiveShadow=true;
    mesh.scale.set(...part.size);
    scene.add(mesh);
    return (u,t,jaw)=>{
      const [x,y,z,rx,ry,rz]=part.start.map((v,i)=>mix(v,part.end[i],u));
      mesh.position.set(x,y,z);
      mesh.rotation.set(rad(rx),rad(ry),rad(rz));
      if(actor){
        const travel=Math.hypot(part.end[0]-part.start[0],part.end[2]-part.start[2]);
        actor.expression(t,{...performance(part,u),jaw:part.speaking ? jaw : 0,
          walk:Math.min(1,travel)*4*u*(1-u)});
        mesh.position.y+=y;
        if(part.hand) actor.reach('right',part.hand.slice(0,3).map((v,i)=>mix(v,part.hand[i+3],u)));
      }
    };
  });
  return (u,t)=>{
    const [a,h,d]=shot.from.map((v,i)=>mix(v,shot.to[i],u));
    camera.position.set(d*Math.sin(rad(a)),h,d*Math.cos(rad(a)));
    camera.lookAt(...shot.target);
    const levels=window.storyboard.dialogue;
    const i=Math.round((t-clock)*30);
    const jaw=levels ? .2*(levels[i-1]??0)+.6*(levels[i]??0)+.2*(levels[i+1]??0) : 0;
    for(const follow of actors) follow(u,t,jaw);
  };
}

const direct=shot.set==='beacon'?beacon():stage();
const cameraTest=window.storyboard.template_id==='wheel_camera'
  ? (await import('./wheel_camera.js')).setup(scene,camera,window.storyboard.starts) : null;
window.exposeFrame=(time,rate)=>{
  if(renderer.getContext().isContextLost()) throw Error('Lost 3D rendering context');
  const u=Math.min(1,time/Math.max(1/rate,(window.storyboard.action ?? duration)-1/rate));
  direct(u*u*(3-2*u),clock+time,u);
  if(cameraTest) cameraTest(time);
  renderer.render(scene,camera);
};
window.exposeFrame(0,30);
window.animationReady=true;
