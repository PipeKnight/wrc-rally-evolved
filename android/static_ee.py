"""Link locally generated EE overlays into a private pilot in capture order."""
from pathlib import Path
import argparse
import re
import shutil


def prepare(source, target, additional=()):
    table = (source / "table.cpp").read_text()
    header = (source / "units.hpp").read_text()
    marker = '#include "units.hpp"'
    ending = '#if defined(_WIN32)'
    flag = "#define PS2_LIVE_EE 1\n"
    if (table.count(marker) != 1 or table.count(ending) != 1 or header.count(flag) != 1
            or table.count("*count = 1u;") != 1 or "return gen::kModules;" not in table
            or table.count("ps2_ee_live_soft") != 1):
        raise ValueError("Expected one module with a known entry check layout")
    body = table[table.index(marker):table.index(ending)]
    if not re.search(r'const ps2::ModuleInfo kModules\[\]', body):
        raise ValueError("Unknown table structure")
    units = re.findall(r"^void ([A-Za-z0-9_]+_unit_[0-9A-Fa-f]+)\(",header,re.M)
    if not units or set(units) != {p.stem for p in source.glob("*unit_*.cpp")}:
        raise ValueError("Incomplete translation")
    target.mkdir(parents=True,exist_ok=False)
    for name in units:
        shutil.copyfile(source / (name+".cpp"), target / (name+".cpp"))
    (target/"units.hpp").write_text(header.replace(flag, ""))
    registrations=[]
    for i,path in enumerate(additional,1):
        prefix=f"extra_{i:03d}"
        temp=target/prefix
        prepare(path,temp)
        for unit in temp.glob("*unit_*.cpp"):
            out=target/unit.name
            if out.exists():
                raise ValueError(f"Duplicated overlay unit {unit.name}")
            out.write_text(unit.read_text().replace(marker, f'#include "{prefix}/units.hpp"'))
        text=(temp/"table.cpp").read_text().replace(marker, f'#include "{prefix}/units.hpp"')
        (target/(prefix+".cpp")).write_text(text.replace("register_mobile_overlay",prefix))
        registrations.append(prefix)
    declarations="".join(f"void {p}();\n" for p in registrations)
    calls="".join(f"    {p}();\n" for p in registrations)
    checks=re.findall(r"case 0u: \*count = (\d+u); return gen::(\w+_soft);",table)
    if table.split("ps2_ee_live_soft")[-1].count("case ")!=len(checks) or len(checks)>1:
        raise ValueError("Unexpected entry checks")
    soft="{}" if not checks else "{gen::"+checks[0][1]+","+checks[0][0]+"}"
    (target/"table.cpp").write_text(body + declarations + """
#include "ps2/ee_live.hpp"
void register_mobile_overlay() {
    static_assert(sizeof(gen::kModules)/sizeof(*gen::kModules)==1);
    const ps2::SoftChecks soft=""" + soft + """;
    ps2::add_modules_ranked(gen::kModules,1u,1,&soft);
""" + calls + "}\n")
    print("Prepared",len(units),"offline units")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("target",type=Path)
    parser.add_argument("additional",nargs="*",type=Path)
    args=parser.parse_args()
    prepare(args.source,args.target,args.additional)
