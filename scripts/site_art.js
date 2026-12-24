// Draws the website's space artwork (docs/images/site/*.webp) with shaders. Run: node scripts/site_art.js
const {chromium}=require('playwright'),fs=require('fs'),path=require('path');
const OUT=path.resolve(__dirname,'../docs/images/site')+'/';fs.mkdirSync(OUT,{recursive:true});
const HEAD=`#version 300 es
precision highp float;out vec4 O;uniform vec2 R;uniform float S;
float h(vec3 p){p=fract(p*.3183+.1);p*=17.;return fract(p.x*p.y*p.z*(p.x+p.y+p.z));}
float n(vec3 x){vec3 i=floor(x),f=fract(x);f=f*f*(3.-2.*f);return mix(mix(mix(h(i),h(i+vec3(1,0,0)),f.x),mix(h(i+vec3(0,1,0)),h(i+vec3(1,1,0)),f.x),f.y),mix(mix(h(i+vec3(0,0,1)),h(i+vec3(1,0,1)),f.x),mix(h(i+vec3(0,1,1)),h(i+vec3(1,1,1)),f.x),f.y),f.z);}
float fbm(vec3 p){float a=.5,s=0.;for(int i=0;i<6;i++){s+=a*n(p);p=p*2.03+7.1;a*=.5;}return s;}
vec3 ramp(float t){t=clamp(t,0.,1.);vec3 c=mix(vec3(.018,.012,.045),vec3(.13,.05,.36),smoothstep(0.,.35,t));c=mix(c,vec3(.44,.2,.95),smoothstep(.3,.65,t));c=mix(c,vec3(.83,.66,1.),smoothstep(.62,.85,t));return mix(c,vec3(1.),smoothstep(.84,1.,t));}
`;
const SH={
// ribbons of light
streaks:`void main(){vec2 u=(gl_FragCoord.xy-.5*R)/R.y;
 vec2 q=u*mat2(.82,-.57,.57,.82);q+=.35*vec2(sin(q.y*2.1+S),sin(q.x*1.7+S*1.7));q+=.16*vec2(sin(q.y*4.3+1.+S),cos(q.x*3.1+S));
 float v=q.y*3.2+.7*fbm(vec3(q*.8,S))+S;float a=.5+.5*sin(v*2.1);float b=pow(a,4.)*(.36+.58*smoothstep(-1.,1.,sin(q.x*1.9+S*2.)));
 b+=.28*pow(.5+.5*sin(v*4.7+q.x*2.),9.)*a;b+=.13*a;O=vec4(ramp(b)+(h(vec3(gl_FragCoord.xy,1.))-.5)*.012,1);}`,
// planet edge, stars, and light rising from below
planet:`void main(){vec2 u=(gl_FragCoord.xy-.5*R)/R.y;vec3 c=vec3(.022,.014,.05)+vec3(.05,.02,.13)*fbm(vec3(u*1.6,2.));
 vec2 g=floor(gl_FragCoord.xy/3.);float s=h(vec3(g,3.));c+=vec3(.8,.75,1.)*step(.9988,s)*h(vec3(g,9.))*.8;
 float r=.98;vec2 o=vec2(0.,-.62);vec2 p=u-o;float d=length(p)-r;float top=pow(max(0.,dot(normalize(p),normalize(vec2(.0,1.)))),7.);
 c+=vec3(.5,.28,1.)*exp(-max(d,0.)*9.)*top*.75+vec3(.8,.7,1.)*exp(-max(d,0.)*46.)*top*.7;
 if(d<0.){float z=sqrt(max(0.,r*r-dot(p,p)));vec3 N=vec3(p,z)/r;float f=fbm(N*3.2+vec3(0,0,3.)),k=fbm(N*9.+f*3.);
  float cr=pow(1.-abs(2.*fbm(N*6.+k)-1.),9.);float l=pow(1.-N.z,2.4)*top;
  vec3 s2=vec3(.03,.017,.075)*(.5+k)+vec3(.24,.1,.62)*l*(.35+1.3*f*k*2.);s2+=vec3(.62,.36,1.)*cr*l*.75;
  s2+=vec3(.95,.88,1.)*exp(d*30.)*top*1.05+vec3(.42,.2,.95)*exp(d*7.5)*top*.55;c=s2;}
 vec2 w=u;w.x+=.12*sin(u.y*7.+S)+.1*fbm(vec3(u*3.,4.));float hgt=.16+.2*fbm(vec3(w.x*2.6,1.,S))+.12*sin(w.x*5.+1.)*exp(-u.x*u.x*3.);
 float y=(u.y+.5)/hgt;float fl=exp(-y*y*1.7)*(.5+.8*fbm(vec3(w.x*5.,u.y*2.2,S+3.)))*exp(-u.x*u.x*1.5);
 c+=ramp(fl*1.05)*smoothstep(.02,.4,fl);O=vec4(c+(h(vec3(gl_FragCoord.xy,1.))-.5)*.012,1);}`,
// a cut crystal, lit from one side with violet inside
rock:`mat3 rot(float a,float b){float c=cos(a),s=sin(a),d=cos(b),e=sin(b);return mat3(c,0,s,0,1,0,-s,0,c)*mat3(1,0,0,0,d,-e,0,e,d);}
 float map(vec3 p){float d=-9.;for(int i=0;i<26;i++){float f=float(i);vec3 v=normalize(vec3(h(vec3(f,S,1.)),h(vec3(f,S,2.)),h(vec3(f,S,3.)))-.5);d=max(d,dot(p,v)-(.62+.26*h(vec3(f,S,4.))));}
  return d+.045*(fbm(p*3.5+S)-.5)+.02*abs(n(p*9.)-.5);}
 void main(){vec4 A=vec4(0);for(int m=0;m<4;m++){vec2 u=(gl_FragCoord.xy+vec2(m&1,m>>1)*.5-.5*R)/R.y*2.75;mat3 M=rot(S*2.3,S*1.1);vec3 o=M*vec3(u,3.),r=M*vec3(0,0,-1);float t=1.;bool hit=false;
  for(int i=0;i<90;i++){float d=map(o+r*t);if(d<.0015){hit=true;break;}t+=d*.7;if(t>5.)break;}
  if(hit){vec3 p=o+r*t;vec2 e=vec2(.004,0);vec3 N=normalize(vec3(map(p+e.xyy)-map(p-e.xyy),map(p+e.yxy)-map(p-e.yxy),map(p+e.yyx)-map(p-e.yyx)));
   vec3 L=M*normalize(vec3(-.5,.85,.35)),K=M*normalize(vec3(.75,-.6,.35));float g=fbm(p*7.);float sp=pow(max(0.,dot(reflect(r,N),L)),18.),k=max(0.,dot(N,K));
   vec3 c=vec3(.035,.03,.075)*(.5+g)+vec3(.3,.29,.46)*pow(max(0.,dot(N,L)),1.4)*(.35+g)+vec3(.8,.75,1.)*sp*.45;
   float ve=smoothstep(.45,.75,fbm(p*2.2+S*3.));c+=vec3(.36,.12,1.)*k*(.45+1.4*ve)+vec3(.75,.45,1.)*pow(k,5.)*ve*.9;c+=vec3(.3,.16,.8)*pow(1.-abs(dot(N,r)),3.)*.5;A+=vec4(c,1);}}
  A/=4.;O=vec4(min(A.rgb,A.a),A.a);}`};
