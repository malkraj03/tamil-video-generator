import * as THREE from 'three';

export const ease = t => {
  t = THREE.MathUtils.clamp(t, 0, 1);
  return t * t * (3 - 2 * t);
};
export const mix = (a,b,t) => a+(b-a)*t;

export function orbitPose(camera, poses, index, local) {
  const a=poses[Math.max(0,index-1)], b=poses[index];
  const arrival=ease(local/.26), drift=ease((local-.18)/.82);
  const f=index===0?1:arrival;
  const target=new THREE.Vector3(...a.look.map((v,i)=>mix(v,b.look[i],f)));
  const sa=new THREE.Spherical().setFromVector3(new THREE.Vector3(...a.pos).sub(new THREE.Vector3(...a.look)));
  const sb=new THREE.Spherical().setFromVector3(new THREE.Vector3(...b.pos).sub(new THREE.Vector3(...b.look)));
  const angle=THREE.MathUtils.euclideanModulo(sb.theta-sa.theta+Math.PI,2*Math.PI)-Math.PI;
  // Each arrival starts at the previous shot's dolly endpoint, not its nominal pose.
  const push=mix(index===0?0:1,0,f)+drift;
  const arc=mix(index===0?0:(index%2?1:-1),0,f)+(index%2?-1:1)*drift;
  camera.position.setFromSpherical(new THREE.Spherical(
    mix(sa.radius,sb.radius,f)*(1-.065*push),mix(sa.phi,sb.phi,f),sa.theta+angle*f+.048*arc
  )).add(target);
  camera.lookAt(target);
}

export function installTimeline(board, renderFrame) {
  document.body.dataset.kind=board.kind || 'explainer';
  const mast=document.querySelector('#mast').children;
  mast[0].textContent=board.brand || 'TAMIL FACTS';
  mast[1].textContent=board.kind==='story'?'STORY SERIES':'HOW IT WORKS';
  if(board.kind==='story') {
    const footer=document.querySelector('#footer').children;
    footer[0].textContent=board.series_label || 'AN ORIGINAL STORY';
    footer[1].textContent=`Fiction · Part ${board.part_number}`;
  }
  window.renderAt=seconds=>{
    const t=THREE.MathUtils.clamp(seconds,0,board.duration-.001), p=t/board.duration;
    const index=Math.max(0,board.beats.findIndex(b=>t>=b.start&&t<b.end));
    const beat=board.beats[index],local=(t-beat.start)/(beat.end-beat.start);
    document.querySelector('#title').textContent=beat.title;
    document.querySelector('#tag').textContent=beat.label;
    const words=beat.english.split(/\s+/),pages=[];
    for(let i=0;i<words.length;i+=7)pages.push(words.slice(i,i+7).join(' '));
    const page=Math.min(pages.length-1,Math.floor(local*words.length/7));
    document.querySelector('#caption').textContent=beat.caption_cues?.find(c=>t<c.end)?.text ?? pages[Math.max(0,page)];
    document.querySelector('#progress span').style.transform=`scaleX(${p})`;
    document.querySelector('#seek').value=p*1000;
    document.querySelector('#clock').textContent=`${Math.floor(t)} / ${Math.ceil(board.duration)}s`;
    renderFrame(t,index,beat,p,local);
  };
  window.renderAt(0);window.animationReady=true;
  if(window.AUTOMATED) {
    const source=document.querySelector('#stage canvas');
    const exposure=document.createElement('canvas');
    exposure.width=source.width;exposure.height=source.height;
    exposure.style.cssText='position:absolute;inset:0;pointer-events:none';
    const ctx=exposure.getContext('2d',{alpha:false});
    window.exposeFrame=(time,fps)=>{
      if(!exposure.isConnected)source.after(exposure);
      // Average two scene samples over half a frame. DOM captions use only the
      // final timestamp; don't blend the previous shot across a beat boundary.
      const beat=board.beats.find(b=>time<b.end) || board.beats.at(-1);
      window.renderAt(Math.max(beat.start,time-.5/fps));
      ctx.globalAlpha=1;ctx.drawImage(source,0,0);
      window.renderAt(time);
      ctx.globalAlpha=.5;ctx.drawImage(source,0,0);
    };
  }
  let playing=false,position=0,last=performance.now();
  document.querySelector('#play').onclick=()=>{
    playing=!playing;document.querySelector('#play').textContent=playing?'Pause':'Play';last=performance.now();
  };
  document.querySelector('#seek').oninput=e=>{
    position=Number(e.target.value)/1000*board.duration;window.renderAt(position);
  };
  if(window.AUTOMATED)document.querySelector('#controls').style.display='none';
  function animate(now) {
    if(playing&&!window.AUTOMATED){position=(position+(now-last)/1000)%board.duration;window.renderAt(position)}
    last=now;requestAnimationFrame(animate);
  }
  requestAnimationFrame(animate);
}
