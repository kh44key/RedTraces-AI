import * as T from "three";
import land from "./land.json";

// Public-domain Natural Earth 110m coastlines, sampled as a regular dot lattice.
type Point = [number,number];
function geography(){
 const coordinates:Point[]=[];
 for(const item of land.features){
   const line=item.geometry.coordinates[0] as Point[];
   const ys=line.map(p=>p[1]),lo=Math.min(...ys),hi=Math.max(...ys);
   for(let y=Math.ceil(lo/1.65)*1.65;y<hi;y+=1.65){
     const xs:number[]=[];
     for(let i=1;i<line.length;i++){
       const [x1,y1]=line[i-1], [x2,y2]=line[i];
       if((y1<=y && y<y2)||(y2<=y && y<y1)) xs.push(x1+(y-y1)*(x2-x1)/(y2-y1));
     }
     xs.sort((a,b)=>a-b);
     const step=1.65/Math.max(.2,Math.cos(y*Math.PI/180));
     for(let i=1;i<xs.length;i+=2) for(let x=Math.ceil(xs[i-1]/step)*step;x<xs[i];x+=step) coordinates.push([x,y]);
   }
 }
 return coordinates;
}
const grid=geography();
function project(x:number,y:number,r=1){
 const a=x*Math.PI/180,b=y*Math.PI/180;
 return new T.Vector3(r*Math.sin(a)*Math.cos(b),r*Math.sin(b),r*Math.cos(a)*Math.cos(b));
}
export function mount(host:HTMLDivElement,animate:boolean){
 const canvas=document.createElement("canvas");
 const gl=canvas.getContext("webgl2",{antialias:true,alpha:true});
 const scene=new T.Scene(),cam=new T.PerspectiveCamera(35,1,.1,20);
 cam.position.z=4.84;
 const globe=new T.Group(),orbit=new T.Group();
 scene.add(orbit,globe);
 globe.rotation.set(.16,-.85,-.16);
 const floor=new T.Mesh(new T.SphereGeometry(.988,52,42),new T.MeshPhongMaterial({color:0x2a0e1c,emissive:0x100e19,shininess:12,specular:0x4f203a}));
 globe.add(floor);
 const light=new T.DirectionalLight(0xff8190,4.8);
 light.position.set(-2,2,1.2);scene.add(light,new T.AmbientLight(0x7c4861,.6));
 const points=new T.BufferGeometry().setFromPoints(grid.map(([x,y])=>project(x,y)));
 const material=new T.PointsMaterial({size:.018,color:0xff828b,transparent:true,opacity:.95});
 globe.add(new T.Points(points,material));
 const trail=(pts:T.Vector3[],color:number,opacity:number,group:T.Group)=>{
   const line=new T.Line(new T.BufferGeometry().setFromPoints(pts),new T.LineBasicMaterial({color,opacity,transparent:true}));
   group.add(line);
 };
 for(let y=-75;y<=75;y+=15)trail(Array.from({length:121},(_,i)=>project(i*3,y,.996)),0xff929a,.13,globe);
 for(let x=0;x<360;x+=15)trail(Array.from({length:81},(_,i)=>project(x,-90+i*2.25,.996)),0xff929a,.13,globe);
 const arms:T.Group[]=[];
 for(let i=0;i<3;i++){
   const g=new T.Group(),rad=1.28+i*.11;
   g.rotation.set(1.12+i*.09,.2,[.36,-.35,1.12][i],"ZXY");
   orbit.add(g);
   trail(Array.from({length:181},(_,j)=>new T.Vector3(rad*Math.cos(j*Math.PI/90),rad*Math.sin(j*Math.PI/90),0)),0xff9197,.48-i*.065,g);
   const arm=new T.Group();
   const bead=new T.Mesh(new T.SphereGeometry(.025,12,12),new T.MeshBasicMaterial({color:0xffe0cf}));
   bead.position.x=rad;
   arm.add(bead);
   for(let j=0;j<10;j++)trail([j,j+1].map(k=>new T.Vector3(rad*Math.cos(-k*.041),rad*Math.sin(-k*.041),0)),0xff6576,.94-.09*j,arm);
   arm.rotation.z=i*2.13;g.add(arm);arms.push(arm);
 }
 const ticks=new T.Group();scene.add(ticks);
 // Batch minor and major marks into two draw calls.
 for(const major of [true,false]){
   const marks:T.Vector3[]=[];
   for(let i=0;i<120;i++){
     if((i%5===0)!==major)continue;
     const a=Math.PI*2*i/120,unit=new T.Vector3(Math.cos(a),Math.sin(a),0);
     marks.push(unit.clone().multiplyScalar(1.23),unit.multiplyScalar(major?1.272:1.244));
   }
   ticks.add(new T.LineSegments(new T.BufferGeometry().setFromPoints(marks),
     new T.LineBasicMaterial({color:0xffadad,opacity:major?.6:.24,transparent:true})));
 }
 let renderer:T.WebGLRenderer|undefined;
 try{if(gl)renderer=new T.WebGLRenderer({canvas,context:gl,alpha:true,antialias:true})}catch{}
 const fallback=renderer?null:canvas.getContext("2d");
 if(!renderer&&!fallback)return ()=>{};
 host.appendChild(canvas);
 let w=0,h=0,x=0,y=0,frame=0,last=0,visible=true;
 const draw=()=>{
   if(renderer){renderer.render(scene,cam);return}
   const c=fallback!;
   const r=Math.min(w*.325,h*.34);
   c.clearRect(0,0,w,h);
   c.save();c.translate(w/2,h/2);
   c.fillStyle="#321623";c.beginPath();c.arc(0,0,r,0,Math.PI*2);c.fill();
   c.strokeStyle="#f8788d77";
   for(const a of [.4,-.38,1.25]){c.beginPath();c.ellipse(0,0,r*1.44,r*.53,a,0,Math.PI*2);c.stroke()}
   c.fillStyle="#ff8a94";
   for(const [lon,lat] of grid){const v=project(lon,lat).applyEuler(globe.rotation);if(v.z>0){c.beginPath();c.arc(r*v.x,-r*v.y,r*.008,0,Math.PI*2);c.fill()}}
   c.restore();
 };
 function tick(t:number){
   if(!visible||document.hidden)return;
   if(t-last>1000/(renderer?32:18)){
     const dt=Math.min(.09,(t-last)/1000);last=t;
     globe.rotation.y+=.072*dt;
     globe.rotation.x+=(.16+y*.42-globe.rotation.x)*.08;
     orbit.rotation.y+=(x*.6-orbit.rotation.y)*.09;
     globe.rotation.z+=(-.16-x*.34-globe.rotation.z)*.07;
     arms.forEach((g,i)=>g.rotation.z+=dt*(.28+i*.11));ticks.rotation.z+=.017*dt;
     draw();
   }
   if(animate)frame=requestAnimationFrame(tick);
 }
 const resize=new ResizeObserver(()=>{
   w=host.clientWidth;h=host.clientHeight;
   if(!w||!h)return;
   cam.aspect=w/h;cam.updateProjectionMatrix();
   if(renderer){renderer.setPixelRatio(Math.min(1.5,devicePixelRatio));renderer.setSize(w,h)}
   else {canvas.width=w;canvas.height=h}
   draw();
 });
 const resume=()=>{cancelAnimationFrame(frame);if(visible&&!document.hidden&&animate)frame=requestAnimationFrame(tick)};
 const watch=new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;resume()});
 const pointer=(e:PointerEvent)=>{const box=host.getBoundingClientRect();x=(e.clientX-box.left)/w-.5;y=(e.clientY-box.top)/h-.5};
 const reset=()=>{x=y=0};
 resize.observe(host);watch.observe(host);document.addEventListener('visibilitychange',resume);
 if(animate){host.addEventListener("pointermove",pointer);host.addEventListener("pointerleave",reset)}
 return ()=>{cancelAnimationFrame(frame);watch.disconnect();resize.disconnect();host.removeEventListener("pointermove",pointer);host.removeEventListener("pointerleave",reset);document.removeEventListener("visibilitychange",resume);
   scene.traverse(o=>{if(o instanceof T.Mesh||o instanceof T.Points||o instanceof T.Line){o.geometry.dispose();o.material.dispose()}});
   renderer?.dispose();canvas.remove()};
}
