"""Temporary offline Android replay harness. A test checkpoint never touches player cards."""
from pathlib import Path
import sys
from profile_frontend import once

def patch(game,src,out):
    frame={"wrc":13900,"sega":9400,"toca2":5900,"toca3":4900,"rre":5900}[game]
    app=(src/"game.cpp").read_text()
    anchor='std::string log=std::string(folder)+"/runtime-waits.txt";'
    app=once(app,anchor,anchor+f'''
        setenv("PILOT_STATE",(std::string(folder)+"/qa-{game}-benchmark-{frame}-v1.state").c_str(),1);''')
    anchor='ps2::boot(entry,{name});'
    app=once(app,anchor,anchor+f'''
    if(probeEnv && std::getenv("PILOT_STATE")) {{
        o.memcard_path.clear();
        const std::string qaFile=std::getenv("PILOT_STATE");
        if(access(qaFile.c_str(),F_OK)==0) {{
            if(!ps2::load_state(qaFile) || ps2::frames_run()!={frame})
                return "Invalid QA checkpoint";
        }} else {{
            o.save_state_path=qaFile;
            o.save_state_frame={frame};
        }}
    }}''')
    # A probe must never read a player card, even when boot() runs.
    app=once(app,'register_generated_code();\n#ifdef MOBILE_OVERLAY','if(probeEnv) o.memcard_path.clear();\n    register_generated_code();\n#ifdef MOBILE_OVERLAY')
    (out/"game.cpp").write_text(app)
    link=(out/"link.sh").read_text()
    link=once(link,'"$src/game.cpp"','-I"$src" "$tmp/game.cpp"')
    (out/"link.sh").write_text(link)

if __name__=="__main__":
    patch(sys.argv[1],Path(__file__).parent,Path(sys.argv[2]))
