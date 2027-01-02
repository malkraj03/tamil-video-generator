import * as THREE from 'three';
import {mat,box,sphere,tube,cylinder,segment} from './model_helpers.js';

// Fixed cast designs reused in every shot; all geometry is original.
export function makeCharacter(parent, role) {
  const mother=role==='kamala';
  const root=new THREE.Group();parent.add(root);
  const skin=mat(mother?'#a86d4d':'#b87952',{roughness:.72});
  const hair=mat('#241c19',{roughness:.85});
  const clothes=mat(mother?'#9f5552':'#39758b',{roughness:.9});
  const dark=mat('#26333c',{roughness:.85});
  const torso=box(root,.43,.51,.26,0,1.08,0,clothes,.09);
  const legs=[];
  for(const side of [-1,1]) {
    const leg=new THREE.Group();leg.position.set(side*.12,.82,0);root.add(leg);
    const calf=cylinder(leg,.088,.64,dark);calf.position.y=-.32;
    box(leg,.17,.11,.27,0,-.68,.055,mat('#342c29'),.04);legs.push(leg);
  }
  let skirt;
  if(mother) {
    skirt=new THREE.Mesh(new THREE.CylinderGeometry(.22,.32,.79,32),clothes);
    skirt.position.set(0,.52,0);skirt.castShadow=true;root.add(skirt);
    const border=new THREE.Mesh(new THREE.CylinderGeometry(.32,.323,.045,32),mat('#c29e70'));
    border.position.y=.145;root.add(border);
    const sash=box(root,.17,.61,.035,.025,1.12,.15,mat('#c58e74'),.015);sash.rotation.z=-.35;
    tube(root,[[.16,1.39,.17],[.05,1.1,.18],[-.11,.84,.17]],mat('#d6b48a'),.012);
    box(root,.07,.09,.016,-.14,.28,.29,mat('#b78c77'),.008);
  }
  sphere(root,.074,[0,1.42,0],skin,[1,1.3,1]);
  const head=new THREE.Group();head.position.y=1.64;root.add(head);
  sphere(head,.19,[0,0,0],skin,[1,1.18,1]);
  sphere(head,.2,[0,.115,-.045],hair,[1,.73,1]);
  if(mother) {
    sphere(head,.105,[0,.08,-.22],hair);
    for(const x of [-.19,.19])sphere(head,.015,[x,-.075,.012],mat('#9b3b34'));
  } else {
    for(let i=0;i<6;i++)sphere(head,.052,[-.13+i*.05,.2+Math.sin(i)*.015,.015],hair,[1,1.15,1]);
  }
  for(const x of [-.19,.19])sphere(head,.045,[x,-.015,0],skin,[.55,1,.6]);
  const eyes=[],brows=[];
  for(const side of [-1,1]) {
    const eye=new THREE.Group();eye.position.set(side*.072,.027,.171);head.add(eye);
    sphere(eye,.049,[0,0,0],mat('#fff7e8'),[.88,.7,.38]);
    sphere(eye,.023,[0,0,.023],mat('#573d2b'),[1,1,.25]);
    sphere(eye,.011,[0,0,.029],mat('#141816'),[1,1,.2]);
    sphere(eye,.005,[-.006,.007,.032],new THREE.MeshBasicMaterial({color:'white'}));
    eyes.push(eye);
    const brow=new THREE.Group();brow.position.set(side*.074,.096,.165);head.add(brow);
    tube(brow,[[-.048,0,0],[0,.012,.005],[.048,0,0]],hair,.008);
    brows.push(brow);
  }
  sphere(head,.027,[0,-.017,.19],skin,[.72,1.15,1]);
  const mouth=new THREE.Group();mouth.position.set(0,-.084,.177);head.add(mouth);
  tube(mouth,[[-.056,0,0],[0,-.019,.007],[.056,0,0]],mat('#6d3530'),.006);
  const gasp=sphere(head,.032,[0,-.085,.185],mat('#522f28'),[.75,1,.15]);
  gasp.visible=false;
  const bindi=sphere(head,.012,[0,.13,.159],mat('#b13534'),[1,1,.4]);
  bindi.visible=mother;
  const arms={};
  for(const [name,side] of [['left',-1],['right',1]]) {
    const shoulder=new THREE.Vector3(side*.235,1.31,0);
    const upper=cylinder(root,.067,1,clothes),lower=cylinder(root,.051,1,skin);
    const elbow=sphere(root,.055,[0,0,0],skin);
    sphere(root,.082,shoulder.toArray(),clothes);
    const hand=new THREE.Group();root.add(hand);
    sphere(hand,.052,[0,0,0],skin,[1,1.3,.7]);
    sphere(hand,.021,[side*.045,.015,.012],skin,[.7,1.3,.8]);
    arms[name]={shoulder,upper,lower,elbow,hand,side};
  }
  function reach(name,target) {
    const arm=arms[name],end=new THREE.Vector3(...target);
    const direction=end.clone().sub(arm.shoulder);
    const distance=THREE.MathUtils.clamp(direction.length(),.035,.585);
    direction.normalize();end.copy(arm.shoulder).addScaledVector(direction,distance);
    const l1=.3,l2=.29,along=(l1*l1-l2*l2+distance*distance)/(2*distance);
    const height=Math.sqrt(Math.max(0,l1*l1-along*along));
    const pole=new THREE.Vector3(arm.side,.05,.3);
    pole.addScaledVector(direction,-pole.dot(direction)).normalize();
    const joint=arm.shoulder.clone().addScaledVector(direction,along).addScaledVector(pole,height);
    segment(arm.upper,arm.shoulder,joint);segment(arm.lower,joint,end);
    arm.elbow.position.copy(joint);arm.hand.position.copy(end);
  }
  function expression(time,{smile=.5,worry=0,shock=0,lookDown=0,lookSide=0,walk=0,jaw=0}={}) {
    const blink=Math.max(0,1-Math.abs(((time+(mother?1.3:0))%4.7)-4.45)/.13);
    for(const eye of eyes)eye.scale.y=1-.94*blink;
    brows[0].rotation.z=worry*.35-.06;
    brows[1].rotation.z=-worry*.35+.06;
    mouth.scale.y=smile-.9*worry;
    gasp.visible=shock>=.4 || jaw>.07;
    mouth.visible=!gasp.visible;
    gasp.scale.set(shock>=.4 ? .75 : 1.36-.24*jaw,shock>=.4 ? 1 : .12+.66*jaw,.15);
    gasp.position.y=-.085-.012*jaw;
    head.rotation.x=lookDown+.018*Math.sin(time*1.8);
    head.rotation.y=lookSide;
    torso.rotation.z=.008*Math.sin(time);
    for(let i=0;i<legs.length;i++)legs[i].rotation.x=Math.sin(time*8+i*Math.PI)*walk*.16;
    if(skirt)skirt.rotation.z=Math.sin(time*8)*walk*.015;
    root.position.y=Math.abs(Math.sin(time*8))*walk*.007;
  }
  reach('left',[-.25,.87,.14]);reach('right',[.25,.87,.14]);
  return {root,head,bindi,arms,reach,expression};
}
