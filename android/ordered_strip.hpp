// Private single-GS trial. A strip is one ordered vertex range, including
// ADC vertices, and an ordered list of starting indices of surviving triples.
#pragma once
#include "strip_span.hpp"
#include "ordered_upload.hpp"
#include <bit>
#include <cstdio>

namespace ordered_strip {
using mobile_strip::u64;
using mobile_strip::u32;
using mobile_strip::Word;
using mobile_strip::Clip;
enum Mode : int { Control, Indexed, Spans, Both, Forced, SmallTiles, Native, PrivateZ, PrivatePair,
                  Trusted, Lean, LeanTrusted, LeanPair, LargeTiles, Hits, Taps, HitsTaps,
                  LevelZero, Modulate, DirectReuse, ModulateReuse, PaletteOne, PaletteEight,
                  TapsZero, TapsModulate, TapsReuse, TapsModulateReuse, TapsSwizzle,
                  IndexedMip, IndexedUnroll, IndexedVector, MixedAlpha, MixedSolid, IndexedSolid,
                  ReusePaletteOne, ReusePaletteEight, TapsRing,
                  ReuseSprite16, PaletteSprite16, TapsSprite16,
                  ReuseUpload, PaletteUpload, TapsUpload,
                  ReuseFeedback, PaletteFeedback, TapsFeedback, PrefixModulate, TapsTour, TapsPalette,
                  ReuseSweep, TapsColumns, ReuseLanes, TapsLanes, ReuseInset, TapsInset,
                  ReuseOverlay, TapsOverlay, TourUpload, FeedbackPrefix, FeedbackUpload, FeedbackInset, TourRing,
                  ReuseRaw, ReuseDual, TourStack, FeedbackStack, RallyStack };
inline Mode mode=Control;
// The stacks run several checked savings together: World Tour on top of TapsTour, DTM on top of ReuseFeedback, WRC: Rally
// Evolved on top of Taps. Its depth is Z32, so only the parts that do not name a TOCA draw can match there.
// Each part is one that a mode above has alone. A batch takes at most one shader, so the parts do not touch each other.
enum Part : unsigned { Uploads=1, Palette=2, Columns=4, Lanes=8, Inset=16, Overlay=32, Sweep=64, Mips=128, Plain=256 };
inline unsigned parts=511;
inline bool stack(){ return mode==TourStack || mode==FeedbackStack || mode==RallyStack; }
inline bool part(Part p){ return stack() && (parts&p) && (mode!=RallyStack || (p&(Uploads|Palette))); }
// Which shader a finished batch gets. 0 to 3 are the older pipelines; a mode of its own puts its shader in 2.
enum Kind : unsigned { NoKind, KindOverlay=4, KindInset, KindLanes, KindColumns, KindSweep, KindRaw, KindMips, KindPlain, KindWide, KindWideMips, Kinds };
inline bool trace=false;
inline u32 clock_first=0;
u32 marker();
struct Stats {
    u64 calls=0,accepted=0,format=0,partial=0,unsupported=0,forced=0;
    u64 vertices=0,adc=0,kicks=0,culled=0,sent=0;
};
inline Stats totals;
struct BatchStats {
    u64 batches=0,eligible=0,prims=0,selected=0,bounds=0,alias=0,texture=0,kind=0,state=0;
};
inline BatchStats batches;
inline u64 specialized=0,specialized_prims=0;
inline u64 indexed_batches=0,indexed_prims=0;
inline u64 solid_batches=0,solid_prims=0;
inline u64 sprite_batches=0,sprite_prims=0,sprite_depth=0,sprite_blend=0,sprite_snapshot=0;
struct Feedback {
    u64 batches=0,prims=0,t8h=0,ct32=0;
};
inline Feedback promoted;
inline u64 prefix_sprites=0,prefix_batches=0,prefix_prims=0;
inline u64 tour_batches=0,tour_prims=0;
inline u64 sweep_batches=0,sweep_prims=0,sweep_pages=0;
inline u64 column_batches=0,column_double=0;
inline u64 lane_batches=0,lane_depth=0,lane_blend=0,lane_blocks=0;
inline u64 inset_batches=0,inset_prims=0,inset_setups=0,inset_tiles=0,inset_entries=0;
inline u64 overlay_batches=0,overlay_prims=0,overlay_setups=0,overlay_tiles=0,overlay_entries=0;
inline u64 raw_batches=0,raw_prims=0,raw_sprites=0,raw_setups=0,raw_tiles=0,raw_entries=0;
inline u64 wide_batches=0,wide_prims=0;
inline u64 pre_ops=0,pre_commands=0,pre_dead=0,pre_settled=0,pre_why[5]{};      // texture uploads and palette loads, the commands they went out in, those left out, and batches kept open
inline u64 dual_batches=0,dual_prims=0,dual_setups=0;
inline u64 worker_materials=0;
inline u64 direct_reuses=0,decode_jobs=0,decode_words=0;
inline u64 prefix_loads=0,prefix_groups=0,prefix_fallback=0;
// A ring cut still emits every pending palette, decode and draw. Only the
// submit is optional, at most once until the next real queue submission.
struct Ring {
    struct Field {
        u32 loads=0,commands=0,cuts=0,deferred=0,submits=0;
        u32 batches=0,prims=0,jobs=0,words=0;
    };
#if defined(TOCA_CLIO) && defined(TOCA_ENDURANCE)
    // The same APK must pass the original World Tour replay gates. Only
    // the live JNI setup, before worker creation, selects the Clio grid.
    static inline u32 first=5400;
    static constexpr u32 count=79700-7100;
#elif defined(TOCA_CLIO)
    // Include the first draw after restoring the grid, before its first kVblank.
    static constexpr u32 first=7100,count=90000-first;
#else
    static constexpr u32 first=5400,count=1000;
#endif
    Field fields[count]{};
    u32 loads=0,commands=0,cuts=0,deferred=0,blocks[10]{};
    bool pending=false;
    Field* at(u32 field){
#ifdef TOCA_CLIO
        if(!field && first==7100) field=first;
#endif
        return field>=first && field<first+(first==5400 ? 1000 : count) ? &fields[field-first] : nullptr;
    }
    void cut(u32 field,bool join){
        ++cuts;
        if(auto* f=at(field)){
            ++f->cuts;
            f->deferred+=join;
        }
        if(!join) return;
        pending=true;
        ++deferred;
        if(field>=first && field<first+1000) ++blocks[(field-first)/100];
    }
};
inline Ring ring;
inline bool join_uploads(){ return mode==ReuseUpload || mode==PaletteUpload || mode==TapsUpload || mode==TourUpload || mode==FeedbackUpload || part(Uploads); }
inline bool upload_trial(){ return mode==Taps || mode==TapsModulateReuse || mode>=ReusePaletteOne; }
inline bool feedback(){ return mode==ReuseFeedback || mode==PaletteFeedback || mode==TapsFeedback || mode==FeedbackPrefix || mode==FeedbackUpload || mode==FeedbackInset || mode==FeedbackStack; }
inline bool prefix_modulate(){ return mode==PrefixModulate || mode==FeedbackPrefix; }
inline bool tour(){ return mode==TapsTour || mode==TourUpload || mode==TourRing || mode==TourStack; }
inline bool defer_ring(){ return mode==TapsRing || mode==TourRing; }
inline bool sweep(){ return mode==ReuseSweep || part(Sweep); }
inline bool columns(){ return mode==TapsColumns || part(Columns); }
inline bool lanes(){ return mode==ReuseLanes || mode==TapsLanes || part(Lanes); }
inline bool inset(){ return mode==ReuseInset || mode==TapsInset || mode==FeedbackInset || part(Inset); }
inline bool overlay(){ return mode==ReuseOverlay || mode==TapsOverlay || part(Overlay); }
inline bool raw(){ return mode==ReuseRaw; }
inline bool dual(){ return mode==ReuseDual; }
inline bool tile_material(){ return sweep() || columns() || lanes() || inset() || overlay() || raw(); }
inline bool ring_trial(){ return mode==Taps || mode==TapsRing || mode==TapsSprite16 || mode==TapsUpload || mode==TapsFeedback || tour() || mode==TapsPalette || columns() || mode==TapsLanes || mode==TapsInset || mode==TapsOverlay; }
inline bool sprite16(){ return mode==ReuseSprite16 || mode==PaletteSprite16 || mode==TapsSprite16; }
inline bool reuse_palette(){ return mode==ReusePaletteOne || mode==ReusePaletteEight || mode==PaletteSprite16 || mode==PaletteUpload || mode==PaletteFeedback; }
inline u32 palette_width(){
    if(stack()) return part(Palette) ? 1 : 0;
    if(mode==PaletteOne || mode==TapsPalette || (reuse_palette() && mode!=ReusePaletteEight)) return 1;
    if(mode==PaletteEight || mode==ReusePaletteEight) return 8;
    return 0;
}
// In one uninterrupted CLUT command VRAM is immutable. Entries 0..15
// always come from the current record, 16..255 from the last full load
// or the initial slot, and 256..511 only from that initial slot.
inline bool plan_prefix(u32* records,u32 count,u32 slots,bool write=true){
    if(!count || count>=slots || records[0]>=slots) return false;
    u32 last=~0u,slot=records[0];
    for(u32 i=0;i<count;++i){
        u32* r=records+i*12;
        if(r[0]!=slot || r[1]!=(slot+1)%slots || r[2]>=16384 || r[3] || r[4] || r[6]>1 ||
           r[10]!=((r[6]?256u:16u)<<16)) return false;
        if(write) r[11]=last;
        if(r[6]) last=r[2];
        slot=r[1];
    }
    return true;
}
inline bool indexed_mip(){ return mode>=IndexedMip && mode<=IndexedSolid; }
inline bool mixed_alpha(){ return mode==MixedAlpha || mode==MixedSolid; }
inline bool solid(){ return mode==MixedSolid || mode==IndexedSolid; }
inline bool reuse_trial(){ return mode==FeedbackStack || (!stack() && (mode==ReuseSprite16 || mode==ReuseUpload || mode==ReuseFeedback || mode==FeedbackUpload || mode==FeedbackInset || prefix_modulate() || indexed_mip() || reuse_palette() || sweep() || mode==ReuseLanes || mode==ReuseInset || mode==ReuseOverlay || raw() || dual())); }
inline bool modulate(){ return mode==Modulate || mode==ModulateReuse || mode==TapsModulate || mode==TapsModulateReuse || reuse_trial(); }
inline bool base_shader(){ return mode==LevelZero || mode==TapsZero || modulate(); }
inline bool reuse(){ return stack() || mode==DirectReuse || mode==ModulateReuse || mode==TapsReuse || mode==TapsModulateReuse || reuse_trial(); }
// A direct-format decode only consults its source descriptor, TEXA and AEM.
// Retain the original CPSM/CSA comparisons too. Never share across batches.
inline bool same_direct(const u32* a,const u32* b){
    return a[14]<=1 && a[22]!=b[22] && !((a[0]^b[0])&32768u) && a[20]==b[20] &&
           std::memcmp(a+12,b+12,6*sizeof(u32))==0;
}
inline bool precise(){ return mode==Spans || mode==Both || mode==SmallTiles || mode>=Trusted; }
inline bool owns_color(){ return mode==PrivatePair || mode==LeanPair || mode>=Hits; }
inline bool lean(){ return mode==Lean || mode==LeanTrusted || mode==LeanPair || mode>=Hits; }
inline bool trusted(){ return mode==Trusted || mode==LeanTrusted || mode==LeanPair || mode>=Hits; }

// Inspect the whole batch. A nonzero TEX1 record can select different
// magnification/minification filters without ever reading another level.
inline bool accepts_level_zero(const u32* s,u32 mip,bool modulate,bool mixed=false){
    if((mip&14u) && ((mip>>5)&7u)>=2u) return false;
    if(!modulate) return true;
    // CT24/T8/T4, CLAMP on both axes, MODULATE with TCC, no frame mask,
    // GEQUAL Z24 writes. Alpha test (if enabled) is GREATER with FB_ONLY.
    // ALPHA 0x09 has no alpha test; 0x44 can use either setting.
    // The second family mixes KEEP with FB_ONLY and can disable blending.
    if(mixed && (s[0]==0x6b43u || s[0]==0x6b4bu) && s[7]==0x5044206u)
        return !s[4] && s[6]==0x31 && (s[14]==0x13 || s[14]==0x14) && !s[16] && !mip;
    return (s[0]==0x6b0bu || s[0]==0x6b4bu) && !s[4] && s[6]==0x31 &&
           (s[7]==0x5044216u || (s[7]==0x5009206u && s[0]==0x6b0bu)) &&
           (s[14]==1 || s[14]==0x13 || s[14]==0x14) && !s[16] &&
           (!mip || mip==0x80000010u);
}

// MOBILE32 and the full mip read-footprint checks have already passed.
// STQ, Z24 GEQUAL, T8/T4 with a CT32 palette. Allow all four wrap modes.
inline bool accepts_indexed(const u32* s,bool mixed=false){
    if(s[6]!=0x31 || (s[14]!=0x13 && s[14]!=0x14) || s[16] || (s[7]>>28)) return false;
    const u32 m=s[7]&0xffffffu;
    if(mixed && m==0x44206 && (!s[4] || s[4]==0xff000000u) &&
       (s[0]==0x6b03 || s[0]==0x6b43 || s[0]==0x4b0b || s[0]==0x6b0b)) return true;
    switch(s[0]){
        case 0x6b43: return m==0x44206 && s[4]==0xff000000u;
        case 0x6b6b: return (m==0x44206 || m==0x46206 || m==0x48206) && !(s[4]&0xffffffu);
        case 0x6b03: return m==0x344206 && !s[4];
        case 0x4b2b: return m==0x44206 && s[4]==0xff000000u;
        default: return false;
    }
}

// MOBILE32 has already checked texture disjointness at every LOD. Require
// both HIGHLIGHT2 and the Z-masked, vertex-alpha-only MODULATE equation.
// No correspondence between the triangles in the two passes is required.
inline bool dual_material(const u32* setups,u32 count){
    unsigned seen=0;
    for(u32 j=0;j<count;++j){
        const auto* s=setups+j*40;
        if(s[14]!=19 || !accepts_indexed(s)) return false;
        if(s[0]==0x6b03) seen|=1;
        else if(s[0]==0x4b2b) seen|=2;
        else return false;
    }
    return seen==3;
}

// Untextured CT32/Z24: texture state and IIP do not affect plot(). Keep
// vertex interpolation, both depth tests, FBMSK and ZMSK in issue order.
inline bool accepts_solid(const u32* s){
    const u32 f=s[0]&~0x6001u,m=s[7],z=(m>>8)&3u,eq=(m>>12)&255u;
    if(s[3]>1 || s[6]!=0x31 || (m>>28) || (z!=1 && z!=2)) return false;        // 1: a 24-bit frame, see frame24() in ordered_shader.py
    return f==0xa00 || f==0xa20 || (f==0xa28 && (eq==0x29 || eq==0xa1));
}

// A batch of plain 32-bit draws that no other shader took: all of it reads mipmaps, or all of it has no texture.
inline unsigned stack_kind(const u32* setups,u32 count){
    bool mips=part(Mips),plain=part(Plain);
    for(u32 j=0;j<count && (mips || plain);++j){
        mips=mips && accepts_indexed(setups+j*40,true);
        plain=plain && accepts_solid(setups+j*40);
    }
    return mips ? KindMips : plain ? KindPlain : NoKind;
}

// Two complete column sweeps, first Z only, then unconditional RGBA and Z.
// The original scissored 1x sprite boxes have no holes or fractional samples.
// One page belongs to one column, even though CT32 and Z24 permute its words
// differently. Require disjoint buffers and a whole number of 64x32 pages.
inline bool page_sweep(const u32* shapes,u32 n,const u32* setups,u32 count,u32 tiles){
    if(!count || !n || n>64 || n!=count) return false;
    const u32 pitch=setups[2],height=(shapes[3]>>16)+1;
    if(n!=pitch*2 || pitch>32 || height>2048 || height%32 || tiles!=pitch*height) return false;
    const u32 fb=setups[1],zb=setups[5];
    if(fb>=16384 || zb>=16384 || (fb|zb)%32 || tiles>16384-std::max(fb,zb) ||
       std::min(fb,zb)+tiles>std::max(fb,zb)) return false;
    for(u32 j=0;j<n;++j){
        const auto* p=shapes+j*28;
        const auto* s=setups+j*40;
        const u32 x=(j%pitch)*64;
        if(p[0]!=j || p[1]!=1 || p[2]!=x || p[3]!=((height-1)<<16 | (x+63)) ||
           s[0]!=0x6a00 || s[1]!=fb || s[2]!=pitch || s[3] || s[4]!=(j<pitch?~0u:0u) ||
           s[5]!=zb || s[6]!=0x31 || s[7]!=0x5044100 ||
           (s[10]&65535)>x || (s[10]>>16)<x+63 || (s[11]&65535) || (s[11]>>16)<height-1)
            return false;
    }
    return true;
}

// The nominal 512x512 allocation at block 12544 wraps VRAM. These exact
// half-scale FST columns only fetch [0,256] x [0,224], including the last
// bilinear neighbor. Even page 7*8+4 ends before block 14496. Color and
// read-only Z occupy [0,7168) and [7168,10752), respectively.
inline bool world_columns(const u32* shapes,u32 n,const u32* setups,u32 count,u32 tiles,u32 entries){
    if((n!=16 && n!=32) || count!=n/16 || tiles!=3584 || entries!=tiles*count) return false;
    const u32 fb=setups[1];
    if(fb && fb!=3584) return false;
    for(u32 j=0;j<count;++j){
        const auto* s=setups+j*40;
        if(s[0]!=(j?0x6a28u:0x6a3au) || s[1]!=fb || s[2]!=8 || s[3] || s[4] ||
           s[5]!=7168 || s[6]!=49 || s[7]!=(j?0x5029200u:0x5011200u) || s[9]>255 ||
           s[10]!=(511u<<16) || s[11]!=(447u<<16) || s[23]!=0xffffff || s[24]!=~0u ||
           (!j && (s[12]!=12544 || s[13]!=8 || s[14] || s[15]!=0x909))) return false;
    }
    const auto bits=[](u32 x){return std::bit_cast<u32>(float(x));};
    for(u32 j=0;j<n;++j){
        const auto* p=shapes+j*28;
        const u32 x=j%16*32;
        if(p[0]!=j/16 || p[1]!=1 || p[2]!=x || p[3]!=((447u<<16)|(x+31))) return false;
        if(j<16){
            if(p[4]!=bits(x) || p[5] || p[6]!=bits(32) || p[7]!=bits(448) || p[13]!=0x80808080 ||
               p[15]!=bits(8*x) || p[16] || p[18]!=bits(8*x+256) || p[19]!=bits(3584) ||
               p[24]!=0x7fff) return false;
        }else if(p[24]<0xffffff) return false;
    }
    return true;
}

// x and x-8 occupy the high and low halves of one CT16 word. These draws
// cover whole pages of high halves exactly once and only write bits 24..31.
// The Z16 texture permutes the same word by XOR 1536. DTM issues the upper
// 512 rows first with its texture base advanced by exactly 2048 blocks.
inline bool high_lanes(const u32* shapes,u32 n,const u32* setups,u32 count,u32 tiles,u32 entries){
    if(!count || (n!=20 && n!=24 && n!=28 && n!=32 && n!=64)) return false;
    const u32 zb=setups[5],fb=setups[1];
    const bool dt=zb==8192,depth=n>=32;
    if(!dt && zb!=7168) return false;
    const u32 x0=shapes[2]&65535,y0=depth?0:(dt?320:384);
    const u32 h=depth?(dt?512:896):(dt?640:448),base=depth?0:256;
    if(count!=(n==64?2u:1u) || tiles!=n*(h/8) || entries!=tiles ||
       (fb!=base && fb!=base+zb/2) || (x0&63)!=8 ||
       (depth?(x0!=8 || n!=(dt?64u:32u)):(x0-8+n*16>512))) return false;
    for(u32 j=0;j<count;++j){
        const auto* s=setups+j*40;
        if(s[1]!=fb || s[2]!=8 || s[3]!=2 || s[4]!=0x3fff || s[5]!=zb || s[6]!=49 ||
           s[10]!=(511u<<16) || s[11]!=((dt?1023u:895u)<<16) || s[13]!=8 || s[15]!=0xa09 ||
           s[23]!=0xffffff || s[24]!=~0u) return false;
        if(depth){
            if(s[0]!=0x2a32 || (s[7]!=0x144100 && s[7]!=0x148100) ||
               s[12]!=zb+(dt && !j?2048:0) || s[14]!=50 || s[20]!=0x8000) return false;
        }else if(s[0]!=0x2a3a || s[7]!=0x188200 || s[12]!=12544 || s[14]!=2 ||
                 s[20]!=(dt?0x802du:0x802eu)) return false;
    }
    const auto bits=[](u32 x){return std::bit_cast<u32>(float(x));};
    for(u32 j=0;j<n;++j){
        const auto* p=shapes+j*28;
        const u32 x=x0+(j%32)*16,y=n==64 && j<32?512:y0,u=(x-8)*16+8,v=y0*16+8;
        if(p[0]!=j/32 || p[1]!=1 || p[2]!=((y<<16)|x) || p[3]!=(((y+h-1)<<16)|(x+7)) ||
           p[4]!=bits(x) || p[5]!=bits(y) || p[6]!=bits(8) || p[7]!=bits(h) ||
           p[15]!=bits(u) || p[16]!=bits(v) || p[18]!=bits(u+128) || p[19]!=bits(v+h*16) ||
           p[24]!=(depth?0u:~0u)) return false;
    }
    return true;
}

// Raw nearest FST DECAL into CT16. Keep Z24 read-only, the ordinary
// snapshot, addressing and half-word atomic update, even on self-copies.
inline bool accepts_sprite16(const u32* s){
    if(s[3]!=2 || s[4]!=0x3fff || s[6]!=0x31 || s[24]!=~0u ||
       (s[14]!=2 && s[14]!=0x32) || (s[15]&255)>10 || (s[15]>>8)>10) return false;
    return (s[0]==0x2a32 && (s[7]==0x144100 || s[7]==0x148100)) ||
           (s[0]==0x2a3a && s[7]==0x188200);
}

// Level zero only: level_setup discards the decoded address at higher LODs.
// The compact shader has no raw T8H sampler. Require a native decoded image
// covering the complete region, including its last texel.
inline bool feedback_source(const u32* s,u32 mip,u32 limit){
    const u32 tw=s[15]&255,th=s[15]>>8;
    if(mip || s[3] || s[6]!=0x31 || tw>10 || th>10 || s[24]>=limit ||
       (1u<<(tw+th))>limit-s[24]) return false;
    if(s[14]==0x1b)
        return s[0]==0x2a3a && s[7]==0x101300 && !s[16] && (!s[4] || s[4]==0xff000000u);
    return !s[14] && s[0]==0x3a3a && s[7]==0x89200 && !s[4];
}

// Invoke after the ordinary Feedback alias, mip and material checks. At 1x
// the sixteen disjoint boxes cover the whole target in tile-aligned columns.
// One sprite is first in each tile. The suffix keeps its original list order.
inline bool overlay_prefix(const u32* shapes,u32 n,const u32* s,u32 count,const u32* mips,u32 limit){
    if(n<=64 || count<2 || count>n || !mips || s[14]!=27 ||
       !feedback_source(s,mips[0],limit)) return false;
    const u32 zb=s[5],h=zb/16,fb=s[1];
    if((zb!=8192 && zb!=7168) || (fb && fb!=zb/2) || s[2]!=8 ||
       s[4]!=(h==512?0u:0xff000000u) || s[10]!=(511u<<16) || s[11]!=((h-1)<<16) ||
       s[12]!=fb || s[13]!=8 || s[15]!=0x909 || s[23]!=0xffffff) return false;
    for(u32 j=1;j<count;++j){
        const auto* t=s+j*40;
        if(t[1]!=fb || t[2]!=8 || t[3] || t[5]!=zb || t[6]!=49 ||
           (t[14]!=19 && t[14]!=20) || t[16]) return false;
    }
    const auto bits=[](u32 x){return std::bit_cast<u32>(float(x));};
    for(u32 j=0;j<n;++j){
        const auto* p=shapes+j*28;
        if(j>=16){
            if(!p[0] || p[0]>=count || p[1]>1 || (p[3]&65535)>=512 || (p[3]>>16)>=h) return false;
            continue;
        }
        const u32 x=j*32;
        if(p[0] || p[1]!=1 || p[2]!=x || p[3]!=(((h-1)<<16)|(x+31)) ||
           p[4]!=bits(x) || p[5] || p[6]!=bits(32) || p[7]!=bits(h) ||
           p[15]!=bits(x*16+8) || p[16]!=bits(8) || p[18]!=bits(x*16+520) ||
           p[19]!=bits(h*16+8) || p[24]!=65535) return false;
    }
    return true;
}

// Small DTM batches: the first texture is the unmodified destination.
// Check the entire read set before the tile helper can outlive this batch.
// Only the ordered 32-pixel columns are allowed to read any target word.
template<class Ranges>
inline bool raw_prefix(const u32* shapes,u32 n,const u32* s,u32 count,const u32* mips,const Ranges& reads){
    if(n<12 || n>64 || count<2 || count>n || s[0]!=0x3a3a || reads.empty()) return false;
    const u32 fb=s[1];
    if((fb && fb!=4096) || s[7]!=0x89200 || s[12]!=fb || s[13]!=8 || s[14] || s[15]!=0x909 ||
       (mips && mips[0]) || reads[0].lo!=fb*256 || reads[0].hi!=fb*256+(1u<<20)) return false;
    for(size_t i=1;i<reads.size();++i)
        if(reads[i].lo<(3u<<20) || reads[i].lo>=reads[i].hi || reads[i].hi>(4u<<20)) return false;
    const u32 planes[]={fb*256,8,0,86,~0u,2097152,8,2048,86,0xffffff};
    for(u32 j=0;j<count;++j){
        const auto* t=s+j*40;
        if(t[1]!=fb || t[2]!=8 || t[3] || t[4] || t[5]!=8192 || t[6]!=49 ||
           t[10]!=(511u<<16) || t[11]!=(511u<<16) || t[16] || t[17] || t[18] || t[19] ||
           t[22]>=2048 || t[23]!=0xffffff || t[24]!=~0u || std::memcmp(t+30,planes,sizeof planes)) return false;
        if(!j){
            if(std::memcmp(t+25,planes,5*sizeof(u32))) return false;
            continue;
        }
        // Strictly level zero, including the min/mag-only T8 table.
        const bool four=t[14]==20;
        const u32 mip=mips ? mips[j*8] : 0;
        const bool filtered=t[0]==0x6b6b && t[7]==0x5044206 && mip==0x80000010 && t[14]==19;
        if(!filtered && (t[0]!=0x6b4b || t[7]!=0x5044306 || mip || (!four && t[14]!=19))) return false;
        if(t[13]!=(four?4u:2u) || t[15]!=(four?0x708u:filtered?0x306u:0x607u) ||
           t[12]<12288 || t[12]>16384-(four?64u:32u)) return false;
        const u32 fmt[]={t[12]*256,t[13]/2,four?28672u:20480u,four?1911u:871u,four?15u:255u};
        if(std::memcmp(t+25,fmt,sizeof fmt)) return false;
        bool covered=false;
        for(const auto& r:reads)
            covered|=r.lo<=fmt[0] && r.hi>=fmt[0]+(four?16384u:8192u);
        if(!covered) return false;
    }
    const auto bits=[](u32 x){return std::bit_cast<u32>(float(x));};
    const u32 left=shapes[2]&65535,top=shapes[2]>>16;
    if(left%32 || top<203 || top>208) return false;
    u32 sprites=0;
    for(u32 j=0;j<n;++j){
        const auto* p=shapes+j*28;
        if(p[0]>=count || ((p[2]|p[3])&0xfe00fe00u) ||
           (p[2]&65535)>(p[3]&65535) || (p[2]>>16)>(p[3]>>16)) return false;
        if(p[0]){
            if(p[1]) return false;
            continue;
        }
        const u32 x=left+j*32;
        if(j!=sprites || p[1]!=1 || p[2]!=((top<<16)|x) || p[3]!=((511u<<16)|(x+31)) ||
           p[4]!=bits(x) || p[5]!=bits(top) || p[6]!=bits(32) || p[7]!=bits(512-top) ||
           p[13]!=0x80302010 || p[15]!=bits(16*x+8) || p[16]!=bits(16*top+8) ||
           p[18]!=bits(16*x+520) || p[19]!=bits(8200) || p[24]!=~0u) return false;
        ++sprites;
    }
    return sprites>=11 && sprites<=13 && sprites<n;
}

// Invoke only after checking every read against both output ranges. A
// decoded Z-masked sprite prefix must be followed by native MODULATE
// triangles. Keep one dispatch, one ordered tile list and the original Z.
inline u32 modulate_prefix(const u32* shapes,u32 n,const u32* setups,u32 count,const u32* mips,u32 limit,
                           bool mixed=false){
    if(n<2 || shapes[1]!=1) return 0;
    for(u32 i=0;i<count;++i){
        const auto* s=setups+i*40;
        const u32 mip=mips ? mips[i*8] : 0;
        if(s[14] ? !accepts_level_zero(s,mip,true,mixed) : !feedback_source(s,mip,limit)) return 0;
    }
    u32 sprites=0;
    for(u32 j=0;j<n;++j){
        const auto* p=shapes+j*28;
        if(p[0]>=count) return 0;
        if(!setups[p[0]*40+14]){
            if(p[1]!=1 || sprites!=j) return 0;
            ++sprites;
        }else if(p[1]) return 0;
    }
    return sprites<n ? sprites : 0;
}

// Ordinary World Tour draws must already be eligible for MOBILE32.
// The sprite branch assumes a decoded CT32 source; never enter it here.
inline bool tour_triangles(const u32* shapes,u32 n,const u32* setups,u32 count,const u32* mips){
    for(u32 i=0;i<count;++i)
        if(!accepts_level_zero(setups+i*40,mips ? mips[i*8] : 0,true,true)) return false;
    for(u32 i=0;i<n;++i)
        if(shapes[i*28]>=count || shapes[i*28+1]) return false;
    return n && count;
}

// The runtime records the union of the nominal size and the MAX register
// at each mip. Region repeat can address (MIN | MAX), beyond both. Shifting
// down both operands commutes with OR and preserves the bound at every LOD.
inline bool bounded_axis(u32 mode,u32 shift,u32 region){
    const u32 lo=region&1023u, hi=region>>16;
    if(mode==2) return lo<=hi;
    return mode!=3 || (lo|hi)<=std::max((1u<<shift)-1u,hi);
}

// CT32 [12288,12544) and Z16S [12544,12672), in 256-byte blocks.
// Check the conservative read union (including all reachable mip levels)
// and the wrap bounds before keeping even a single pixel in registers.
template<class Ranges>
inline bool inset_triangles(const u32* shapes,u32 n,const u32* setups,u32 count,const Ranges& reads){
    if(!n || !count || count>n || reads.empty()) return false;
    for(const auto& r:reads)
        if(r.lo>=r.hi || r.hi>4194304 || (r.lo<12672*256 && r.hi>12288*256)) return false;
    constexpr u32 formats[]={3145728,2,0,86,~0u,3211264,2,16384,614,65535};
    for(u32 j=0;j<count;++j){
        const auto* s=setups+j*40;
        const u32 f=s[0],m=s[7]&0xffffff,tw=s[15]&255,th=s[15]>>8;
        if(s[1]!=12288 || s[2]!=2 || s[3] || s[5]!=12544 || s[6]!=58 || s[23]!=65535 ||
           std::memcmp(s+30,formats,sizeof(formats)) || (s[7]>>28) ||
           (s[14]!=19 && s[14]!=20) || s[16] || tw>10 || th>10 ||
           !bounded_axis((s[7]>>24)&3,tw,s[18]) || !bounded_axis((s[7]>>26)&3,th,s[19]))
            return false;
        // All five materials write GEQUAL Z. Only the TCC-off blend masks alpha.
        if(m==0x344206 && f==0x6b03 && !s[4]) continue;
        if(m!=0x44206 || s[4]!=(f==0x4b0b?0xff000000u:0u) ||
           (f!=0x6b03 && f!=0x6b43 && f!=0x6b0b && f!=0x4b0b)) return false;
    }
    for(u32 j=0;j<n;++j){
        const auto* p=shapes+j*28;
        if(p[0]>=count || p[1] || ((p[2]|p[3])&0xff80ff80u)) return false;
    }
    return true;
}

inline void report(){
    if(dual())
        std::fprintf(stderr,"[ordered-dual] batches=%llu prims=%llu setups=%llu\n",
                     (unsigned long long)dual_batches,(unsigned long long)dual_prims,(unsigned long long)dual_setups);
    if(raw())
        std::fprintf(stderr,"[ordered-raw] batches=%llu prims=%llu sprites=%llu setups=%llu tiles=%llu entries=%llu\n",
                     (unsigned long long)raw_batches,(unsigned long long)raw_prims,(unsigned long long)raw_sprites,
                     (unsigned long long)raw_setups,(unsigned long long)raw_tiles,(unsigned long long)raw_entries);
    if(overlay())
        std::fprintf(stderr,"[ordered-overlay] batches=%llu prims=%llu setups=%llu tiles=%llu entries=%llu\n",
                     (unsigned long long)overlay_batches,(unsigned long long)overlay_prims,(unsigned long long)overlay_setups,
                     (unsigned long long)overlay_tiles,(unsigned long long)overlay_entries);
    if(inset())
        std::fprintf(stderr,"[ordered-inset] batches=%llu prims=%llu setups=%llu tiles=%llu entries=%llu\n",
                     (unsigned long long)inset_batches,(unsigned long long)inset_prims,(unsigned long long)inset_setups,
                     (unsigned long long)inset_tiles,(unsigned long long)inset_entries);
    if(lanes())
        std::fprintf(stderr,"[ordered-lanes] batches=%llu prims=%llu depth=%llu blend=%llu blocks=%llu\n",
                     (unsigned long long)lane_batches,(unsigned long long)(lane_depth+lane_blend),
                     (unsigned long long)lane_depth,(unsigned long long)lane_blend,(unsigned long long)lane_blocks);
    if(columns())
        std::fprintf(stderr,"[ordered-columns] batches=%llu prims=%llu double=%llu\n",
                     (unsigned long long)column_batches,(unsigned long long)((column_batches+column_double)*16),
                     (unsigned long long)column_double);
    if(sweep())
        std::fprintf(stderr,"[ordered-sweep] batches=%llu prims=%llu pages=%llu\n",
                     (unsigned long long)sweep_batches,(unsigned long long)sweep_prims,
                     (unsigned long long)sweep_pages);
    if(tour())
        std::fprintf(stderr,"[ordered-tour] batches=%llu prims=%llu promoted=%llu mixed_prims=%llu sprites=%llu\n",
                     (unsigned long long)tour_batches,(unsigned long long)tour_prims,
                     (unsigned long long)promoted.batches,(unsigned long long)promoted.prims,
                     (unsigned long long)prefix_sprites);
    if(prefix_modulate())
        std::fprintf(stderr,"[ordered-prefix] batches=%llu prims=%llu sprites=%llu\n",
                     (unsigned long long)prefix_batches,(unsigned long long)prefix_prims,
                     (unsigned long long)prefix_sprites);
    if(feedback())
        std::fprintf(stderr,"[ordered-feedback] batches=%llu prims=%llu t8h=%llu ct32=%llu\n",
                     (unsigned long long)promoted.batches,(unsigned long long)promoted.prims,
                     (unsigned long long)promoted.t8h,(unsigned long long)promoted.ct32);
    if(upload_trial())
        std::fprintf(stderr,"[ordered-upload] commands=%llu records=%llu pixels=%llu squares=%llu linear=%llu joined=%llu wraps=%llu\n",
                     (unsigned long long)uploads.commands,(unsigned long long)uploads.records,
                     (unsigned long long)uploads.pixels,(unsigned long long)uploads.squares,
                     (unsigned long long)uploads.linear,(unsigned long long)uploads.joined,(unsigned long long)uploads.wraps);
    if(sprite16())
        std::fprintf(stderr,"[ordered-sprite16] batches=%llu prims=%llu depth=%llu blend=%llu snapshot=%llu\n",
                     (unsigned long long)sprite_batches,(unsigned long long)sprite_prims,
                     (unsigned long long)sprite_depth,(unsigned long long)sprite_blend,
                     (unsigned long long)sprite_snapshot);
    if(ring_trial() && ring.loads){
        // Emit outside the measured interval, after the last worker drain.
        for(u32 i=0;i<Ring::count;++i){
            const auto& f=ring.fields[i];
            if(f.commands || f.batches)
                std::fprintf(stderr,"[ring-field] %u %u %u %u %u %u %u %u %u %u\n",Ring::first+i,
                    f.loads,f.commands,f.cuts,f.deferred,f.submits,f.batches,f.prims,f.jobs,f.words);
        }
        std::fprintf(stderr,"[ordered-ring] loads=%u commands=%u cuts=%u deferred=%u",
                     ring.loads,ring.commands,ring.cuts,ring.deferred);
        if(Ring::first==5400)
            for(u32 i=0;i<10;++i) std::fprintf(stderr," f%u=%u",Ring::first+100*i,ring.blocks[i]);
        std::fputc('\n',stderr);
    }
    if(solid())
        std::fprintf(stderr,"[ordered-solid] batches=%llu prims=%llu\n",
                     (unsigned long long)solid_batches,(unsigned long long)solid_prims);
    if(indexed_mip())
        std::fprintf(stderr,"[ordered-indexed] batches=%llu prims=%llu\n",
                     (unsigned long long)indexed_batches,(unsigned long long)indexed_prims);
    if(palette_width())
        std::fprintf(stderr,"[ordered-clut] width=%u loads=%llu groups=%llu fallback=%llu\n",
                     palette_width(),(unsigned long long)prefix_loads,(unsigned long long)prefix_groups,
                     (unsigned long long)prefix_fallback);
    if(reuse())
        std::fprintf(stderr,"[ordered-decode] cross_slot=%llu jobs=%llu words=%llu\n",
                     (unsigned long long)direct_reuses,(unsigned long long)decode_jobs,
                     (unsigned long long)decode_words);
    if(base_shader())
        std::fprintf(stderr,"[ordered-base] batches=%llu prims=%llu\n",
                     (unsigned long long)specialized,(unsigned long long)specialized_prims);
    const auto& b=batches;
    if(pre_ops) std::fprintf(stderr,"[ordered-gather] uploads+palettes=%llu commands=%llu left out=%llu kept open=%llu; clamp=%llu picture=%llu new=%llu target=%llu mips=%llu\n",(unsigned long long)pre_ops,(unsigned long long)pre_commands,(unsigned long long)pre_dead,(unsigned long long)pre_settled,(unsigned long long)pre_why[0],(unsigned long long)pre_why[1],(unsigned long long)pre_why[2],(unsigned long long)pre_why[3],(unsigned long long)pre_why[4]);
    if(wide_batches) std::fprintf(stderr,"[ordered-wide] batches=%llu prims=%llu\n",(unsigned long long)wide_batches,(unsigned long long)wide_prims);
    std::fprintf(stderr,"[ordered-gpu] batches=%llu eligible=%llu prims=%llu selected=%llu bounds=%llu alias=%llu texture=%llu kind=%llu state=%llu\n",
        (unsigned long long)b.batches,(unsigned long long)b.eligible,(unsigned long long)b.prims,
        (unsigned long long)b.selected,(unsigned long long)b.bounds,(unsigned long long)b.alias,(unsigned long long)b.texture,
        (unsigned long long)b.kind,(unsigned long long)b.state);
    const auto& t=totals;
    std::fprintf(stderr,"[ordered] mode=%d calls=%llu accepted=%llu format=%llu partial=%llu unsupported=%llu forced=%llu"
                        " vertices=%llu adc=%llu kicks=%llu culled=%llu sent=%llu\n",int(mode),
                 (unsigned long long)t.calls,(unsigned long long)t.accepted,(unsigned long long)t.format,
                 (unsigned long long)t.partial,(unsigned long long)t.unsupported,(unsigned long long)t.forced,
                 (unsigned long long)t.vertices,(unsigned long long)t.adc,(unsigned long long)t.kicks,
                 (unsigned long long)t.culled,(unsigned long long)t.sent);
}

template<class V,class S,class Submit>
inline void issue(S& s,const std::uint8_t* src,u32 n,Submit submit){
    // Eligibility limits n before writing any register or buffer.
    V mesh[256];
    std::uint8_t indices[254];
    const Clip box(s);
    const u32 u=s.uv&16383, v=(s.uv>>16)&16383;
    const auto fog=std::uint8_t(s.fog>>56);
    Word st{},rgba{};
    u32 count=0,adc=0,kicks=0;
    for(u32 j=0;j<n;++j,src+=48){
        Word xyz;
        std::memcpy(&st,src,16);
        std::memcpy(&rgba,src+16,16);
        std::memcpy(&xyz,src+32,16);
        V& p=mesh[j];
        p.x=xyz.v[0]&65535; p.y=xyz.v[1]&65535; p.z=xyz.v[2];
        p.r=std::uint8_t(rgba.v[0]); p.g=std::uint8_t(rgba.v[1]);
        p.b=std::uint8_t(rgba.v[2]); p.a=std::uint8_t(rgba.v[3]);
        p.u=u; p.v=v; p.f=fog;
        std::memcpy(&p.q,&st.v[2],4);
        std::memcpy(&p.s,&st.v[0],4);
        std::memcpy(&p.t,&st.v[1],4);
        if(xyz.v[3]&0x8000){ ++adc; continue; }
        if(j<2) continue;
        ++kicks;
        // The first draw must still flush pending transfers. Never cull
        // uncertain edges or infer occlusion from other triangles.
        if(count && (box.misses(&p-2) || box.no_samples(&p-2))) continue;
        indices[count++]=std::uint8_t(j-2);
    }
    if(count) submit(mesh,indices,count);
    s.queue[0]=mesh[n-2];
    s.queue[1]=s.queue[2]=mesh[n-1];
    s.count=2;
    std::memcpy(&s.q,&st.v[2],4);
    std::memcpy(&s.st,st.v,8);
    s.rgbaq=mobile_strip::color(rgba)|(u64(st.v[2])<<32);
    ++totals.accepted;
    totals.vertices+=n;
    totals.adc+=adc;
    totals.kicks+=kicks;
    totals.culled+=kicks-count;
    totals.sent+=count;
}
}
