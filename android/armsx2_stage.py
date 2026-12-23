"""Install the private PGS1 reader in an isolated, pinned Android gsrunner checkout."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys

from profile_frontend import once


REVISION="e101b7feae6c0b0b55b8ef7121986691591e66af"
HERE=Path(__file__).parent
CLUT=r"""
    extern thread_local const u8* pilot_palette;
    if (pilot_palette) {
        std::memcpy(m_CBP, pilot_palette+4, 8);
        std::memcpy(m_clut, pilot_palette+16, 1024);
    }
"""
DEFROST=r"""
    const bool pilot = std::getenv("PILOT_GS") != nullptr;
    if (pilot) {
        if (version!=9 || fd->size-(data-fd->data)!=1136 || std::memcmp(data,"PGX1",4) ||
            m_mem_target!=this || data[12]>2 || data[13] || data[14] || data[15])
            return -1;
        pilot_palette=data;
        pilot_read_cursor=&m_tr.end;
        m_mem.m_clut.Reset();
        pilot_palette=nullptr;
        // Feed only the retained vertices, as ADC kicks, then restore the
        // attribute latch. These are not new GIF packets or draw calls.
        static_assert(sizeof(GSVertex)==32);
        const auto saved=m_v;
        for (u32 n=0;n<data[12];++n) {
            std::memcpy(&m_v,data+1040+n*32,32);
            GIFReg xyz{};
            xyz.XYZ=m_v.XYZ;
            (this->*m_fpGIFRegHandlers[GIF_A_D_REG_XYZ3])(&xyz);
        }
        m_v=saved;
        if (m_index->tail || m_vertex->tail-m_vertex->head!=data[12]) return -1;
        std::fprintf(stderr,"[pgs-restore] version=%u vertices=%u palette=1024\n",version,data[12]);
    } else
"""
EXECUTE=r"""
    if (std::getenv("PILOT_GS")) {
        if (!s_needs_state_loaded || !s_dump_file || s_dump_file->GetPackets().size()!=1)
            std::_Exit(32);
        GSDumpReplayerLoadInitialState();
        s_needs_state_loaded=false;
        if (s_initial_state_hook) s_initial_state_hook();
        extern void PilotReplay(const u8*,const u8*,GSDumpReplayer::PacketHook);
        MTGS::RunOnGSThread([]() {
            PilotReplay(s_dump_file->GetRegsData().data(), s_dump_file->GetStateData().data(), s_packet_hook);
        });
        MTGS::WaitGS(false);
        Host::RequestVMShutdown(false,false,false);
        return;
    }
"""


def patch(name,text):
    if name=="GS/GSClut.cpp":
        anchor="void GSClut::Reset()\n{"
        i=text.index(anchor)
        end=text.index("\n}",i)
        return text[:end]+CLUT+text[end:]
    if name=="GS/GSState.cpp":
        anchor="int GSState::Defrost(const freezeData* fd)"
        text=once(text,anchor,"thread_local const u8* pilot_palette=nullptr;\n"
                              "thread_local const int* pilot_read_cursor=nullptr;\n"+anchor)
        start=text.index("\t// Force CLUT to be reloaded.",text.index(anchor))
        end=text.index("\n\tg_perfmon.SetFrame(0);",start)
        return text[:start]+DEFROST+"    {\n"+text[start:end]+"    }\n"+text[end:]
    if name=="GSDumpReplayer.cpp":
        text=once(text,"if (mfd.retval != 0)",'if (mfd.retval != 0 && std::getenv("PILOT_GS")) std::_Exit(33);\n\tif (mfd.retval != 0)')
        anchor="void GSDumpReplayerCpuExecute()\n{"
        return once(text,anchor,anchor+EXECUTE)
    if name=="../pcsx2-gsrunner/GSLadder.cpp":
        for arg in ("rc","cadence"):
            anchor=f"MTGS::RunOnGSThread([packet_index, tag, {arg}]() {{ CaptureOnGSThread(packet_index, tag, {arg}); }});"
            text=once(text,anchor,f'if (std::getenv("PILOT_GS")) CaptureOnGSThread(packet_index,tag,{arg}); else '+anchor)
        return text
    if name=="GS/GS.cpp":
        return text+"\n"+(HERE/"gs_prefix.hpp").read_text().replace("#pragma once","")+"\n"+(HERE/"armsx2_stream.hpp").read_text()
    raise ValueError(name)


def stage(tree):
    def git(*args):
        return subprocess.check_output(["git","-C",tree,*args],text=True)
    if git("rev-parse","HEAD").strip()!=REVISION: raise ValueError("unexpected checkout")
    receipt=tree.parent/"armsx2-probe-sources.json"
    prior=json.loads(receipt.read_text()) if receipt.exists() else {}
    files={}
    for name in ("GS/GSClut.cpp","GS/GSState.cpp","GSDumpReplayer.cpp","../pcsx2-gsrunner/GSLadder.cpp","GS/GS.cpp"):
        file=(tree/"pcsx2"/name).resolve()
        rel=file.relative_to(tree.resolve()).as_posix()
        base=git("show",REVISION+":"+rel)
        if file.read_text()!=base and prior.get(rel)!=hashlib.sha256(file.read_bytes()).hexdigest():
            raise ValueError("local edits in "+rel)
        files[rel]=patch(name,base)
    for rel,source in files.items():
        file=tree/rel
        if file.read_text()!=source: file.write_text(source)
    result={rel:hashlib.sha256((tree/rel).read_bytes()).hexdigest() for rel in files}
    receipt.write_text(json.dumps(result,indent=2)+"\n")
    print(receipt.read_text())


if __name__=="__main__":
    stage(Path(sys.argv[1]))