(async()=>{const b=await chromium.launch({args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});const p=await b.newPage();p.on('console',m=>console.log(m.text()));
for(const [f,sh,w,H,s] of [['hero','planet',2200,1300,1.3],['light','streaks',2000,1250,.6],['rock-1','rock',560,560,1.4],['rock-2','rock',560,560,2.7],['rock-3','rock',560,560,5.2]]){
 const url=await p.evaluate(([src,w,H,s])=>{const c=document.createElement('canvas');c.width=w;c.height=H;const g=c.getContext('webgl2',{preserveDrawingBuffer:true,premultipliedAlpha:true});const P=g.createProgram();
  for(const [t,x] of [[g.VERTEX_SHADER,'#version 300 es\nvoid main(){vec2 p=vec2(gl_VertexID&1,gl_VertexID>>1)*4.-1.;gl_Position=vec4(p,0,1);}'],[g.FRAGMENT_SHADER,src]]){const q=g.createShader(t);g.shaderSource(q,x);g.compileShader(q);if(!g.getShaderParameter(q,g.COMPILE_STATUS))console.log(g.getShaderInfoLog(q));g.attachShader(P,q)}
  g.linkProgram(P);g.useProgram(P);g.viewport(0,0,w,H);g.uniform2f(g.getUniformLocation(P,'R'),w,H);g.uniform1f(g.getUniformLocation(P,'S'),s);g.drawArrays(g.TRIANGLES,0,3);return c.toDataURL('image/webp',.86)},[HEAD+SH[sh],w,H,s]);
 fs.writeFileSync(OUT+f+'.webp',Buffer.from(url.split(',')[1],'base64'));}
await b.close()})()
