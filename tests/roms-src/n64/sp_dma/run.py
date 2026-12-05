#!/usr/bin/env python3
"""Independent arithmetic grading of actual SP register streams."""
import argparse,hashlib,json,os,re,subprocess,sys,zlib
from pathlib import Path
from build import build
SUITE="sp_dma"
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]

def require(ok,message):
    if not ok:raise ValueError(message)

def expected(rom,short=False,skip_middle_row=False):
    for direction in range(2):
        for bank in (0,4096):
            for start in (0,8,4080,4088):
                for raw in range(16 if short else 4096):
                    size=(raw//8+1)*8
                    first=(start+bank//4096*17)%256 if direction else 0
                    last=(start+size-1+bank//4096*17)%256 if direction else (size-1)%256
                    interior=(start+size//2+bank//4096*17)%256 if direction else 0xa5
                    yield(first,last,interior,bank+(start+size)%4096,0,0x700000+size,0xff8,0xff8,1,0,0)
                counts=(2,256) if short else range(1,257)
                extra=(4080,4088) if short else range(24,4096,8)
                profiles=((counts,(0,8,16)),((2,256),extra))
                for rows_set,strides in profiles:
                    for rows in rows_set:
                        for skip in strides:
                            sp_size=8*rows
                            ram_size=sp_size+skip*(rows-1)
                            bank_pattern=bank//4096*17
                            first=(start+bank_pattern)%256 if direction else 0
                            last=(start+sp_size-1+bank_pattern)%256 if direction else (ram_size-1)%256
                            interior=(start+(rows//2)*8+3+bank_pattern)%256 if direction else 0xa5
                            if skip_middle_row and rows>2:
                                # Missing copies leave the guest's destination sentinel.
                                interior=interior^255 if direction else 0
                            length=(skip<<20)|0xff8
                            yield(first,last,interior,bank+(start+sp_size)%4096,
                                  0x6d if direction and rows>1 and skip else 0,
                                  0x700000+ram_size,length,length,1,0,0)


def evaluate(path,rom,short=False,skip_middle_row=False):
    cases=416 if short else 94112
    words=11
    width=8
    report=dict(status="error",suite=SUITE,expected_cases=cases,observed_cases=0,graded_cases=0,mismatches=0,examples=[],rom_sha256=hashlib.sha256(rom).hexdigest(),result_file=str(path))
    try:
        with path.open(encoding="ascii") as f:
            require(f.readline()==f"#VELOCE 1 core=N64 rom_crc32={zlib.crc32(rom):08x} channels=v64debug\n","wrong identity")
            require(f.readline()==f"VELOCE 1 n64 {SUITE}\n","wrong suite")
            require(f.readline()==f"BEGIN data cases={cases} words={words}\n","wrong domain")
            for index,want in enumerate(expected(rom,short,skip_middle_row)):
                row=f.readline();require(re.fullmatch(r"REG r=[0-9a-f]{"+str(words*width)+r"}\n",row),"missing/malformed row")
                got=tuple(int(row[n:n+width],16) for n in range(6,6+words*width,width))
                report["observed_cases"]+=1;report["graded_cases"]+=1
                if got!=want:
                    report["mismatches"]+=1
                    if len(report["examples"])<8:report["examples"].append(dict(index=index,expected=list(want),observed=list(got)))
            require(f.readline()==f"LOG complete cases={cases}\n","missing completion")
            require(f.readline()=="END observations_complete\n","false END")
            require(re.fullmatch(r"#VELOCE end reason=terminator frames=\d+ cycles=\d+ status=-1\n",f.readline()),"invalid trailer")
            require(not f.read(),"trailing data")
            report["status"]="fail" if report["mismatches"] else "pass"
    except (ValueError,OSError,UnicodeError) as e:report["detail"]=str(e)
    return report

def run(emulator,image,result):
    env=os.environ.copy()
    for key in ("INPUT","INPUT_FILE","DEBUG","TRACE","TRACE_FILE","VELOCE_TEST_RESETS"):env.pop(key,None)
    env.update(HEADLESS="1",FRAMES="50000",VELOCE_TEST_OUT=str(result.resolve()),VELOCE_TEST_EXIT="1")
    emulator=emulator.resolve()
    p=subprocess.run([str(emulator),str(image.resolve())],cwd=emulator.parent,env=env,capture_output=True,text=True,timeout=600)
    require(p.returncode==0,p.stdout+p.stderr);result.with_suffix(".log").write_text(p.stdout+p.stderr)

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--emulator",type=Path,default=ROOT/"build/bin/veloce");parser.add_argument("--artifacts",type=Path,default=ROOT/f"build/artifacts/owned/n64_{SUITE}")
    parser.add_argument("--skip-middle-row-mutant",type=Path,
                        help="Isolated frontend with an N64 core that skips row count//2 for counts above two")
    args=parser.parse_args();args.artifacts.mkdir(parents=True,exist_ok=True)
    def grade(name,rom,short=False,content=None):
        image=args.artifacts/(name+".z64");result=args.artifacts/(name+".result")
        if content is None:image.write_bytes(rom);run(args.emulator,image,result)
        else:result.write_text(content)
        report=evaluate(result,rom,short);(args.artifacts/(name+".json")).write_text(json.dumps(report,indent=2)+"\n");return report,result
    rom=build();require(rom==(HERE/(SUITE+".z64")).read_bytes(),"archive differs")
    baseline,path=grade(SUITE,rom);require(baseline["status"]=="pass",json.dumps(baseline))
    if args.skip_middle_row_mutant:
        result=args.artifacts/"skip-middle-row-mutant.result"
        run(args.skip_middle_row_mutant,args.artifacts/(SUITE+".z64"),result)
        report=evaluate(result,rom,skip_middle_row=True)
        report["expected_fault"]="skip_middle_row"
        result.with_suffix(".json").write_text(json.dumps(report,indent=2)+"\n")
        require(report["status"]=="pass",
                "middle-row fault output differed from the per-field fault oracle")
        print(f"N64 {SUITE}: exact middle-row fault confirmed in 20,336 cases")
    short=build(short=True)
    control,path=grade("control",short,True);require(control["status"]=="pass",json.dumps(control))
    badrom=build(short=True,wrong_length=True)
    bad,_=grade("executed-mutant",badrom,True)
    require(bad["status"]=="fail" and bad["mismatches"]==416,"executed mutant escaped")
    content=path.read_text();row=next(line for line in content.splitlines() if line.startswith("REG r="))
    words=11
    width=8
    for field in range(words):
        n=6+field*width;changed=row[:n]+format(int(row[n:n+width],16)^1,f"0{width}x")+row[n+width:]
        bad,_=grade(f"field-{field}",short,True,content.replace(row,changed,1));require(bad["status"]=="fail" and bad["mismatches"]==1,"field escaped")
    cases=416
    for name,broken in (("missing-row",content.replace(row+"\n","",1)),("bad-row",content.replace(row,"REG r=bad",1)),("wrong-domain",content.replace(f"cases={cases} words={words}",f"cases={cases+1} words={words}",1)),("false-pass",content.replace("END observations_complete","END 0/0")),("missing-trailer",content[:content.index("#VELOCE end ")]),("unterminated",content.rstrip("\n")),("trailing",content+"extra\n")):
        bad,_=grade(name,short,True,broken);require(bad["status"]=="error",name+" accepted")
    print(f"N64 {SUITE}: PASS {baseline['graded_cases']}/{baseline['expected_cases']} rows; executed mutant, {words} field and 7 stream controls rejected")
    return 0
if __name__=="__main__":sys.exit(main())
