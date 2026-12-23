"""Reconcile adjacent command headers with the independent VIF1 and UNPACK counts."""
from collections import Counter
import re

from pilot_manifest import file_hash
from profile_frontend import once
from toca_role import ENGINE


def instrument(work):
    from toca_frontend import host,instrument as census
    if file_hash(host.BASE/"vif.cpp")!=ENGINE["vif.cpp"]: raise ValueError("unmatched VIF decoder")
    paths=census(work)
    vif=paths[0]
    head='#include "toca_patterns.hpp"\n'
    a="        execute(unit, cmd, words + start, c);"
    code=once(vif.read_text(),a,"""        if(unit==1){
            if(c.vu_thread || c.dry) std::abort();
            toca_patterns::observe(cmd,need,u,false);
        }
"""+a)
    a="            decode(unit, cmd);"
    code=once(code,a,"            if(unit==1) ++toca_patterns::partial;\n"+a)
    a="    return pos;\n}\n\nvoid process(int unit)"
    code=once(code,a,"    if(unit==1){ ++toca_patterns::calls; toca_patterns::flush(); }\n"+a)
    a="    execute(unit, cmd, u.pending.data() + 1, c, &tail);"
    code=once(code,a,"    if(unit==1) toca_patterns::observe(cmd,data_words(cmd,u),u,true);\n"+a)
    vif.write_text(head+code)
    vu=paths[1]
    a="        toca_frontend::dispatch(g_entries[(pc&16383u)>>3].key,"
    vu.write_text(head+once(vu.read_text(),a,"        ++toca_patterns::visits[g_entries[(pc&16383u)>>3].key];\n"+a))
    main=work/"main.cpp"
    a="        toca_frontend::boundary(f);"
    code=once(main.read_text(),a,a+"\n        toca_patterns::boundary(f);")
    a="    toca_frontend::output.close();"
    main.write_text(head+once(code,a,a+"\n    toca_patterns::output.close();"))
    return paths


def lengths(seq):
    if not 1<=len(seq)<=12: raise ValueError("wrong run length")
    for word in seq:
        op=word>>24
        n=(word>>16)&255 or 256
        if word==0: yield 0,0
        elif op==0x6c and n==1: yield op,4
        elif op in (0x68,0x6e,0x74): yield op,n*{0x68:3,0x6e:1,0x74:2}[op]
        else: raise ValueError("unexpected command in VIF group")


NAMES=("commands","payload","unpacks","eligible","paired","paired_v4")


def field(line,f):
    tag,i,*data=line.split()
    values=list(map(int,data[:6]))
    commands,words,unpacks,eligible,paired,v4=values
    visits={}
    for row in data[6:]:
        if not re.fullmatch("[0-9A-F]{16}:[1-9][0-9]*",row): raise ValueError("invalid dispatch")
        key,n=row.split(":")
        if key in visits: raise ValueError("duplicate dispatch")
        visits[key]=int(n)
    if (tag!="F" or int(i)!=f+1 or not visits or not 0<=v4<=paired<=eligible<=commands or
            not v4<=unpacks<=commands or words<4*v4):
        raise ValueError("invalid field measurement")
    return dict(zip(NAMES,values)),visits


def coverage(log,blocks,text):
    raw,=re.findall(r"^\[vif1\] ((?:[0-9A-F]{2}:\d+ ?)+)$",log,re.M)
    stock={int(k,16):int(n) for k,n in (s.split(":") for s in raw.split())}
    lines=iter(text.splitlines())
    line=next(lines,"")
    total=Counter()
    all_runs=Counter()
    report=[]
    for b in blocks:
        measured,dispatches=Counter(),Counter()
        for i in range(b["first"],b["first"]+100):
            record,visits=field(line,i)
            measured.update(record)
            dispatches.update(visits)
            line=next(lines,"")
        expected=Counter()
        for k,(n,_,_) in b["programs"].items(): expected[k.split("/")[0]]+=n
        if expected!=dispatches: raise ValueError("different program visits")
        tag,*values=line.split()
        f,calls,partial,irqs=map(int,values)
        if tag!="B" or f!=b["first"]+100 or not 0<=partial<=calls or irqs<0:
            raise ValueError("invalid VIF block")
        line=next(lines,"")
        skipped,ops,words,runs=Counter(),Counter(),Counter(),Counter()
        while line.startswith("O "):
            _,op,n,q=line.split()
            i=int(op,16)
            if i not in stock or i in skipped or int(n)<=0 or int(q)<0: raise ValueError("bad command count")
            skipped[i]=int(n)
            words[i]=int(q)
            line=next(lines,"")
        paired=Counter()
        while line.startswith("R "):
            _,count,*seq=line.split()
            n=int(count)
            row=" ".join(seq)
            if row in runs or n<=0 or any(not re.fullmatch("[0-9A-F]{8}",s) for s in seq):
                raise ValueError("duplicate or malformed VIF sequence")
            runs[row]=n
            for i,q in lengths([int(s,16) for s in seq]):
                ops[i]+=n
                words[i]+=n*q
                if len(seq)>1: paired[i]+=n
            line=next(lines,"")
        counts=ops+skipped
        unpack=Counter()
        size=Counter()
        for k,(n,q,_) in b["unpack"].items():
            op=int(k[:2],16)
            unpack[op]+=n
            size[op]+=q
        if (not runs or {i:n for i,n in counts.items() if i>=96}!=unpack or
                any(words[i]!=v for i,v in size.items()) or irqs>skipped.total() or
                sum(counts[i] for i in (0x14,0x15,0x17))!=sum(
                    v[0] for k,v in b["programs"].items() if k.split("/")[2]=="0")):
            raise ValueError("changed UNPACK words or launches")
        if tuple(measured[k] for k in NAMES)!=(counts.total(),words.total(),unpack.total(),
                                               ops.total(),paired.total(),paired[0x6c]):
            raise ValueError("unmatched field counters")
        total.update(counts)
        all_runs.update(runs)
        report.append(dict(first=b["first"],calls=calls,partial=partial,irqs=irqs,**measured,
                           groups=runs.total(),distinct=len(runs),top=runs.most_common(12)))
    if line or next(lines,None) is not None or total!=stock: raise ValueError("unaccounted VIF commands")
    return dict(diagnostic=True,commands=total.total(),eligible=sum(b["eligible"] for b in report),
                groups=all_runs.total(),distinct=len(all_runs),top=all_runs.most_common(40),blocks=report)
