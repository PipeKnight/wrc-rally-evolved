"""Read the section, symbol and PLT layouts of the pinned little-endian AArch64 probes."""
from collections import namedtuple
import struct


Section=namedtuple("Section","name kind flags addr offset size link info align stride")
Symbol=namedtuple("Symbol","name info other section addr size")


def string(table,i):
    if not 0<=i<len(table): raise ValueError("invalid string table offset")
    return table[i:table.index(b"\0",i)].decode()


def signed(n,width):
    return n-(1<<width) if n&(1<<(width-1)) else n


class Elf:
    def __init__(self,data):
        if (len(data)<64 or data[:7]!=b"\x7fELF\x02\x01\x01" or struct.unpack_from("<H",data,18)[0]!=183):
            raise ValueError("not a little-endian ARM64 ELF")
        self.data=data
        start,=struct.unpack_from("<Q",data,40)
        stride,n,names=struct.unpack_from("<HHH",data,58)
        if stride!=64 or not 0<names<n or start+stride*n>len(data): raise ValueError("invalid section table")
        self.sections=[Section._make(struct.unpack_from("<2I4Q2I2Q",data,start+i*stride)) for i in range(n)]
        table=self.bytes(self.sections[names])
        self.sections=[s._replace(name=string(table,s.name)) for s in self.sections]

    def section(self,name):
        match,=[s for s in self.sections if s.name==name]
        return match

    def bytes(self,s):
        if s.kind==8 or s.offset+s.size>len(self.data): raise ValueError("missing section contents")
        return self.data[s.offset:s.offset+s.size]

    def symbols(self,s):
        if s.kind not in (2,11) or s.stride!=24 or s.link>=len(self.sections):
            raise ValueError("wrong symbol table")
        strings=self.bytes(self.sections[s.link])
        return [Symbol(string(strings,off),*row) for off,*row in struct.iter_unpack("<IBBHQQ",self.bytes(s))]

    def relocations(self,s,target):
        if (s.kind!=4 or s.stride!=24 or s.link>=len(self.sections) or s.info>=len(self.sections) or
                self.sections[s.info]!=target):
            raise ValueError("wrong relocation table")
        symbols=self.symbols(self.sections[s.link])
        for offset,info,addend in struct.iter_unpack("<QQq",self.bytes(s)):
            if info>>32>=len(symbols): raise ValueError("invalid relocation symbol")
            yield offset,info&0xffffffff,symbols[info>>32],addend

    def plt(self):
        """Check each LLD stub against its own GOT slot, not just its ordinal."""
        plt=self.section(".plt")
        got=self.section(".got.plt")
        code=self.bytes(plt)
        rel=list(self.relocations(self.section(".rela.plt"),got))
        if not plt.flags&4 or len(code)!=32+16*len(rel) or got.size!=8*(len(rel)+3):
            raise ValueError("unrecognized PLT layout")
        entries={}
        for i,(slot,kind,symbol,addend) in enumerate(rel):
            off=32+16*i
            pc=plt.addr+off
            page,load,add,branch=struct.unpack_from("<4I",code,off)
            delta=signed(((page>>5&0x7ffff)<<2)|(page>>29&3),21)
            base=(pc&~4095)+4096*delta
            if (kind!=1026 or addend or not symbol.name or slot!=got.addr+8*(3+i) or
                    page&0x9f00001f!=0x90000010 or load&0xffc003ff!=0xf9400211 or
                    add&0xffc003ff!=0x91000210 or branch!=0xd61f0220 or
                    base+8*(load>>10&4095)!=slot or base+(add>>10&4095)!=slot):
                raise ValueError("different PLT target or addressing mode")
            entries[pc]=symbol
        return entries
