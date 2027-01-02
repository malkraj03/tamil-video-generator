#version 330
in vec3 pos,norm,local;
flat in int material;
uniform vec3 eye;
uniform mat3 basis;
uniform float time,sunrise;
uniform int actor;
uniform vec2 size;
uniform sampler2D earth;
uniform sampler2D wall;
uniform vec3 memory;
out vec4 color;
float hash(vec2 p){
    vec3 q=fract(p.xyx*.1031);
    q+=dot(q,q.yzx+33.33);
    return fract((q.x+q.y)*q.z);
}
float noise(vec2 p){
    vec2 u=fract(p),i=floor(p);
    u=u*u*(3.-2.*u);
    return mix(mix(hash(i),hash(i+vec2(1,0)),u.x),mix(hash(i+vec2(0,1)),hash(i+1.),u.x),u.y);
}
const vec3 cold=vec3(.27,.61,1.);
const vec3 gold=vec3(1.,.56,.21);
vec3 sun=normalize(vec3(-.24+.05*sin(time*.39),.18+.13*sunrise,-1.));
vec3 sky(vec3 d){
    vec3 pole=normalize(vec3(.14*sin(time*.11),1.,.08+.14*sin(time*.11)));
    float h=dot(d,pole)+.065+.10*d.x*d.x;
    vec2 uv=d.xy/(abs(d.z)+.45);
    vec2 st=uv*510.;
    float star=smoothstep(.992,1.,hash(floor(st)))*exp(-length(fract(st)-.5)*9.);
    vec3 c=vec3(.001,.002,.006)+star*2.;
    float horizon=exp(-abs(h)*30.);
    float s=length(sun-d);
    if(h<.01){
        vec2 u=vec2(d.x*.37+.51+.038*sin(time*.12),.19+sqrt(max(.0,.011-h))*.71);
        vec3 image=texture(earth,clamp(u,.0,1.)).rgb;
        float detail=.55*noise(u*150.)+.3*noise(u*384.)+.15*noise(u*1260.);
        float clouds=smoothstep(.24,1.,dot(image,vec3(.22,.61,.17))+.29*(detail-.48));
        vec3 sea=mix(vec3(.009,.051,.13),vec3(.78,.92,1.15),clouds);
        c=mix(c,sea*(.035+.40*sunrise+.075*detail),1.-smoothstep(-.003,.01,h));
    }
    c+=cold*(horizon*.72+.098*exp(-abs(h)*7.));
    c+=vec3(1.,.76,.42)*exp(-abs(h)*205.)*.63;
    c+=gold*(.003/(.001+s*s)+.13*exp(-abs(d.y-sun.y)*450.-s*3.))*sunrise;
    c+=vec3(7.)*(1.-smoothstep(.014,.018,s))*sunrise;
    return c;
}
vec3 shade(){
    vec3 n=normalize(norm),v=normalize(eye-pos),r=reflect(-v,n);
    float edge=pow(1.-clamp(dot(v,n),0.,1.),3.);
    vec3 paint=actor<0 ? vec3(.94,.054,.013) : vec3(.012,.41,.64);
    vec3 key=normalize(vec3(-.77,.72,.35));
    float light=max(0.,dot(key,n)),rim=max(0.,dot(sun,n));
    float ao=.68+.32*smoothstep(-.36,-.23,local.y);
    vec3 illum=vec3(.012,.022,.045)+cold*.16*max(0.,-n.y)
          +vec3(1.42,1.08,.73)*light*(.22+.67*sunrise)+rim*(.64+sunrise)*vec3(1.,.76,.51);
    vec3 albedo=vec3(.74,.735,.68);
    if(material==1)albedo=vec3(.017,.021,.03);
    if(material==2)albedo=vec3(.24,.25,.27);
    if(material==3)albedo=paint;
    if(material==5)return vec3(3.4,4.5,5.3);
    if(material==7)return gold*1.3;
    if(material==6)return mix(paint,vec3(.26,.95,.75),step(.68,fract(time*.85+local.x*2.)))*2.;
    if(material==4){
        // A curved, coated visor reflects the limb of Earth and the station light bank.
        vec3 refl=sky(r);
        vec2 uv=r.xy;
        vec2 q=vec2(uv.x+.33,uv.y-.28+.15*uv.x);
        float rail=step(abs(q.y),.041)*step(abs(q.x),.39)*step(.12,fract(q.x*11.));
        float strip=exp(-abs(uv.x-.67+.12*uv.y)*105.)*(1.-smoothstep(.0,.8,abs(uv.y)));
        vec3 tint=actor<0 ? vec3(1.,.56,.21) : vec3(.45,.74,.94);
        vec3 visor=vec3(.008,.014,.023)+tint*(refl*.78+rail*.49+edge*.56+strip*.8);
        visor+=vec3(.98,.76,.41)*pow(max(0.,dot(key,r)),150.)*4.;
        return visor+edge*vec3(.27,.35,.49)+.02*noise(local.xy*670.);
    }
    vec2 weave=vec2(local.x+local.z*.46,local.y+.19*local.z);
    float wear=noise(weave*185.);
    if(material==8){
        albedo*=.82+.11*sin(weave.x*1400.)*sin(weave.y*1300.)+.18*wear;
        albedo*=.80+.2*noise(weave*37.);
    }
    vec3 c=albedo*illum*ao;
    c+=vec3(1.,.9,.72)*pow(max(0.,dot(key,r)),43.)*.16;
    c+=cold*edge*.105+gold*pow(rim,5.)*sunrise*.65;
    if(material==2)c+=sky(r)*.53;
    return c*(.91+.1*wear);
}
vec3 room(vec2 uv){
    vec2 q=uv*vec2(1.,-1.)*memory.y+vec2(memory.x,.577);
    q.x+=uv.y*.035+memory.z*.005;
    float plaster=noise(q*340.)*.22+noise(q*1400.)*.27+noise(q*9.)*.14;
    float x=q.x+.34*q.y+.055*sin(.95*time+q.y*2.);
    float blinds=smoothstep(.008,.032,abs(fract(x*3.7)-.5)*.21);
    float glow=exp(-8.*length(q-vec2(.49,.48)));
    vec3 lit=vec3(.041,.046,.071)+vec3(1.,.51,.21)*(.22+glow+memory.z*.14)*blinds;
    vec3 c=pow(texture(wall,q).rgb,vec3(2.2))*lit*(.45+plaster);
    // Match the impact to the two red or three blue dots on the paper suits.
    vec2 source=memory.x<.5 ? vec2(.384,.586) : vec2(.616,.56);
    float radius=length(q-source);
    float ring=exp(-abs(radius-.14*(1.-memory.z))*210.);
    c+=vec3(.85,.54,.19)*sqrt(memory.z)*(.47*ring+.54*exp(-radius*31.));
    for(int i=1;i<=3;i++){
        float f=float(i);
        vec2 d=uv*23.*f+vec2(sin(time*.85+f),time*.52)*f;
        c+=vec3(1.,.68,.3)*step(.94,hash(floor(d)))*exp(-length(fract(d)-.5)*27.)*.6;
    }
    return c;
}
void main(){
    vec2 uv=(gl_FragCoord.xy-.5*size)/size.y;
    vec3 ray=normalize(basis*vec3(uv*2.,2.55));
    vec3 c=memory.y>0. ? room(uv) : actor==0 ? sky(ray) : shade();
    c*=1.13-.99*dot(uv,uv);
    c=(c*(2.51*c+.03))/(c*(2.43*c+.59)+.14);
    c=pow(max(c,vec3(0)),vec3(.4545));
    color=vec4(c+.021*(hash(gl_FragCoord.xy+time)-.5),1);
}
