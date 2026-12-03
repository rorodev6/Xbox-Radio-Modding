#[path="gfx10.rs"]
mod gfx10;
fn main() {
    let dds = std::fs::read("logo.dds").unwrap();
    assert_eq!(&dds[84..88], b"DXT1");
    assert_eq!(dds.len(), 128 + 32768);
    let layout = gfx10::Layout::new(gfx10::Swizzle::S4K, 64, 64, 1, 8).unwrap();
    assert_eq!(layout.total, 32768);
    let mut tiled = vec![0; layout.total as usize];
    for y in 0..64 {
        for x in 0..64 {
            let from = 128 + (y * 64 + x) as usize * 8;
            let to = layout.addr(0, 0, x, y) as usize;
            tiled[to..to + 8].copy_from_slice(&dds[from..from + 8]);
        }
    }
    std::fs::write("logo.tiled", tiled).unwrap();
}
