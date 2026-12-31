"""Ahead-of-time adapter for trusted, freestanding Win64 games built by this project.
Preserve all relative addresses. ELF relocations bind only the supported imports.
"""
import struct
from pathlib import Path

def require(ok,reason):
    if not ok:
        raise ValueError(reason)

def adapt(exe,dlls):
    data=Path(exe).read_bytes()
    u16=lambda off:struct.unpack_from('<H',data,off)[0]
    u32=lambda off:struct.unpack_from('<I',data,off)[0]
    pe=u32(60)
    opt=pe+24
    require(data[:2]==b'MZ' and data[pe:pe+6]==b'PE\0\0\x64\x86' and
            u16(opt)==0x20b and u16(opt+68)==2,'Expected Windows x64 GUI PE32+')
    require(u16(pe+6)==3 and u16(pe+20)==240 and u32(opt+108)==16,'Unsupported PE layout')
    dirs=opt+112
    for index in range(16):
        require(index in (1,12) or not u32(dirs+index*8),'Unsupported PE directory '+str(index))
    sections=[]
    for i,expected in enumerate([b'.text',b'.rdata',b'.data']):
        off=opt+240+i*40
        size,addr,n,start=struct.unpack_from('<IIII',data,off+8)
        require(data[off:off+8].rstrip(b'\0')==expected and addr%4096==0 and
                0<size<=16777216 and start+n<=len(data),'Bad PE section')
        sections.append((addr,size,start,min(n,size)))
    (code,cs,co,cn),(ro,rs,ri,rn),(rw,ws,wi,wn)=sections
    require(code==4096 and code+cs<=ro<=code+cs+4096 and ro+rs<=rw<=ro+rs+4096 and
            cn==cs and rn==rs,'Unsupported layout')
    entry=u32(opt+16)
    require(code<=entry<code+cs,'Entry outside code')
    def ptr(va,n):
        require(ro<=va<=ro+rs-n,'Import outside .rdata')
        return ri+va-ro
    def string(va):
        i=ptr(va,1)
        return data[i:data.index(0,i,ri+rs)].decode('ascii')
    imports={}
    desc=u32(dirs+8)
    while True:
        lookup,_,_,name,slots=struct.unpack_from('<IIIII',data,ptr(desc,20))
        if not name:break
        library=string(name).upper()
        require(library.endswith('.DLL') and library[:-4] in dlls,'Unsupported DLL '+library)
        while True:
            hint=struct.unpack_from('<Q',data,ptr(lookup,8))[0]
            if not hint:break
            func=string(hint+2)
            require(func in dlls[library[:-4]].split(),'Unsupported import '+func)
            imports[ptr(slots,8)]=func
            slots+=8
            lookup+=8
        desc+=20
    require(imports,'No Win32 imports')
    asm=['.section .wintext,"ax",@progbits','.globl game_entry',
         f'.set game_entry, . + {entry-code}',f'.incbin "{exe}",{co},{cn}',
         '.section .windata,"aw",@progbits']
    last=ri
    for off,symbol in sorted(imports.items()):
        require(off>=last,'Overlapping imports')
        if off>last:asm.append(f'.incbin "{exe}",{last},{off-last}')
        asm.append('.quad '+symbol)
        last=off+8
    if last<ri+rs:asm.append(f'.incbin "{exe}",{last},{ri+rs-last}')
    asm.append(f'.zero {rw-ro-rs}')
    if wn:asm.append(f'.incbin "{exe}",{wi},{wn}')
    asm.append(f'.zero {ws-wn}')
    Path('guest.s').write_text('\n'.join(asm)+'\n')
    # Keep the original separation even when the host stub grows.
    return ['--section-start=.wintext=0x10000',f'--section-start=.windata={hex(0x10000+ro-code)}']
