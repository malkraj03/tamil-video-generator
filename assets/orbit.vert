#version 330
in vec3 point,normal;
in float kind,joint;
uniform vec2 size;
uniform mat3 basis;
uniform mat4 pose[6];
uniform vec3 eye;
uniform int actor;
out vec3 pos,norm,local;
flat out int material;
void main(){
    if(actor==0){
        vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
        gl_Position=vec4(p*2.-1.,.99999,1.);
        pos=norm=local=vec3(0); material=-1;
        return;
    }
    mat4 m=pose[int(joint)];
    pos=(m*vec4(point,1)).xyz;
    norm=mat3(m)*normal;
    local=point;
    material=int(kind);
    vec3 p=transpose(basis)*(pos-eye);
    gl_Position=vec4(2.55*p.xy*vec2(size.y/size.x,1),p.z*1.001-.06,p.z);
}
