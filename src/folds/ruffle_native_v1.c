/* C11 serial membrane and quadratic patch backend v1. No fast-math or threading. */
#include <math.h>
#include <stdlib.h>
#include <stdint.h>
static void cross(const double *a,const double *b,double *r) {
 r[0]=a[1]*b[2]-a[2]*b[1];r[1]=a[2]*b[0]-a[0]*b[2];r[2]=a[0]*b[1]-a[1]*b[0];
}
int ruffle_eval(int nv,int nf,const int64_t *f,const double *p,const double *lam,
 const double *a,const double *q,const int64_t *ptr,const int64_t *col,
 const double *val,double kappa,double *energy,double *grad) {
 double *work=calloc((size_t)nf*13,sizeof(double)); if(!work) return 2;
 double *normal=work,*size=work+3*nf,*edge=work+4*nf,*force=work+10*nf;
 energy[0]=energy[1]=0;for(int i=0;i<3*nv;i++)grad[i]=0;
 for(int i=0;i<nf;i++) {
  double *e=edge+6*i, j[6],c[4],g[6],w=a[i]*lam[i]*lam[i];
  const double *t=q+4*i;
  for(int b=0;b<2;b++)for(int d=0;d<3;d++)e[3*b+d]=p[3*f[3*i+b+1]+d]-p[3*f[3*i]+d];
  for(int b=0;b<2;b++)for(int d=0;d<3;d++)j[3*b+d]=(t[2*b]*e[d]+t[2*b+1]*e[3+d])/lam[i];
  for(int b=0;b<2;b++)for(int h=0;h<2;h++) {
   c[2*b+h]=-(b==h);for(int d=0;d<3;d++)c[2*b+h]+=j[3*b+d]*j[3*h+d];
   energy[0]+=w*c[2*b+h]*c[2*b+h]/8;
  }
  for(int b=0;b<2;b++)for(int d=0;d<3;d++) {
   double r=0;for(int h=0;h<2;h++)for(int k=0;k<2;k++)r+=t[2*h+b]*c[2*h+k]*j[3*k+d];
   g[3*b+d]=w*r/(2*lam[i]);
  }
  for(int d=0;d<3;d++) {
   grad[3*f[3*i]+d]-=g[d]+g[3+d];grad[3*f[3*i+1]+d]+=g[d];grad[3*f[3*i+2]+d]+=g[3+d];
  }
  double *n=normal+3*i;cross(e,e+3,n);size[i]=sqrt(n[0]*n[0]+n[1]*n[1]+n[2]*n[2]);
  if(size[i]<1e-12 || !isfinite(size[i])) {free(work);return 1;}
  for(int d=0;d<3;d++)n[d]/=size[i];
 }
 free(work);return 0;
}
int patch_bend(int nv,const double *p,const int64_t *ptr,const int64_t *col,const double *val,
 const double *X,const double *w,double *energy,double *grad) {
 int64_t nnz=ptr[nv];
 double *buf=calloc((size_t)nv*37,sizeof(double));
 if(!buf) return 2;
 double *D=buf,*dD=buf+15*nv,*N=buf+30*nv,*dN=buf+33*nv,*size=buf+36*nv;
 *energy=0;
 for(int i=0;i<nv;i++) {
  for(int64_t j=ptr[i];j<ptr[i+1];j++)for(int k=0;k<5;k++)for(int d=0;d<3;d++)D[(k*nv+i)*3+d]+=val[k*nnz+j]*p[3*col[j]+d];
  cross(D+3*i,D+3*nv+3*i,N+3*i);size[i]=sqrt(N[3*i]*N[3*i]+N[3*i+1]*N[3*i+1]+N[3*i+2]*N[3*i+2]);
  if(size[i]<1e-12 || !isfinite(size[i])) {free(buf);return 1;}
  for(int d=0;d<3;d++)N[3*i+d]/=size[i];
  for(int k=2;k<5;k++) {
   double b=0;for(int d=0;d<3;d++)b+=D[(k*nv+i)*3+d]*N[3*i+d];
   double c=w[i]*b*(k==3?2:1);*energy+=c*b/2;
   for(int d=0;d<3;d++){dD[(k*nv+i)*3+d]=c*N[3*i+d];dN[3*i+d]+=c*D[(k*nv+i)*3+d];}
  }
 }
 for(int i=0;i<nv;i++) {
  double s2=0;int count=ptr[i+1]-ptr[i]-1;
  for(int64_t j=ptr[i];j<ptr[i+1];j++) {double dx=X[2*col[j]]-X[2*i],dy=X[2*col[j]+1]-X[2*i+1];s2+=dx*dx+dy*dy;}
  s2/=count;
  for(int64_t j=ptr[i];j<ptr[i+1];j++) {
   int v=col[j];if(v==i)continue;
   double dx=X[2*v]-X[2*i],dy=X[2*v+1]-X[2*i+1];
   double C[5]={dx,dy,dx*dx/2,dx*dy,dy*dy/2},r[3],b=0;
   for(int d=0;d<3;d++) {
    r[d]=p[3*v+d]-p[3*i+d];for(int k=0;k<5;k++)r[d]-=C[k]*D[(k*nv+i)*3+d];
    b+=r[d]*N[3*i+d];
   }
   double distance2=dx*dx+dy*dy;
   double c=w[i]*b/(distance2*distance2);*energy+=c*b/2;
   for(int d=0;d<3;d++) {
    grad[3*v+d]+=c*N[3*i+d];grad[3*i+d]-=c*N[3*i+d];dN[3*i+d]+=c*r[d];
    for(int k=0;k<5;k++)dD[(k*nv+i)*3+d]-=C[k]*c*N[3*i+d];
   }
  }
 }
 for(int i=0;i<nv;i++) {
  double dot=0,B[3],a[3],b[3];for(int d=0;d<3;d++)dot+=N[3*i+d]*dN[3*i+d];
  for(int d=0;d<3;d++)B[d]=(dN[3*i+d]-N[3*i+d]*dot)/size[i];
  cross(D+3*nv+3*i,B,a);cross(B,D+3*i,b);
  for(int d=0;d<3;d++) {dD[3*i+d]+=a[d];dD[3*nv+3*i+d]+=b[d];}
  for(int64_t j=ptr[i];j<ptr[i+1];j++)for(int k=0;k<5;k++)for(int d=0;d<3;d++)grad[3*col[j]+d]+=val[k*nnz+j]*dD[(k*nv+i)*3+d];
 }
 free(buf);return 0;
}
