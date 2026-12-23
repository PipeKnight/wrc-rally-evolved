// Appended to the pinned routines by check_sega_fifo.py. Independent Z24
// layout: interleave coordinate bits, then invert the two Z block bits.
static unsigned word(unsigned bp,unsigned x,unsigned y){
    x&=2047; y&=2047;
    unsigned page=bp*64+2048*(x/64+8*(y/32));
    unsigned offset=(x&1)|((y&1)<<1)|((x&6)<<1)|((y&6)<<3)|((x&8)<<3)|
                    ((y&8)<<4)|((x&16)<<4)|((y&16)<<5)|((x&32)<<5);
    return (page+(offset^1536))&1048575;
}
static void start(unsigned bp,unsigned x,unsigned y){
    queue::drain();
    note_transfer(0x50,g_state.bitbltbuf=0x31080000|bp);
    note_transfer(0x51,g_state.trxpos=x|(y<<16));
    note_transfer(0x52,g_state.trxreg=0x400000004ull);
    note_transfer(0x53,1);
    trxdir(1);
    assert(download_left()==3 && !g_carried && !g_tail.size);
}
int main(int argc,char** argv){
    assert(argc==2);
    setenv("PS2_ANDROID_FIFO",argv[1],1);
    const bool enabled=atoi(argv[1]);
    build_tables();
    unsigned trials=0,resets=0,partial=0,steps=0;
    for(unsigned bp:{0x1800,0x3fe0,0x3fff})
    for(unsigned x:{0,1,7,31,60,61,62,63,64,2046})
    for(unsigned y:{0,2,7,28,29,30,31,32,2047})
    for(unsigned delay:{0,1})
    for(unsigned epoch=0;epoch<8;++epoch)
    for(unsigned split:{111,12,21,3}){
        queue::delay=delay;
        uint8_t expected[48]{};
        for(unsigned i=0;i<16;++i){
            // Same address, changing depths and a moving occluder. Vary the
            // unused high byte independently of the 24-bit transfer.
            unsigned value=(epoch*0x354119u+i*0x1234u+split)&0xffffff;
            if((i+epoch)%7==0) value=0xffffff;
            value|=((i*43+epoch+split)&255)<<24;
            memcpy(g_memory+4*word(bp,x+i%4,y+i/4),&value,4);
            memcpy(expected+3*i,&value,3);
        }
        start(bp,x,y);
        uint8_t data[64]{};
        if(epoch&1){
            host_read(data,1);
            assert(g_carried==2 && (g_tail.size==48)==enabled);
            if(epoch&2){
                reset_host();
                assert(!g_tail.size && download_left()==-1);
                ++resets;
            }
            // Interrupt after a partial pixel, replace the same source
            // rectangle, and require a new blocking read.
            g_memory[4*word(bp,x+2,y+2)]^=0x55;
            expected[30]^=0x55;
            start(bp,x,y);
            ++partial;
        }
        unsigned begin=g_downloads,prior=queue::discards,done=0,parts=0;
        for(unsigned s=split;s;s/=10){
            unsigned q=s%10;
            host_read(data+done,q);
            done+=q*16;
            ++parts;
            ++steps;
            assert(!memcmp(expected,data,done));
            assert(g_shadow.offset==done && download_left()==int(3-done/16));
            if(!delay || !enabled || parts==1){
                unsigned pixel=(done+2)/3;
                assert(g_transfer.x==pixel%4 && g_transfer.y==pixel/4);
                assert(g_carried==pixel*3-done && g_transfer.active==(pixel!=16));
                assert(!memcmp(g_carry,expected+3*pixel-3,3));
            }
        }
        assert(done==48 && g_downloads-begin==(enabled?1:parts));
        assert(queue::discards-prior==(enabled?parts-1:0));
        // A blocking fourth read must drain any queued cursor advances.
        memset(data+48,0xa5,16);
        host_read(data+48,1);
        assert(queue::backlog.empty() && !g_transfer.active && !g_transfer.x && g_transfer.y==4);
        assert(!g_carried && !download_left() && g_shadow.offset==64);
        for(unsigned i=48;i<64;++i) assert(!data[i]);
        ++trials;
    }
    printf("coalesce=%u patterns=4 transfers=%u bytes=%u parts=%u replacements=%u resets=%u discards=%u invalid=0\n",
           unsigned(enabled),trials,trials*48,steps,partial,resets,queue::discards);
}
