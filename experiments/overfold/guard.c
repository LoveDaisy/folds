/* swept-bvh-bernstein-interval-v1. IEEE binary64, round-to-nearest,
 * no fast-math / contraction. Every certificate arithmetic operation is
 * outward-rounded; approximate axes are proposals only. */
#include <math.h>
#include <float.h>
#include <fenv.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
typedef struct { double l,h; } I;
typedef struct { double x[3]; } V;
typedef struct { I x[3]; } IV;
static I point(double a){return (I){a,a};}
static I add(I a,I b){return (I){nextafter(a.l+b.l,-INFINITY),nextafter(a.h+b.h,INFINITY)};}
static I sub(I a,I b){return (I){nextafter(a.l-b.h,-INFINITY),nextafter(a.h-b.l,INFINITY)};}
static I mul(I a,I b){double x[4]={a.l*b.l,a.l*b.h,a.h*b.l,a.h*b.h};double l=x[0],h=x[0];for(int k=1;k<4;k++){l=fmin(l,x[k]);h=fmax(h,x[k]);}return (I){nextafter(l,-INFINITY),nextafter(h,INFINITY)};}
static IV isub(IV a,IV b){IV c;for(int d=0;d<3;d++)c.x[d]=sub(a.x[d],b.x[d]);return c;}
static IV icross(IV a,IV b){IV c;for(int d=0;d<3;d++)c.x[d]=sub(mul(a.x[(d+1)%3],b.x[(d+2)%3]),mul(a.x[(d+2)%3],b.x[(d+1)%3]));return c;}
static I idot(IV a,V b){I c=point(0);for(int d=0;d<3;d++)c=add(c,mul(a.x[d],point(b.x[d])));return c;}
static V diff(V a,V b){V c;for(int d=0;d<3;d++)c.x[d]=a.x[d]-b.x[d];return c;}
static V plus(V a,V b){V c;for(int d=0;d<3;d++)c.x[d]=a.x[d]+b.x[d];return c;}
static V scale(V a,double s){for(int d=0;d<3;d++)a.x[d]*=s;return a;}
static double dot(V a,V b){double s=0;for(int d=0;d<3;d++)s+=a.x[d]*b.x[d];return s;}
static V cross(V a,V b){V c;for(int d=0;d<3;d++)c.x[d]=a.x[(d+1)%3]*b.x[(d+2)%3]-a.x[(d+2)%3]*b.x[(d+1)%3];return c;}
static V unit(V a){double n=sqrt(dot(a,a));return n>1e-290?scale(a,1/n):(V){{0,0,0}};}
static double normup(V a){I s=point(0);for(int d=0;d<3;d++)s=add(s,mul(point(a.x[d]),point(a.x[d])));return nextafter(sqrt(s.h),INFINITY);}
typedef struct { double lo[3],hi[3]; int a,b,left,right; } Node;
typedef struct {
 int nf,nv,*order,nn; const int64_t *f; IV *p,*q,*bern; V *mid,*normal;
 Node *tree; double threshold,eps,area,bound; int checked,reason,fi,fj;
 int mode,count,capacity; int64_t *pairs;
} C;
static int build(C*c,int a,int b){
 int id=c->nn++;Node*n=&c->tree[id];n->a=a;n->b=b;n->left=n->right=-1;
 for(int d=0;d<3;d++){n->lo[d]=INFINITY;n->hi[d]=-INFINITY;}
 for(int k=a;k<b;k++)for(int v=0;v<3;v++){int j=c->f[3*c->order[k]+v];for(int d=0;d<3;d++){n->lo[d]=fmin(n->lo[d],fmin(c->p[j].x[d].l,c->q[j].x[d].l));n->hi[d]=fmax(n->hi[d],fmax(c->p[j].x[d].h,c->q[j].x[d].h));}}
 if(b-a>4){int axis=0;for(int d=1;d<3;d++)if(n->hi[d]-n->lo[d]>n->hi[axis]-n->lo[axis])axis=d;
 /* In-place deterministic partition at box midpoint; balanced fallback. */
 double center=(n->lo[axis]+n->hi[axis])/2;int m=a;
 for(int k=a;k<b;k++){int face=c->order[k];double s=0;for(int v=0;v<3;v++)s+=c->mid[c->f[3*face+v]].x[axis]/3;
 if(s<center){int t=c->order[m];c->order[m++]=face;c->order[k]=t;}}
 if(m==a||m==b)m=(a+b)/2;
 n->left=build(c,a,m);n->right=build(c,m,b);
 }return id;
}
static double boxgap(Node*a,Node*b){double g=-INFINITY;for(int d=0;d<3;d++)g=fmax(g,fmax(nextafter(a->lo[d]-b->hi[d],-INFINITY),nextafter(b->lo[d]-a->hi[d],-INFINITY)));return g;}
static int positive(C*c,int face,V axis){double n=normup(axis);if(n<1e-290)return 0;double floor=nextafter(c->area*n,INFINITY);for(int k=0;k<3;k++)if(idot(c->bern[3*face+k],axis).l<=floor)return 0;return 1;}
static double score(C*c,int i,int j,V a){a=unit(a);double lo=INFINITY,hi=-INFINITY;for(int u=0;u<3;u++){lo=fmin(lo,dot(c->mid[c->f[3*i+u]],a));hi=fmax(hi,dot(c->mid[c->f[3*j+u]],a));}return lo-hi;}
static double support(C*c,int i,int j,V a){double lower=INFINITY;for(int t=0;t<2;t++){IV *p=t?c->q:c->p;for(int u=0;u<3;u++)for(int v=0;v<3;v++)lower=fmin(lower,idot(isub(p[c->f[3*i+u]],p[c->f[3*j+v]]),a).l);}return nextafter(lower/normup(a),-INFINITY);}
static int pair(C*c,int i,int j){
 int common[3],nc=0,ai[3],bj[3],na=0,nb=0;
 for(int u=0;u<3;u++){int found=0;for(int v=0;v<3;v++)if(c->f[3*i+u]==c->f[3*j+v])found=1;if(found)common[nc++]=c->f[3*i+u];else ai[na++]=c->f[3*i+u];}
 for(int v=0;v<3;v++){int found=0;for(int u=0;u<nc;u++)if(common[u]==c->f[3*j+v])found=1;if(!found)bj[nb++]=c->f[3*j+v];}
 if(c->mode){if(nc)return 1;if(c->count==c->capacity){c->reason=8;return 0;}c->pairs[2*c->count]=i;c->pairs[2*c->count+1]=j;c->count++;return 1;}
 c->checked++;
 if(nc==2){V a=unit(plus(c->normal[i],c->normal[j]));if(!positive(c,i,a)||!positive(c,j,a)){c->reason=2;return 0;}return 1;}
 if(nc==1){
 V rays[4];int ids[4]={ai[0],ai[1],bj[0],bj[1]};V axis={{0,0,0}};
 for(int k=0;k<4;k++){rays[k]=unit(scale(diff(c->mid[ids[k]],c->mid[common[0]]),k<2?1:-1));axis=plus(axis,rays[k]);}
 /* Nearest point on all boundary features of the four-ray convex hull.
    Supporting inequalities below remain authoritative at degenerate ties. */
 axis=rays[0];double best2=dot(axis,axis);
 for(int i=0;i<4;i++)for(int j=i+1;j<4;j++){
 V d=diff(rays[j],rays[i]);double dd=dot(d,d);double t=dd>0?fmax(0,fmin(1,-dot(rays[i],d)/dd)):0;
 V x=plus(rays[i],scale(d,t));if(dot(x,x)<best2){axis=x;best2=dot(x,x);}
 for(int k=j+1;k<4;k++){V v=diff(rays[k],rays[i]),nn=cross(d,v);double den=dot(nn,nn);
 if(den>1e-28){V w=scale(rays[i],-1);double u=dot(cross(w,v),nn)/den,t=dot(cross(d,w),nn)/den;
 if(u>=0&&t>=0&&u+t<=1){x=plus(rays[i],plus(scale(d,u),scale(v,t)));if(dot(x,x)<best2){axis=x;best2=dot(x,x);}}}
 }
 }
 axis=unit(axis);double n=normup(axis);if(n<1e-290){c->reason=3;return 0;}
 double th=nextafter(c->eps*n,INFINITY);
 for(int t=0;t<2;t++)for(int k=0;k<4;k++){IV*p=t?c->q:c->p;I a=idot(isub(p[ids[k]],p[common[0]]),axis);double lower=k<2?a.l:-a.h;if(lower<=th){c->reason=3;return 0;}}
 return 1;
 }
 V a[3],b[3],ea[3],eb[3],axes[18];for(int k=0;k<3;k++){a[k]=c->mid[c->f[3*i+k]];b[k]=c->mid[c->f[3*j+k]];}for(int k=0;k<3;k++){ea[k]=diff(a[(k+1)%3],a[k]);eb[k]=diff(b[(k+1)%3],b[k]);}
 int n=0;axes[n++]=c->normal[i];axes[n++]=c->normal[j];axes[n++]=diff(plus(plus(a[0],a[1]),a[2]),plus(plus(b[0],b[1]),b[2]));
 for(int u=0;u<3;u++){axes[n++]=cross(c->normal[i],ea[u]);axes[n++]=cross(c->normal[j],eb[u]);for(int v=0;v<3;v++)axes[n++]=cross(ea[u],eb[v]);}
 V best={{0,0,0}};double s=-INFINITY;
 for(int k=0;k<n;k++){V v=unit(axes[k]);double x=score(c,i,j,v),y=score(c,j,i,v);if(x>s){s=x;best=v;}if(y>s){s=y;best=scale(v,-1);}}
 double lower=normup(best)>1e-290?support(c,i,j,best):-INFINITY;
 if(lower<=c->threshold){c->reason=4;return 0;}
 c->bound=fmin(c->bound,lower);return 1;
}
static int visit(C*c,int u,int v){Node*a=&c->tree[u],*b=&c->tree[v];double g=boxgap(a,b);
 if(u!=v&&g>c->threshold){c->bound=fmin(c->bound,g);return 1;}
 if(a->left<0&&b->left<0){for(int x=a->a;x<a->b;x++)for(int y=b->a;y<b->b;y++){int i=c->order[x],j=c->order[y];if(u==v&&y<=x)continue;
 Node aa,bb;for(int d=0;d<3;d++){aa.lo[d]=bb.lo[d]=INFINITY;aa.hi[d]=bb.hi[d]=-INFINITY;for(int k=0;k<3;k++){int z=c->f[3*i+k],w=c->f[3*j+k];aa.lo[d]=fmin(aa.lo[d],fmin(c->p[z].x[d].l,c->q[z].x[d].l));aa.hi[d]=fmax(aa.hi[d],fmax(c->p[z].x[d].h,c->q[z].x[d].h));bb.lo[d]=fmin(bb.lo[d],fmin(c->p[w].x[d].l,c->q[w].x[d].l));bb.hi[d]=fmax(bb.hi[d],fmax(c->p[w].x[d].h,c->q[w].x[d].h));}}
 double gap=boxgap(&aa,&bb);if(gap>c->threshold){c->bound=fmin(c->bound,gap);continue;}if(!pair(c,i,j)){c->fi=i;c->fj=j;return 0;}}return 1;}
 if(u==v)return visit(c,a->left,a->left)&&visit(c,a->left,a->right)&&visit(c,a->right,a->right);
 if(b->left<0||(a->left>=0&&a->b-a->a>=b->b-b->a))return visit(c,a->left,v)&&visit(c,a->right,v);
 return visit(c,u,b->left)&&visit(c,u,b->right);
}
/* mode=0 certify; mode=1 enumerate response broad-phase, no safety claim. */
int overfold(int nf,int nv,const int64_t*f,const double*p,const double*q,double t0,double t1,double threshold,double eps,double area,int mode,int cap,int64_t*pairs,double*out){
 if(FLT_RADIX!=2||DBL_MANT_DIG!=53||DBL_MAX_EXP!=1024||fegetround()!=FE_TONEAREST){out[0]=10;return 10;}
 C c={0};c.nf=nf;c.nv=nv;c.f=f;c.threshold=threshold;c.eps=eps;c.area=area;c.bound=INFINITY;c.mode=mode;c.capacity=cap;c.pairs=pairs;
 c.order=malloc(nf*sizeof(int));c.p=malloc(nv*sizeof(IV));c.q=malloc(nv*sizeof(IV));c.mid=malloc(nv*sizeof(V));c.normal=malloc(nf*sizeof(V));c.bern=malloc(3*nf*sizeof(IV));c.tree=calloc(2*nf,sizeof(Node));
 if(!c.order||!c.p||!c.q||!c.mid||!c.normal||!c.bern||!c.tree){c.reason=9;goto done;}
 for(int i=0;i<nv;i++)for(int d=0;d<3;d++){c.p[i].x[d]=add(mul(point(p[3*i+d]),sub(point(1),point(t0))),mul(point(q[3*i+d]),point(t0)));c.q[i].x[d]=add(mul(point(p[3*i+d]),sub(point(1),point(t1))),mul(point(q[3*i+d]),point(t1)));double t=(t0+t1)/2;c.mid[i].x[d]=p[3*i+d]*(1-t)+q[3*i+d]*t;}
 for(int i=0;i<nf;i++){
 c.order[i]=i;int a=f[3*i],b=f[3*i+1],d=f[3*i+2];IV e0=isub(c.p[b],c.p[a]),v0=isub(c.p[d],c.p[a]),e1=isub(c.q[b],c.q[a]),v1=isub(c.q[d],c.q[a]);
 c.bern[3*i]=icross(e0,v0);c.bern[3*i+2]=icross(e1,v1);IV x=icross(e0,v1),y=icross(e1,v0);for(int k=0;k<3;k++)c.bern[3*i+1].x[k]=mul(add(x.x[k],y.x[k]),point(.5));
 c.normal[i]=unit(cross(diff(c.mid[b],c.mid[a]),diff(c.mid[d],c.mid[a])));
 if(!mode&&!positive(&c,i,c.normal[i])){c.reason=1;c.fi=i;c.fj=-1;goto done;}
 }
 build(&c,0,nf);visit(&c,0,0);
 done:out[0]=c.reason;out[1]=c.bound;out[2]=c.checked;out[3]=c.fi;out[4]=c.fj;out[5]=c.count;
 free(c.order);free(c.p);free(c.q);free(c.mid);free(c.normal);free(c.bern);free(c.tree);return c.reason;
}
