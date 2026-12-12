import {installTimeline} from './presentation.js';

// An explanatory diagram, not a microscopic view. The colours encode polarity.
document.body.classList.add('tape-shop');
const canvas=document.createElement('canvas');
canvas.width=innerWidth;canvas.height=innerHeight;
document.querySelector('#stage').prepend(canvas);
const ctx=canvas.getContext('2d');
const cream='#f5dfab', copper='#de965f', mint='#93d4c2';
function text(str,x,y,size,color=cream) {
  ctx.fillStyle=color;ctx.font=`600 ${size}px sans-serif`;ctx.textAlign='center';
  ctx.fillText(str,x,y,490);
}
installTimeline(window.storyboard,(t,i)=>{
  ctx.setTransform(canvas.width/540,0,0,canvas.height/960,0,0);
  const bg=ctx.createLinearGradient(0,0,540,960);
  bg.addColorStop(0,'#213f42');bg.addColorStop(.7,'#142a30');bg.addColorStop(1,'#08191e');
  ctx.fillStyle=bg;ctx.fillRect(0,0,540,960);
  ctx.strokeStyle='#355054';ctx.lineWidth=1;
  for(let y=290;y<700;y+=25){ctx.beginPath();ctx.moveTo(20,y);ctx.lineTo(520,y);ctx.stroke()}
  const speed=68, gap=270, tapeY=514;
  const signal=x=>Math.sin(x*.042)+.46*Math.sin(x*.089);
  text(i===0?'ஒலி → மின்சிக்னல்':i===1?'சிக்னல் → காந்தப் பதிவு':'காந்தப் பதிவு → ஒலி',270,252,23);
  text(i===2?'PLAYBACK HEAD':'RECORD HEAD',gap,387,16);
  ctx.fillStyle='#beb7a3';ctx.fillRect(gap-51,402,102,83);
  ctx.fillStyle='#283c3e';ctx.fillRect(gap-23,424,46,35);ctx.fillRect(gap-3,449,6,38);
  ctx.strokeStyle=copper;ctx.lineWidth=4;
  for(let n=0;n<7;n++){ctx.beginPath();ctx.moveTo(gap-55,409+n*9);ctx.lineTo(gap-20,416+n*9);ctx.stroke()}
  const shift=t*speed;
  ctx.fillStyle='#a77052';ctx.fillRect(0,tapeY-9,540,35);
  for(let x=shift%10-10;x<540;x+=10){
    const s=signal(x-shift);
    ctx.fillStyle=i!==2&&x<gap?'#756454':s>0?mint:copper;
    ctx.fillRect(x,tapeY+8-Math.abs(s)*8,7,4+Math.abs(s)*9);
  }
  text('MAGNETIC COATING     →',270,580,16);
  ctx.beginPath();ctx.strokeStyle=mint;ctx.lineWidth=3;
  for(let x=70;x<470;x++){const y=650-signal(x-270+gap-shift)*16;x===70?ctx.moveTo(x,y):ctx.lineTo(x,y)}
  ctx.stroke();text(i===2?'OUTPUT TO AMPLIFIER':'INPUT SIGNAL',270,702,14);
});
