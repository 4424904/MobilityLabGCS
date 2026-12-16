// UV 공간 삼각형 래스터라이즈: 정점별 속성(3) 보간 → float 이미지. 사용: 바이너리 입출력
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
int main(int argc, char** argv){
  int S = atoi(argv[1]); FILE* f = fopen(argv[2], "rb"); int nv, nt; fread(&nv,4,1,f); fread(&nt,4,1,f);
  float* uv = malloc(nv*8); float* at = malloc(nv*12); int* T = malloc(nt*12);
  fread(uv,8,nv,f); fread(at,12,nv,f); fread(T,12,nt,f); fclose(f);
  float* img = calloc((size_t)S*S*4, 4);
  for(int t=0;t<nt;t++){
    int a=T[3*t],b=T[3*t+1],c=T[3*t+2];
    float ax=uv[2*a]*S-.5f, ay=uv[2*a+1]*S-.5f, bx=uv[2*b]*S-.5f, by=uv[2*b+1]*S-.5f, cx=uv[2*c]*S-.5f, cy=uv[2*c+1]*S-.5f;
    float den = (by-cy)*(ax-cx)+(cx-bx)*(ay-cy); if (fabsf(den)<1e-12f) continue;
    int x0=(int)floorf(fminf(ax,fminf(bx,cx)))-1, x1=(int)ceilf(fmaxf(ax,fmaxf(bx,cx)))+1;
    int y0=(int)floorf(fminf(ay,fminf(by,cy)))-1, y1=(int)ceilf(fmaxf(ay,fmaxf(by,cy)))+1;
    if(x0<0)x0=0; if(y0<0)y0=0; if(x1>S-1)x1=S-1; if(y1>S-1)y1=S-1;
    for(int y=y0;y<=y1;y++) for(int x=x0;x<=x1;x++){
      float w0=((by-cy)*(x-cx)+(cx-bx)*(y-cy))/den, w1=((cy-ay)*(x-cx)+(ax-cx)*(y-cy))/den, w2=1-w0-w1;
      float e=-0.02f; if(w0<e||w1<e||w2<e) continue;
      float* p = img + ((size_t)y*S+x)*4;
      for(int k=0;k<3;k++) p[k]=w0*at[3*a+k]+w1*at[3*b+k]+w2*at[3*c+k];
      p[3]=1;
    }
  }
  FILE* o=fopen(argv[3],"wb"); fwrite(img,4,(size_t)S*S*4,o); fclose(o); return 0;
}
