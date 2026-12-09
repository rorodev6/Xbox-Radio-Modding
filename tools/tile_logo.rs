#[path="gfx10.rs"]
mod gfx10;
// Reads logo.dds (256x256 BC1 "DXT1", or BC7 in a DX10 header) and writes logo.tiled in S4K order.
fn main() {
    let dds = std::fs::read("logo.dds").unwrap();
    let (data, bpe) = if &dds[84..88] == b"DXT1" {
        assert_eq!(dds.len(), 128 + 32768);
        (&dds[128..], 8u32)
    } else {
        assert_eq!(&dds[84..88], b"DX10");
        assert_eq!(u32::from_le_bytes([dds[128], dds[129], dds[130], dds[131]]), 98, "DX10 DDS must be BC7_UNORM");
        assert_eq!(dds.len(), 148 + 65536);
        (&dds[148..], 16u32)
    };
    let layout = gfx10::Layout::new(gfx10::Swizzle::S4K, 64, 64, 1, bpe).unwrap();
    assert_eq!(layout.total, 4096 * bpe as u64);
    let b = bpe as usize;
    let mut tiled = vec![0; layout.total as usize];
    for y in 0..64 {
        for x in 0..64 {
            let from = (y * 64 + x) as usize * b;
            let to = layout.addr(0, 0, x, y) as usize;
            tiled[to..to + b].copy_from_slice(&data[from..from + b]);
        }
    }
    std::fs::write("logo.tiled", tiled).unwrap();
}
