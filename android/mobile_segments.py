"""Temporary checkpoint replay of the hardware trial with bounded material diagnostics."""
from pathlib import Path
import sys
import mobile_depth
import mobile_checkpoint
from profile_frontend import once

def generate(base,out,game,mode):
    if mode not in ("audit","joined","palette","cutout"): raise ValueError(mode)
    mobile_depth.generate(base,out,game)
    mobile_checkpoint.patch(game,Path(__file__).parent,out)
    f=out/"hwdraw.cpp"
    hw=f.read_text()
    # Sample material frequency in the live classification. Bounded output, no assets.
    anchor="Look classify(const std::uint32_t *s, bool decodable) {"
    hw=once(hw,anchor,anchor+'''
    static unsigned calls=0;
    if ((++calls % 10007)==1 && calls<8000000)
        std::fprintf(stderr,"[material] flags=%x mask=%x z=%x modes=%x aref=%u fix=%u\\n",
                     s[0],s[4],s[6],s[7],s[8],s[9]);''')
    if mode=="cutout":
        # Bound the cost of the FB_ONLY pass. This does change edges, so a
        # benchmark here cannot validate a renderer for normal gameplay.
        hw=once(hw,
            "if ((afail == 1 || afail == 3) && zwrite) l.two_pass = true;",
            "if ((afail == 1 || afail == 3) && zwrite && !(afail==1 && atst==5 && (flags&8u))) l.two_pass = true;")
        shader=out/"hw_wgsl.cpp"
        shader.write_text(once(shader.read_text(),"if (!ok && fail == 3u) {",
            """if (!ok && fail == 1u && (modes & 7u)==5u && (setups[b] & 8u)!=0u && (setups[b] & 544u)==512u) { discard; }
        if (!ok && fail == 3u) {"""))
        hw=once(hw,"[mobile-z]","[cutout] [mobile-z]")
    f.write_text(hw)
    if mode=="palette":
        f=out/"game.cpp"
        f.write_text(once(f.read_text(),'if(raster) {','''if(raster) {
        setenv("PS2_GPU_HW_PAL_VERTEX","1",1);'''))
    if mode=="joined":
        f=out/"game.cpp"
        # Deliberately approximate upper bound. Never run on a player save or ship.
        f.write_text(once(f.read_text(),'if(raster) {','''if(raster) {
        setenv("PS2_GPU_HW_INDEP","0",1);
        std::fprintf(stderr,"[joined] diagnostic only, overlap safeguards disabled\\n");'''))

if __name__=="__main__":
    generate(Path(sys.argv[1]), Path(sys.argv[2]),sys.argv[3],sys.argv[4])
