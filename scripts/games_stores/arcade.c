// Three original Win64 games. PREVIEW runs the same drawing code on the build host.
typedef unsigned int Color;
#define W 320
#define H 180
static Color pixels[H][W];
static int tick, x, y, speed, score, best, phase, lane, shot, sx, sy, cooldown;
static unsigned rng;
static int rnd(int n) { rng = rng * 1664525u + 1013904223u; return (rng >> 8) % n; }
static int limit(int v,int a,int b) { return v<a?a:v>b?b:v; }
static int dist(int v) { return v<0?-v:v; }
static void box(int a,int b,int w,int h,Color c) {
    int end=limit(a+w,0,W), bot=limit(b+h,0,H);
    for(int j=limit(b,0,H);j<bot;j++)
        for(int i=limit(a,0,W);i<end;i++) pixels[j][i]=c;
}
static void disk(int a,int b,int r,Color c) {
    int k=r;
    for(int i=0;i<=r;i++) {
        while(k*k+i*i>r*r) k--;
        box(a-k,b+i,2*k+1,1,c);
        box(a-k,b-i,2*k+1,1,c);
    }
}
static void sky(Color a,Color b,int h) {
    for(int i=0;i<h;i++) {
        Color c=0;
        for(int j=0;j<24;j+=8) c|=((((a>>j)&255)*(h-i)+((b>>j)&255)*i)/h)<<j;
        box(0,i,W,1,c);
    }
}
static void text(int a,int b,const char *s,int z,Color c) {
    // Five rows of three bits per glyph, from 0-9 through A-Z.
    static const unsigned short glyphs[]={
        075557,026227,071747,071717,055711,074717,074757,071111,075757,075717,
        025755,065656,074447,065556,074647,074644,074557,055755,072227,011157,
        055655,044447,057555,057775,075557,075744,075573,075665,074717,072222,
        055557,055552,055575,055255,055222,071247
    };
    for(;*s;s++,a+=4*z) {
        int id=(*s>='0' && *s<='9')?*s-'0':(*s>='A' && *s<='Z')?*s-'A'+10:-1;
        if(id<0) continue;
        for(int i=0;i<15;i++) if(glyphs[id]&(1<<(14-i))) box(a+(i%3)*z,b+i/3*z,z,z,c);
    }
}
static void number(int a,int b,int v) {
    char t[6]; t[5]=0;
    for(int i=4;i>=0;i--) { t[i]='0'+v%10; v/=10; }
    text(a,b,t,2,0xffffff);
}
static void stars(int n, int h) {
    for(int i=0;i<n;i++) box((i*97+i*i*11)%320, (i*53+tick%(h*3)/3)%h,1+i%2,1,0xffebdc);
}
static void reset(void) {
    tick=score=speed=lane=shot=cooldown=0;
    x=160; y=120; phase=1; rng=1539;
}
#if GAME == 0
#define TITLE "Neon Run"
static int cars[3], road[3];
static void car(int cx,int cy,int k, Color paint) {
    box(cx-12*k,cy+3*k,24*k,3*k,0x130e23);
    box(cx-10*k,cy,4*k,5*k,0x080824); box(cx+6*k,cy,4*k,5*k,0x080824);
    box(cx-7*k,cy-5*k,14*k,5*k,paint); box(cx-6*k,cy-4*k,12*k,3*k,0x221f51);
    box(cx-10*k,cy-k,20*k,5*k,paint); box(cx-9*k,cy,18*k,3*k,0x321538);
    for(int i=-7;i<=7;i+=14) box(cx+(i-2)*k,cy,4*k,2*k,0xffdfad);
    box(cx-2*k,cy+2*k,4*k,k,0xffffff);
}
static void update(int dir,int fire) {
    (void)fire;
    if(!tick) for(int i=0;i<3;i++){cars[i]=-i*50; road[i]=rnd(3)-1;}
    x=limit(x+dir*5,52,268);
    for(int i=0;i<3;i++){
        cars[i]+=2+limit(score/12,0,2);
        if(cars[i]>108) {cars[i]-=150;road[i]=rnd(3)-1;score++;}
        if(cars[i]>=72 && cars[i]<94 && dist(x-160-road[i]*cars[i])<37) phase=2;
    }
}
static void scene(void) {
    sky(0x160c43,0xff567e,90);
    stars(45,61); disk(160,59,37,0xffbb58);
    for(int i=0;i<7;i++) box(122,54+i*5,76,1+i/3,0xf85980);
    for(int i=0;i<45;i++) {
        int a=i*8, h=(i*71%37)*(dist(a-160)+30)/170;
        box(a,86-h,9,h+4,0x251443);
        box(a+2,88-h,2,h/2,0x7a3986);
    }
    box(0,88,W,92,0x380e50);
    for(int j=0;j<92;j++) {
        int w=23+j*3/2;
        if((j+120-tick%10)%10==0) box(0,88+j,320,1,0x982375);
        box(160-w,88+j,w*2,1,0x171433);
        for(int side=-1;side<=1;side+=2) {
            box(158+side*w,88+j,4,1,0x35f6ec);
            if((j+120-tick%12)%12<6) box(159+side*(w/3),88+j,2,1,0xcf65cc);
        }
    }
    for(int i=0;i<3;i++) if(cars[i]>0)
        car(160+road[i]*cars[i],88+cars[i]*3/4,1+cars[i]/65,0xff4b74);
    car(x,150,2,0x37efe2);
}
#elif GAME == 1
#define TITLE "Luna 9"
static int ex[6],ey[6];
static void update(int dir,int fire) {
    x=limit(x+dir*5,13,307);
    if(fire && !shot){shot=1;sx=x;sy=144;}
    if(shot && (sy-=8)<0) shot=0;
    for(int i=0;i<6;i++) {
        if(!tick) { ex[i]=28+i*52;ey[i]=12-i*24; }
        if(tick%2==0 || score>=12) ey[i]++;
        if(shot && dist(sx-ex[i])<13 && dist(sy-ey[i])<10) {
            score++; shot=0; ey[i]=-rnd(60)-20; ex[i]=18+rnd(284);
        }
        if(ey[i]>170 || (dist(ex[i]-x)<19 && dist(ey[i]-154)<12)) phase=2;
    }
}
static void scene(void) {
    sky(0x0e1236,0x532260,H);
    disk(236,54,42,0xa84b9d);disk(226,49,39,0x743d93);
    for(int i=0;i<100;i++)box(184+i,71-i/3,5,2,0xff9f97);
    stars(110,H);
    for(int i=0;i<6;i++){
        int a=ex[i], b=ey[i];
        disk(a,b,7,0xe56e62); box(a-10,b-1,21,5,0xffbe65);
        box(a-6,b-3,13,5,0x381c54); box(a-3,b-3,6,3,0xff5991);
        box(a-6,b+5,2,3,0xff6b6c);box(a+5,b+5,2,3,0xff6b6c);
    }
    if(shot){box(sx-2,sy,5,10,0x57d9fe);box(sx,sy,1,9,0xffffff);}
    box(x-2,161,5,7+tick%6,0xff8547);
    for(int i=0;i<14;i++) {
        box(x-i,146+i,1+i*2,1,0x6df9ff);
        box(x-i/3,141+i,1+i*2/3,1,0xffffff);
    }
    box(x-2,149,5,7,0x1a4978);
}
#else
#define TITLE "Cumbre"
static int rock;
static void update(int dir,int fire) {
    (void)dir;
    if(!tick){y=136;rock=290;}
    if(fire && y==136) speed=-12;
    y+=speed++; if(y>=136){y=136;speed=0;}
    rock-=4+limit(score/8,0,3);
    if(rock<-24) {rock=320+rnd(90);score++;}
    if(rock<71 && rock>42 && y>115) phase=2;
}
static void scene(void) {
    sky(0xff935d,0xffeb9a,147);disk(220,54,30,0xfff5c2);
    for(int k=0;k<2;k++)for(int i=0;i<W;i++){
        int p=(i+tick*(k+1)/3+37*k)%120;
        int top=41+k*38+dist(p-60);
        box(i,top,1,146-top,k?0x397477:0xb2656d);
        if(!k && top<54) box(i,top,1,5,0xffe8bf);
    }
    for(int i=0;i<10;i++){
        int a=(i*47+400-tick*2%400)%400-30;
        for(int j=0;j<33;j++) box(a-j/3,114+j,1+2*j/3,1,0x134652);
    }
    box(0,146,W,34,0x182b40);box(0,145,W,5,0xffcd72);
    for(int i=0;i<18;i++)box((i*19+342-tick*4%342)%342,155+i%5*3,8,2,0x88546a);
    box(rock,124,14,21,0x472247);box(rock+4,120,6,5,0xc05156);
    box(51,y-5,18,13,0xfe542c);box(54,y-14,14,10,0x142a42);
    box(59,y-11,11,4,0xffebbb);box(42,y-3,12,4,0xf54428);
    box(53,y+6,5,4,0x10182a);box(63,y+6,5,4,0x10182a);
}
#endif
static void frame(int left,int right,int fire) {
    if(!phase || phase==2) {
        if(fire && !cooldown) reset();
    }
    cooldown=fire;
    if(phase==1){update(right-left,fire); tick++; if(score>best)best=score;}
    scene();
    if(phase) {
        number(9,8,score);text(239,10,"TOP",1,0xffffff);number(260,8,best);
    }
    if(phase!=1) {
        box(78,74,164,32,0x11172e);box(78,74,164,2,0x77ffda);
        text(109,81,phase?"FIN DEL JUEGO":"PULSA ESPACIO",2,0xffffff);
        text(phase?107:133,96,phase?"ESPACIO PARA VOLVER A JUGAR":"ESC PARA SALIR",1,0x66ffce);
    }
}
#ifdef PREVIEW
#include <stdio.h>
int main(void) {
    reset();
    for(int i=0;i<(GAME==0?32:GAME==1?124:45);i++) {
        update(0,i==38 || i==117);tick++;
    }
    scene();
    return fwrite(pixels,1,sizeof(pixels),stdout)!=sizeof(pixels);
}
#else
#define API __declspec(dllimport)
API void *CreateWindowExA(unsigned,const char*,const char*,unsigned,int,int,int,int,void*,void*,void*,void*);
API void *GetDC(void*);
API int IsWindow(void*);
API short GetAsyncKeyState(int);
API int PeekMessageA(void*,void*,unsigned,unsigned,unsigned);
API long long DispatchMessageA(void*);
API int StretchDIBits(void*,int,int,int,int,int,int,int,int,const void*,const void*,unsigned,unsigned);
API void Sleep(unsigned);
API void ExitProcess(unsigned);
void entry(void) {
    void *win=CreateWindowExA(0,"STATIC",TITLE,0x90000000u,90,90,640,360,0,0,0,0);
    if(!win) ExitProcess(1);
    void *dc=GetDC(win);
    unsigned char msg[48];
    unsigned info[11]={40,W,-H,0x200001};
    reset();update(0,0);phase=0;
    while(IsWindow(win)) {
        while(PeekMessageA(msg,0,0,0,1)) DispatchMessageA(msg);
        if(GetAsyncKeyState(27)) break;
        frame(GetAsyncKeyState(37)!=0,GetAsyncKeyState(39)!=0,GetAsyncKeyState(32)!=0);
        if(!StretchDIBits(dc,0,0,640,360,0,0,W,H,pixels,info,0,0xcc0020)) ExitProcess(2);
        Sleep(30);
    }
    ExitProcess(0);
}
#endif
