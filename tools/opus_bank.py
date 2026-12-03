"""Encode replacement music into the existing interleaved Opus bank layout."""
import io, struct, subprocess
from functools import lru_cache

@lru_cache(maxsize=8)
def encoded(bitrate):
    raw=subprocess.check_output([str(ffmpeg),"-v","error","-stream_loop","-1","-i",str(track),
        "-map","0:a:0","-t",str(max_seconds),"-ar","48000","-ac","2","-c:a","libopus",
        "-b:a",f"{bitrate}k","-vbr","off","-frame_duration","20","-f","opus","pipe:1"])
    return list(read_ogg(raw))[2:]

def layout(b):
    flags,n,hl=struct.unpack_from("<III",b,4)
    start=16+4*bool(flags&0x400000)+2*n*bool(flags&0x10000)+4*(n+1)*bool(flags&0x200000)
    first,=struct.unpack_from("<I",b,start)
    assert first&0x1fffffff==0
    for i in range(first>>29):
        desc,=struct.unpack_from("<Q",b,start+4*n+8*i)
        if desc>>56==0x48:
            return struct.unpack_from("<III",b,desc&0xfffffff)
    raise ValueError("Missing Opus stream format")
def read_packets(data):
    curr=0
    while curr+2<=len(data):
        sz=struct.unpack_from("<H",data,curr)[0]
        if not sz: break
        assert curr+2+sz<=len(data)
        yield data[curr+2:curr+2+sz]
        curr+=2+sz
def frames(p):
    cfg=p[0]>>3
    frame=([480,960,1920,2880][cfg&3] if cfg<12 else [480,960][cfg&1] if cfg<16 else [120,240,480,960][cfg&3])
    return frame*([1,2,2,p[1]&63][p[0]&3])
def read_ogg(raw):
    f=io.BytesIO(raw)
    packet=bytearray()
    while head:=f.read(27):
        assert head[:4]==b"OggS"
        for sz in f.read(head[26]):
            packet.extend(f.read(sz))
            if sz!=255:
                yield bytes(packet)
                packet.clear()

def prepare(original,data_offset,bank_len):
    nblocks,block_size,channels=layout(original)
    assert channels==1 and block_size==0x80000
    assert nblocks==(bank_len-data_offset+block_size-1)//block_size
    slots=[]
    patched=bytearray(original)
    for start in range(data_offset,bank_len,block_size):
        count=struct.unpack_from("<I",original,start+4)[0]
        assert struct.unpack_from("<I",original,start+8)[0]==0
        prefix=((24+4*count+2047)//2048)*2048
        addrs=list(range(start+prefix,start+prefix+count*2048,2048))
        old=[list(read_packets(original[at:at+2048])) for at in addrs]
        assert all(seq and all(frames(p)==960 and p[0]&4 for p in seq) for seq in old)
        total=sum(map(len,old))
        first=struct.unpack_from("<I",original,start+24)[0]&0x7fffffff
        pos=first
        for i,seq in enumerate(old):
            mark=struct.unpack_from("<I",original,start+24+4*i)[0]
            assert mark&0x7fffffff==pos,(i,mark,pos)
            pos+=1920*len(seq)
        per,extra=divmod(total,count)
        pos=first
        for i,at in enumerate(addrs):
            n=per+(i<extra)
            mark=struct.unpack_from("<I",original,start+24+4*i)[0]
            struct.pack_into("<I",patched,start+24+4*i,(mark&0x80000000)|pos)
            slots.append((at,n))
            pos+=1920*n
    needed=sum(n for _,n in slots)
    bitrate=min(96,(2048//max(n for _,n in slots)-3)*8//20)

    packets=encoded(bitrate)[:needed]
    assert len(packets)==needed and all(frames(p)==960 and p[0]&4 for p in packets)
    index=0
    for at,n in slots:
        data=b"".join(struct.pack("<H",len(p))+p for p in packets[index:index+n])
        assert len(data)<=2048
        patched[at:at+2048]=data.ljust(2048,b"\0")
        assert list(read_packets(patched[at:at+2048]))==packets[index:index+n]
        index+=n
    assert index==needed
    assert patched[:data_offset]==original[:data_offset]
    return patched
