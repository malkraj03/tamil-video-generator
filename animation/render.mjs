import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { chromium } from 'playwright';

const root=path.dirname(fileURLToPath(import.meta.url));
const args=process.argv.slice(2);
const value=(flag,fallback)=>args.includes(flag)?args[args.indexOf(flag)+1]:fallback;
const manifest=path.resolve(value('--manifest',path.join(root,'../temp/fridge_3d_storyboard.json')));
const board=JSON.parse(fs.readFileSync(manifest,'utf8'));
if(board.template_id==='cinematic' && board.shot.set==='beacon')
  board.shader=fs.readFileSync(path.join(root,'../assets/beacon.frag'),'utf8');
const width=Number(value('--width','720')),height=Number(value('--height','1280')),fps=Number(value('--fps','30'));
if(![width,height,fps,board.duration].every(n=>Number.isFinite(n)&&n>0))throw Error('Invalid render dimensions or duration');
const start=Number(value('--start','0')),end=Number(value('--end',board.duration));
if(!(start>=0 && end>start && end<=board.duration))throw Error('Invalid preview time range');
const server=http.createServer((req,res)=>{
  let pathname=new URL(req.url,'http://localhost').pathname;
  if(pathname==='/preview.mp4') {
    const video=path.resolve(value('--video',board.video_path || path.join(root,'../videos/fridge_3d_preview.mp4')));
    if(path.extname(video)!=='.mp4'){res.writeHead(400);res.end();return}
    if(!fs.existsSync(video)){res.writeHead(404);res.end('Preview not rendered yet');return}
    const size=fs.statSync(video).size;
    let start=0,end=size-1;
    if(req.headers.range) {
      const match=/^bytes=(\d+)-(\d*)$/.exec(req.headers.range);
      if(!match){res.writeHead(416);res.end();return}
      start=Number(match[1]);end=match[2]?Math.min(Number(match[2]),end):end;
      if(start>end||start>=size){res.writeHead(416);res.end();return}
      res.statusCode=206;res.setHeader('Content-Range',`bytes ${start}-${end}/${size}`);
    }
    res.setHeader('Content-Type','video/mp4');
    res.setHeader('Accept-Ranges','bytes');
    res.setHeader('Content-Length',end-start+1);
    if(req.method==='HEAD'){res.end();return}
    fs.createReadStream(video,{start,end}).pipe(res);return;
  }
  if(pathname==='/'&&args.includes('--watch'))pathname='/watch.html';
  if(pathname==='/manifest.json'){res.setHeader('Content-Type','application/json');res.end(JSON.stringify(board));return}
  const file=path.resolve(root,'.'+(pathname==='/'?'/index.html':pathname));
  if(!file.startsWith(root+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile()){res.writeHead(404);res.end();return}
  res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.html')?'text/html':'application/octet-stream');
  fs.createReadStream(file).pipe(res);
});
server.listen(Number(value('--port','0')),'127.0.0.1');
await once(server,'listening');
const url=`http://127.0.0.1:${server.address().port}`;
console.log(`3D preview: ${url}`);
if(!args.includes('--serve')){
  let browser, encoder;
  try {
    browser=await chromium.launch({headless:true});
    const page=await browser.newPage({viewport:{width,height},deviceScaleFactor:1});
    await page.addInitScript(()=>{window.AUTOMATED=true});
    page.on('pageerror',error=>console.error(error.message));
    await page.goto(url);
    await page.waitForFunction(()=>window.animationReady,{},{timeout:60000});
    const output=path.resolve(value('--output',path.join(root,'../temp/fridge_3d_silent.mp4')));
    encoder=spawn('ffmpeg',['-y','-loglevel','error','-f','image2pipe','-vcodec','png','-framerate',String(fps),'-i','pipe:0','-an','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-movflags','+faststart',output],{stdio:['pipe','inherit','inherit']});
    let encoderError;
    encoder.on('error',e=>{encoderError=e});
    const exited=once(encoder,'exit');
    for(let frame=0;frame<Math.ceil((end-start)*fps);frame++){
      if(encoderError)throw encoderError;
      let png;
      if(['hydraulic_jack','wheel_camera','bridge_fingers','zipper','panama','baltimore','differential'].includes(board.template_id)){
        const data=await page.evaluate(([t,rate])=>{
          window.exposeFrame(t,rate);
          return document.querySelector('canvas').toDataURL('image/png');
        },[start+frame/fps,fps]);
        png=Buffer.from(data.split(',')[1],'base64');
      }else{
        await page.evaluate(([t,rate])=>window.exposeFrame(t,rate),[start+frame/fps,fps]);
        png=await page.screenshot({type:'png'});
      }
      if(!encoder.stdin.write(png))await once(encoder.stdin,'drain');
      if(frame%(fps*5)===0)console.log(`Rendered ${(frame/fps).toFixed(0)} / ${(end-start).toFixed(1)} seconds`);
    }
    encoder.stdin.end();
    const [code]=await exited;
    if(code!==0)throw Error(`Encoder failed: ${code}`);
    console.log(`Rendered: ${output}`);
  } finally {
    if(encoder && encoder.exitCode===null)encoder.kill();
    if(browser)await browser.close();
    server.close();
  }
}
