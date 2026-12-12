import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

export const mat=(color,extra={})=>new THREE.MeshStandardMaterial({color,roughness:.55,...extra});
export function box(parent,w,h,d,x,y,z,material,radius=.035) {
  const mesh=new THREE.Mesh(new RoundedBoxGeometry(w,h,d,2,Math.min(radius,w/3,h/3,d/3)),material);
  mesh.position.set(x,y,z);mesh.castShadow=true;mesh.receiveShadow=true;parent.add(mesh);return mesh;
}
export function sphere(parent,radius,position,material,scale=[1,1,1]) {
  const mesh=new THREE.Mesh(new THREE.SphereGeometry(radius,24,16),material);
  mesh.position.set(...position);mesh.scale.set(...scale);mesh.castShadow=true;parent.add(mesh);return mesh;
}
export function tube(parent,points,material,radius=.028) {
  const curve=new THREE.CatmullRomCurve3(points.map(p=>new THREE.Vector3(...p)),false,'centripetal');
  const mesh=new THREE.Mesh(new THREE.TubeGeometry(curve,Math.max(64,points.length*7),radius,8,false),material);
  mesh.castShadow=true;parent.add(mesh);return curve;
}
export function cylinder(parent,radius,length,material) {
  const mesh=new THREE.Mesh(new THREE.CylinderGeometry(radius,radius,length,16),material);
  mesh.castShadow=true;mesh.receiveShadow=true;parent.add(mesh);return mesh;
}
export function segment(mesh,a,b) {
  mesh.position.copy(a).add(b).multiplyScalar(.5);
  const direction=new THREE.Vector3().subVectors(b,a);
  mesh.scale.y=direction.length();
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),direction.normalize());
}
