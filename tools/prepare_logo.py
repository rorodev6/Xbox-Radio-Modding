"""Write a new UI texture store from a prepared tiled BC1 or BC7 logo."""
import argparse,json,shutil,struct,sys,zlib
from pathlib import Path
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--store",type=Path,required=True)
parser.add_argument("--index",type=Path,required=True)
parser.add_argument("--hash",required=True)
parser.add_argument("--tiled",type=Path,required=True)
parser.add_argument("--out",type=Path,required=True)
args=parser.parse_args()
if sys.flags.optimize: raise SystemExit("Run Python without -O.")
src=args.store.resolve(strict=True)
out=args.out.resolve()
if out.exists() or out==src: raise SystemExit("Output must be a new file.")
entry=json.loads(args.index.read_text(encoding="utf-8-sig"))["textures"]
hash_id=args.hash.removeprefix("0x")
t,=[x for x in entry if x["hash"]==int(hash_id,16)]
raw=args.tiled.read_bytes()
assert (t["width"],t["height"],t["dxgi_format"],t["size"],(t["d1"]>>24)&15,len(raw)) in ((256,256,71,32768,1,32768),(256,256,98,65536,1,65536)), "supported: 256x256 one-mip BC1_UNORM or BC7_UNORM"
out.parent.mkdir(parents=True,exist_ok=True)
def physical(a):return (a&0x3ffffff)<<8
def virtual(a,b):return 0x1000+(b&0xfffff)*0x4000+(a>>30)*0x1000
with src.open("rb") as f:
 h=f.read(24); n=struct.unpack_from("<I",h,4)[0]
 rows=list(struct.iter_unpack("<II",f.read((n-1)*8)))
 first=physical(rows[0][0])
 f.seek(0)
 prefix=bytearray(f.read(first))
 i,=[i for i,(a,b) in enumerate(rows[:-1]) if virtual(a,b)<=t["virt"] and virtual(*rows[i+1])>=t["virt"]+len(raw)]
 a,b=rows[i]
 assert ((a>>24)&0x3c)==0x20
 start=physical(a); end=physical(rows[i+1][0])
 f.seek(start)
 old=zlib.decompress(f.read(end-start-(b>>20)))
 assert len(old)==virtual(*rows[i+1])-virtual(a,b)
 at=t["virt"]-virtual(a,b)
 new=old[:at]+raw+old[at+len(raw):]
 assert len(new)==len(old)
 packed=zlib.compress(new,9)
 pad=(-len(packed))%256
 chunk=packed+b"\0"*pad
 delta=len(chunk)-(end-start)
 struct.pack_into("<II",prefix,24+8*i,a,(b&0xfffff)|(pad<<20))
 for j,(aa,bb) in enumerate(rows[i+1:],i+1):
  off=physical(aa)
  if not off:continue
  assert off+delta>0 and (off+delta)>>8<=0x3ffffff
  struct.pack_into("<II",prefix,24+8*j,(aa&0xfc000000)|((off+delta)>>8),bb)
 with out.open("xb") as g:
  g.write(prefix)
  f.seek(first)
  remain=start-first
  while remain:
   part=f.read(min(remain,8<<20)); assert part
   g.write(part); remain-=len(part)
  g.write(chunk)
  f.seek(end); shutil.copyfileobj(f,g,8<<20)
assert out.stat().st_size==src.stat().st_size+delta
print(hash_id)
