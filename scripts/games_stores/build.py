"""Build the Windows releases, previews and LinuxRT packages with clang and LLD."""
import os, subprocess as sp, sys, struct, hashlib, zlib
from pathlib import Path
src = Path(__file__).resolve().parent
root = Path(os.environ.get("ZENOX_ROOT",src.parents[1])).resolve()
out = root / 'build/games'
out.mkdir(exist_ok=True,parents=True)
os.chdir(out)
rust = Path(sp.check_output(['rustc','--print','sysroot'],text=True).strip())
host = next(l.split()[1] for l in sp.check_output(['rustc','-vV'],text=True).splitlines() if l.startswith('host:'))
lld = rust/'lib/rustlib'/host/'bin/rust-lld'
def run(*args):sp.run(args,check=True)
flags = ['-O2','-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-asynchronous-unwind-tables','-fno-unwind-tables','-nostdinc','-Werror']
dlls={'USER32':'CreateWindowExA GetDC IsWindow GetAsyncKeyState PeekMessageA DispatchMessageA',
      'KERNEL32':'Sleep GetTickCount ExitProcess','GDI32':'StretchDIBits'}
games = [('neon','Neon Run'),('luna','Luna 9'),('cumbre','Cumbre')]
for dll,functions in dlls.items():
    Path(dll+'.def').write_text(f'LIBRARY {dll}.dll\nEXPORTS\n'+'\n'.join(functions.split())+'\n')
    run(lld,'-flavor','link','/lib','/machine:x64','/def:'+dll+'.def','/out:'+dll+'.lib')
run('nasm','-f','elf64',root/'apps/linux_crt_smoke/crt0.asm','-o','crt.o')
run('clang','--target=x86_64-linux-gnu',*flags,'-fPIE','-I',root/'apps/linux_xcb_check','-c',src/'win32.c','-o','win32.o')
for n,(ident,title) in enumerate(games):
    define=f'-DGAME={n}'
    run('clang','--target=x86_64-windows-msvc',*flags,define,'-c',src/'arcade.c','-o',ident+'.obj')
    run(lld,'-flavor','link','/entry:entry','/nodefaultlib','/timestamp:0','/subsystem:windows','/machine:x64','/out:'+ident+'.exe',ident+'.obj',*[d+'.lib' for d in dlls])
    run('clang','-O2','-DPREVIEW',define,src/'arcade.c','-o','preview')
    Path(ident+'.bgra').write_bytes(sp.check_output(['./preview']))
    pixels=list(struct.iter_unpack('<I', Path(ident+'.bgra').read_bytes()))
    palette=list(dict.fromkeys(pixels))
    indices={rgb:i for i,rgb in enumerate(palette)}
    colors=b''.join(struct.pack('<I',*rgb) for rgb in palette)
    Path(ident+'.img').write_bytes(colors.ljust(1024,b'\0')+bytes(indices[rgb] for rgb in pixels))
    from pe64 import adapt
    layout=adapt(ident+'.exe',dlls)
    run('clang','--target=x86_64-linux-gnu','-c','guest.s','-o','guest.o')
    run(lld,'-flavor','gnu','-m','elf_x86_64','-pie','-z','noexecstack','--no-as-needed',
        '-dynamic-linker','/lib64/ld-linux-x86-64.so.2','-e','_start',*layout,'-o',ident+'.elf',
        'crt.o','win32.o','guest.o',root/'LINUXRT/LIB/RTB0267.6',root/'LINUXRT/USR/LIB/RTB0484.1')
    package=out/ident
    package.mkdir(exist_ok=True)
    path=f'opt/games/{ident}.elf'.encode()
    image=Path(ident+'.elf').read_bytes()
    records=struct.pack('<HIII',len(path),len(image),0,len(image))+path+image
    payload={ident.upper()+'.APP':f'NAME={title}\nCMD=elfapp x11 /compat/linux/{path.decode()}\n'.encode(),
             '0001.z':zlib.compress(records,9)}
    sums=''
    for filename,content in payload.items():
        (package/filename).write_bytes(content)
        sums+=hashlib.sha256(content).hexdigest()+'  '+filename+'\n'
    (package/'SHA256SUMS').write_text(sums)
    print(title,len(image),len(payload['0001.z']))
