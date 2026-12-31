// Win64 calling convention at the import boundary. All graphics and input
// stay in an ordinary LinuxRT process using libxcb.
#include "xcb_abi.h"
#define WIN __attribute__((ms_abi))
struct timespec { long sec, nsec; };
extern int nanosleep(const struct timespec *, struct timespec *);
extern int clock_gettime(int, struct timespec *);
extern void free(void *);
extern void exit(int);
extern long write(int,const void *,size_t);
extern int strcmp(const char *,const char *);
extern size_t strlen(const char *);
extern xcb_cookie xcb_put_image(xcb_connection_t *,u8,u32,u32,u16,u16,i16,i16,u8,u8,u32,const u8 *);
extern xcb_cookie xcb_change_property(xcb_connection_t *,u8,u32,u32,u32,u8,u32,const void *);
extern WIN void game_entry(void);

static xcb_connection_t *conn;
static u32 window,gc;
static short keys[256];
static int alive, started;
static void logline(const char *s){write(1,s,strlen(s));}
static int checked(xcb_cookie cookie) {
    xcb_generic_error_t *err=xcb_request_check(conn,cookie);
    if(err){free(err);return 0;}
    return !xcb_connection_has_error(conn);
}
WIN void *CreateWindowExA(u32 ex,const char *cls,const char *name,u32 style,int x,int y,
    int w,int h,void *parent,void *menu,void *instance,void *param) {
    if(conn || w!=640 || h!=360 || strcmp(cls,"STATIC"))return 0;
    int screen_id=0;
    conn=xcb_connect(":0",&screen_id);
    if(!conn || xcb_connection_has_error(conn))return 0;
    xcb_screen_t *screen=xcb_setup_roots_iterator(xcb_get_setup(conn)).data;
    if(!screen || screen->root_depth!=24)return 0;
    window=xcb_generate_id(conn);gc=xcb_generate_id(conn);
    u32 opts[]={0x10142b,3|(1<<15)|(1<<17)|(1<<21)};
    if(!checked(xcb_create_window_checked(conn,24,window,screen->root,0,0,w,h,
        0,1,screen->root_visual,2|2048,opts))) return 0;
    xcb_change_property(conn,0,window,39,31,8,strlen(name),name);
    if(!checked(xcb_create_gc_checked(conn,gc,window,0,0)) ||
       !checked(xcb_map_window_checked(conn,window)))return 0;
    alive=1;
    logline("Games Stores | Win64 | ");logline(name);logline("\n");
    return &window;
}
WIN void *GetDC(void *hwnd) {return hwnd==&window?&gc:0;}
WIN int IsWindow(void *hwnd) {return hwnd==&window && alive && !xcb_connection_has_error(conn);}
WIN short GetAsyncKeyState(int k) {
    if(k<0 || k>255)return 0;
    short state=keys[k];keys[k]&=0x8000;
    return state;
}
// Static windows have no application callback. Pump events into the key
// state and remember short presses even when release arrived in this frame.
WIN int PeekMessageA(void *msg,void *hwnd,u32 lo,u32 hi,u32 remove) {
    xcb_generic_event_t *event;
    while((event=xcb_poll_for_event(conn))) {
        u8 type=event->response_type&127;
        if(type==2 || type==3){
            int code=((xcb_input_event_t*)event)->detail;
            int key=code==9?27:code==65?32:code==113?37:code==114?39:0;
            if(key)keys[key]=type==2?(short)0x8001:(keys[key]&1);
            if(type==2 && key==32 && !started){started=1;logline("Games Stores | PLAY\n");}
        }
        if(type==10) for(int j=0;j<256;j++)keys[j]=0;
        if(type==17){logline("DestroyNotify\n");alive=0;}
        free(event);
    }
    return 0;
}
WIN long long DispatchMessageA(void *msg) {return 0;}
WIN int StretchDIBits(void *dc,int dx,int dy,int dw,int dh,int sx,int sy,int sw,int sh,
                       const u32 *pixels,const u32 *info,u32 usage,u32 rop) {
    if(dc!=&gc || dx || dy || sx || sy || dw!=640 || dh!=360 || sw!=320 || sh!=180 ||
       !info || !pixels || info[0]!=40 || info[1]!=320 || (int)info[2]!=-180 ||
       info[3]!=0x200001 || info[4] || usage || rop!=0xcc0020)return 0;
    static u32 strip[6][640];
    for(int i=0;i<dh;i+=6){
        for(int y=0;y<6;y++)for(int x=0;x<640;x++)
            strip[y][x]=pixels[((i+y)/2)*320+x/2];
        xcb_put_image(conn,2,window,gc,640,6,0,i,0,24,sizeof(strip),(const u8*)strip);
    }
    if(xcb_flush(conn)<=0){logline("XCB flush failed\n");return 0;}
    static int count;
    if(++count==3)logline("Games Stores | frame 3\n");
    return sh;
}
WIN u32 GetTickCount(void) {
    struct timespec t={0};clock_gettime(1,&t);
    return (u32)(t.sec*1000+t.nsec/1000000);
}
WIN void Sleep(u32 ms) {
    struct timespec t={ms/1000,(ms%1000)*1000000L};nanosleep(&t,0);
}
WIN void ExitProcess(u32 result) {
    if(conn)xcb_disconnect(conn);
    exit((int)result);
}
int main(void) {game_entry();return 0;}
