#!/usr/bin/env python3
"""Independent arithmetic grading of actual SP register streams."""
import argparse,hashlib,json,os,re,subprocess,sys,zlib
from pathlib import Path
from build import build
SUITE="ai_fifo"
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]

def require(ok,message):
    if not ok:raise ValueError(message)

def expected(rom,short=False):
    lengths=list(range(16 if short else 256))
    if not short:
        for bit in range(8,18):
            boundary=2**bit
            lengths.extend(n for n in range(boundary-1,boundary+2) if n>=256)
        lengths.extend((262135,262136,262143))
    for enabled in range(2):
        for mask in range(2):
            for second in (0,16):
                for raw in lengths:
                    length=raw//8*8;first_irq=4 if length else 0
                    queued=int(bool(length))+int(bool(second));front=length or second
                    busy=0x40000000 if queued else 0;full=0x80000001 if queued==2 else 0
                    next_count=min(2,queued+1)
                    next_status=enabled*0x2000000+0x40000000+(0x80000001 if next_count==2 else 0)
                    promoted=(second if queued==2 else 24) if queued else 0
                    yield(length,enabled*0x2000000+(0x40000000 if length else 0),first_irq,
                          front,enabled*0x2000000+busy+full,4 if queued else 0,front,front,front,front,1024 if queued and mask else 0,
                          front or 24,next_status,0 if queued else 4,
                          front or 24,next_status & ~0x02000000,0 if queued else 4,
                          promoted,0x02000000+(0x40000000 if promoted else 0),4 if promoted else 0,
                          1024 if promoted and mask else 0,0,0,
                          0,0x02000000,0,0)

def evaluate(path,rom,short=False):
    cases=128 if short else 2304
    words=27
    width=8
    report=dict(status="error",suite=SUITE,expected_cases=cases,observed_cases=0,graded_cases=0,mismatches=0,examples=[],rom_sha256=hashlib.sha256(rom).hexdigest(),result_file=str(path))
    try:
        with path.open(encoding="ascii") as f:
            require(f.readline()==f"#VELOCE 1 core=N64 rom_crc32={zlib.crc32(rom):08x} channels=v64debug\n","wrong identity")
            require(f.readline()==f"VELOCE 1 n64 {SUITE}\n","wrong suite")
            require(f.readline()==f"BEGIN data cases={cases} words={words}\n","wrong domain")
            for index,want in enumerate(expected(rom,short)):
                row=f.readline()
                require(not row.startswith("LOG timeout stage="),row.strip())
                if not re.fullmatch(r"REG r=[0-9a-f]{"+str(words*width)+r"}\n",row):
                    diagnostic=f.readline()
                    require(not diagnostic.startswith("LOG timeout stage="),diagnostic.strip())
                require(re.fullmatch(r"REG r=[0-9a-f]{"+str(words*width)+r"}\n",row),"missing/malformed row")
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
    parser.add_argument("--ignore-dma-enable-mutant",type=Path,
                        help="Isolated frontend with a core that advances AI while DMA is disabled")
    args=parser.parse_args();args.artifacts.mkdir(parents=True,exist_ok=True)
    def grade(name,rom,short=False,content=None):
        image=args.artifacts/(name+".z64");result=args.artifacts/(name+".result")
        if content is None:image.write_bytes(rom);run(args.emulator,image,result)
        else:result.write_text(content)
        report=evaluate(result,rom,short);(args.artifacts/(name+".json")).write_text(json.dumps(report,indent=2)+"\n");return report,result
    rom=build();require(rom==(HERE/(SUITE+".z64")).read_bytes(),"archive differs")
    baseline,path=grade(SUITE,rom);require(baseline["status"]=="pass",json.dumps(baseline))
    short=build(short=True)
    control,path=grade("control",short,True);require(control["status"]=="pass",json.dumps(control))
    if args.ignore_dma_enable_mutant:
        result=args.artifacts/"ignore-dma-enable-mutant.result"
        run(args.ignore_dma_enable_mutant,args.artifacts/"control.z64",result)
        report=evaluate(result,short,True)
        result.with_suffix(".json").write_text(json.dumps(report,indent=2)+"\n")
        require(report["status"]=="fail" and report["mismatches"]==128,
                "ignored DMA enable fault did not fail all reduced cases")
        print(f"N64 {SUITE}: rejected ignored DMA enable in 128 cases")
    badrom=build(short=True,wrong_length=True)
    bad,_=grade("executed-mutant",badrom,True)
    require(bad["status"]=="fail" and bad["mismatches"]==128,"executed mutant escaped")
    stalled,_=grade("stalled-final",build(short=True,stall_final=True),True)
    require(stalled["status"]=="error" and stalled.get("detail")=="LOG timeout stage=wait_final",
            "stalled FIFO did not terminate at the final drain")
    content=path.read_text();row=next(line for line in content.splitlines() if line.startswith("REG r="))
    words=27
    width=8
    for field in range(words):
        n=6+field*width;changed=row[:n]+format(int(row[n:n+width],16)^1,f"0{width}x")+row[n+width:]
        bad,_=grade(f"field-{field}",short,True,content.replace(row,changed,1));require(bad["status"]=="fail" and bad["mismatches"]==1,"field escaped")
    cases=128
    for name,broken in (("missing-row",content.replace(row+"\n","",1)),("bad-row",content.replace(row,"REG r=bad",1)),("wrong-domain",content.replace(f"cases={cases} words={words}",f"cases={cases+1} words={words}",1)),("false-pass",content.replace("END observations_complete","END 0/0")),("missing-trailer",content[:content.index("#VELOCE end ")]),("unterminated",content.rstrip("\n")),("trailing",content+"extra\n")):
        bad,_=grade(name,short,True,broken);require(bad["status"]=="error",name+" accepted")
    print(f"N64 {SUITE}: PASS {baseline['graded_cases']}/{baseline['expected_cases']} rows; executed mutant, {words} field and 7 stream controls rejected")
    return 0
if __name__=="__main__":sys.exit(main())
