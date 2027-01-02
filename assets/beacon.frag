#version 330
uniform vec2 size;
uniform vec3 eye, aim;
uniform float time, daylight, phase, roll, focal;
uniform int scene;
uniform float torchLift, torchPower;
out vec4 pixel;
const float PI=3.14159265;
const vec3 gold=vec3(1.,.63,.23);
mat2 spin(float a){return mat2(cos(a),sin(a),-sin(a),cos(a));}
float hash(vec2 p){
    vec3 a=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));
    a+=dot(a,a.yzx+33.33);
    return fract((a.x+a.y)*a.z);
}
float noise(vec2 p){
    vec2 i=floor(p),u=fract(p); u=u*u*(3.-2.*u);
    return mix(mix(hash(i),hash(i+vec2(1,0)),u.x),mix(hash(i+vec2(0,1)),hash(i+1.),u.x),u.y);
}
float fbm(vec2 p){
    float s=0.,a=.51;
    for(int i=0;i<6;i++){s+=a*noise(p);p=spin(.58)*p*2.06+6.;a*=.49;}
    return s;
}
float box(vec3 p,vec3 b){
    vec3 q=abs(p)-b;
    return length(max(q,0.))+min(max(q.x,max(q.y,q.z)),0.);
}
float cyl(float r,float y,float w,float h){return max(r-w,abs(y)-h);}
vec2 pick(vec2 a,float b,float m){return b<a.x?vec2(b,m):a;}
vec2 tower(vec3 p){
    float r=length(p.xz), y=p.y;
    float angle=atan(p.x,p.z);
    vec2 d=vec2(cyl(r,y-6.5,2.06-.077*y,5.45),1.);
    d=pick(d,cyl(r,y-11.92,1.74,.18),2.);
    d=pick(d,cyl(r,y-11.53,1.45,.23),2.);
    d=pick(d,cyl(r,y-13.,.84,1.),3.);
    d=pick(d,cyl(r,y-14.06,1.26,.11),2.);
    d=pick(d,max((r+1.55*(y-14.87))*.53,14.1-y),2.);
    d=pick(d,cyl(r,y-15.,.046,.68),2.);
    d=pick(d,length(vec2(r,y-14.89))-.16,4.);
    d=pick(d,length(vec2(r-1.6,y-12.82))-.044,2.);
    d=pick(d,length(vec2(r-1.6,y-12.45))-.027,2.);
    vec2 bar=spin(round(angle*12./PI)*PI/12.)*p.xz;
    d=pick(d,cyl(length(bar-vec2(0,1.6)),y-12.44,.034,.39),2.);
    vec2 frame=spin(round(angle*5./PI)*PI/5.)*p.xz;
    d=pick(d,cyl(length(frame-vec2(0,.97)),y-13.,.05,1.),2.);
    if(y<6.){
        vec3 h=p-vec3(-3.5,2.7,0);
        d=pick(d,box(h,vec3(2,1.28,1.4)),5.);
        d=pick(d,max(box(h-vec3(0,1.5,0),vec3(2.24,.59,1.65)),abs(h.z)*.56+h.y-2.),6.);
    }
    return d;
}
float land(vec2 x){
    return 2.55-.041*dot(x,x)+1.55*(fbm(x*.74)-.5)+.55*(noise(x*4.)-.5);
}
vec2 world(vec3 p){
    if(p.y>5.3)return tower(p);
    vec2 d=tower(p);
    if(p.y<3.7)d=pick(d,(p.y-land(p.xz))*.36,7.);
    else d.x=min(d.x,p.y-3.65);
    return d;
}
vec3 sky(vec3 rd){
    float h=max(rd.y,0.);
    vec3 dawn=mix(vec3(.99,.52,.32),vec3(.10,.24,.46),smoothstep(0.,.64,h));
    vec3 night=mix(vec3(.26,.36,.47),vec3(.014,.026,.095),smoothstep(0.,.56,h));
    vec3 color=mix(night,dawn,daylight);
    vec2 st=rd.xz/(h+.13)*1.27+vec2(.018*time,0.);
    float cloud=fbm(st+fbm(st*.6));
    color=mix(color,vec3(.026,.055,.098)+daylight*vec3(.45,.21,.17),smoothstep(.32,.67,cloud)*.94);
    float sun=length(rd-normalize(vec3(-.38,.19,-1)));
    color+=mix(vec3(.61,.82,1.),gold,daylight)*(.5*exp(-6.*sun)+1.3*(1.-smoothstep(.032,.036,sun)))*(1.-smoothstep(.47,.71,cloud));
    color+=.48*step(.998,hash(floor(st*146.)))*smoothstep(.12,.38,h)*(1.-daylight);
    return color;
}
float heightAt(vec2 p){
    float w=.14*sin(p.y*1.44+time*1.92+noise(p*.74)*2.5);
    return w+.16*noise(p*2.+time*.59)+.056*noise(p*6.-time*.72)+.021*noise(p*14.+time*.9);
}
float beam(vec2 v){
    vec2 b=spin(phase)*normalize(v);
    vec2 c=spin(.72)*b;
    return max(b.y,scene==10?-1.:c.y);
}
vec3 ocean(vec3 p,vec3 rd,float dist){
    vec2 x=p.xz;
    float e=.016+.00052*dist;
    float h=heightAt(x);
    vec3 n=normalize(vec3(h-heightAt(x+vec2(e,0)),e,h-heightAt(x+vec2(0,e))));
    vec3 ref=reflect(rd,n);
    vec3 col=mix(vec3(.016,.109,.143),sky(ref),.25+.66*pow(1.-clamp(dot(-rd,n),0.,1.),3.));
    float shore=land(x);
    float foam=smoothstep(-1.3,.24,shore+.62*sin(length(x)*4.+time*3.));
    col+=vec3(.54,.77,.85)*max(foam*smoothstep(.25,.61,fbm(x*4.+time)),.45*smoothstep(.228,.32,h));
    float glint=pow(max(dot(ref,normalize(vec3(0,13,0)-p)),0.),36.);
    col+=gold*(glint*(.25+1.8*smoothstep(.973,1.,beam(x)))+.08*pow(max(0.,beam(x)),135.));
    return mix(col,sky(rd),smoothstep(52.,180.,dist));
}
vec3 material(vec3 p,float m,vec3 rd){
    float e=.004;
    vec2 d=vec2(e,0);
    vec3 n=normalize(vec3(world(p+d.xyy).x-world(p-d.xyy).x,world(p+d.yxy).x-world(p-d.yxy).x,world(p+d.yyx).x-world(p-d.yyx).x));
    float a=atan(p.x,p.z);
    float grit=fbm(p.xy*12.+p.z*9.);
    vec3 base=vec3(.91,.85,.73);
    if(m==1.){
        if(mod(p.y-.5,4.)<1.58)base=vec3(.76,.145,.09);
        vec2 w=vec2(sin(a*2.)*1.7,mod(p.y+.5,3.)-1.45);
        if(abs(w.x)<.19&&abs(w.y)<.43){
            base=vec3(.045,.054,.08);
            if(abs(w.x)<.13&&abs(w.y)<.35&&abs(w.y)>.025)return gold*.89;
        }
        base*=.81+.29*grit+.09*noise(vec2(a*140.,p.y));
        base*=1.-.23*smoothstep(10.6,11.48,p.y);
    }
    if(m==2.)base=vec3(.072,.095,.14);
    if(m==3.)return vec3(.09,.11,.14)+gold*(.06+pow(max(0.,beam(eye.xz)),140.)*4.+.42*pow(max(0.,beam(p.xz)),36.)+.03*sin(p.y*49.));
    if(m==4.)base=gold;
    if(m==5.&&abs(p.y-3.)<.42&&abs(fract(p.x*.84)-.5)<.21)return gold*1.18;
    if(m==6.)base=vec3(.64,.16,.076)*(.8+.2*sin(p.x*32.));
    if(m==7.)base=mix(vec3(.153,.143,.166),vec3(.27,.34,.18),smoothstep(.9,2.6,p.y))*(.55+.92*grit);
    vec3 key=normalize(vec3(-.62,.37,.42));
    vec3 col=base*(vec3(.19,.29,.44)+vec3(.27,.42,.56)*max(dot(n,key),0.)+daylight*vec3(.7,.31,.12)*max(dot(n,key),0.));
    col+=gold*max(n.y,0.)*.4*exp(-abs(p.y-12.6));
    col+=vec3(.21,.32,.43)*pow(1.-abs(dot(n,rd)),3.)*.4;
    return col;
}
// Camera-space torch: the ribbed barrel turns towards the viewer's line of sight.
float torchBody(vec3 p){
    float r=length(p.xy);
    float body=cyl(r,p.z+.24,.044,.19);
    float head=cyl(r,p.z,.076,.055);
    float bevel=max(r-.061-.41*(p.z+.087),abs(p.z+.087)-.034);
    float grip=length(vec2(r-.044,mod(p.z,.014)-.007))-.0025;
    float rim=length(vec2(r-.076,abs(p.z)-.041))-.003;
    return min(min(body,max(grip,abs(p.z+.24)-.108)),min(bevel,min(head,rim)));
}
vec3 signalLight(vec3 col,vec2 uv){
    vec2 tip=vec2(.135,-.56+.49*torchLift+.005*sin(3.*time));
    vec2 dir=normalize(vec2(-.135,.285));
    vec2 rel=uv-tip;
    float along=dot(rel,dir);
    float delta=abs(dot(rel,vec2(dir.y,-dir.x)));
    float cone=exp(-pow(delta/(.051+.11*max(0.,along)),2.))*smoothstep(.01,.06,along);
    col+=vec3(.69,.86,1.)*torchPower*(cone*.56*exp(-along*2.)+1.5*exp(-length(rel)*19.));
    if(along>.13||delta>.16)return col;
    vec3 ro=vec3(-tip, -1.),rd=normalize(vec3(uv,1.));
    vec3 axis=normalize(vec3(dir,.9)),side=vec3(dir.y,-dir.x,0);
    mat3 basis=transpose(mat3(side,cross(axis,side),axis));
    ro=basis*ro;
    rd=basis*rd;
    float t=.43;
    for(int i=0;i<52;i++){
        vec3 p=ro+t*rd;
        float d=torchBody(p);
        if(d<.0003){
            vec2 e=vec2(.0003,0);
            vec3 n=normalize(vec3(torchBody(p+e.xyy),torchBody(p+e.yxy),torchBody(p+e.yyx))-d);
            float rim=pow(1.-abs(dot(n,rd)),3.);
            vec3 metal=abs(abs(p.z)-.041)<.005?vec3(.64,.36,.11):vec3(.092,.135,.175);
            float key=max(0.,dot(n,normalize(vec3(.7,-.8,.35))));
            return metal*(.31+1.6*key)+vec3(.46,.67,.83)*(rim*.58+torchPower*smoothstep(.03,.06,p.z));
        }
        t+=.8*d;
        if(t>1.35)break;
    }
    return col;
}
void main(){
    vec2 uv=(gl_FragCoord.xy-size*.5)/size.y;
    vec3 fw=normalize(aim-eye),rt=normalize(cross(fw,vec3(0,1,0))),up=cross(rt,fw);
    vec2 s=spin(roll)*uv;
    vec3 rd=normalize(fw*focal+rt*s.x+up*s.y);
    float sea=rd.y<-.001?-eye.y/rd.y:500.;
    if(sea<120.)sea+=(heightAt(eye.xz+rd.xz*sea)-.09)/rd.y;
    float b=dot(eye-vec3(0,6,0),rd);
    float disc=b*b-dot(eye-vec3(0,6,0),eye-vec3(0,6,0))+144.;
    float t=disc>0.?max(.02,-b-sqrt(disc)):500.;
    float hit=0.;
    for(int i=0;i<105;i++){
        if(t>min(95.,sea)||t>-b+12.1)break;
        vec2 d=world(eye+rd*t);
        if(d.x<.002+t*.00026){hit=d.y;break;}
        t+=d.x*.87;
    }
    vec3 col;
    if(hit>0.)col=material(eye+rd*t,hit,rd);
    else {t=sea;col=sea<180.?ocean(eye+rd*t,rd,sea):sky(rd);}
    vec3 fog=vec3(.25,.36,.48)+daylight*vec3(.45,.16,.03);
    col=mix(col,fog,.25*smoothstep(5.,46.,t)*(1.-smoothstep(.0,.16,rd.y)));
    vec3 lamp=vec3(0,13,0)-eye;
    float glow=length(rd-normalize(lamp));
    float flash=pow(max(0.,beam(eye.xz)),164.);
    float intensity=.035+2.8*flash;
    if(length(eye.xz)>1.8)col+=gold*(intensity*exp(-glow*17.)+.45*exp(-glow*5.)*flash);
    for(int k=0;k<2;k++){
        if(k==1&&scene==10)break;
        vec2 dir=spin(-phase-float(k)*.72)*vec2(0,1);
        vec3 v=vec3(dir.x,-.14,dir.y);
        float q=dot(rd,v);
        float f=clamp((q*dot(rd,lamp)-dot(v,lamp))/max(.001,dot(v,v)-q*q),.9,70.);
        vec3 ctr=lamp+v*f;
        float along=dot(ctr,rd);
        float delta=length(ctr-rd*along)/(.36+.041*f);
        if(along>0.&&along<t+.3)col+=vec3(1.,.82,.46)*(.56*exp(-delta*delta)+.14*exp(-delta))*exp(-.025*f);
    }
    if(torchLift>0.)col=signalLight(col,uv);
    col*=1.-.95*dot(uv,uv);
    col=pow(max(vec3(0),col),vec3(.88));
    col+=(hash(gl_FragCoord.xy+time)-.5)*.021;
    pixel=vec4(col,1);
}
