"""Qwen4Local RC2. Default is offline. No automatic execution of model output."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import statistics
import sys
import time

HERE=Path(__file__).resolve().parent
PACKAGE=HERE.parent/'Qwen4Local-RC2'
EXPECTED='95d12f96b1bffb979e89a55d93f653f06bc921beca1050206f418de41f05579c'
CASES={'short':(1,2,3,4,5),'smoke':(1,2,3,4,5),'prose':(1,),'hard30':(1,2,3,4,5),
       'M03':(4,),'lookup':(3,4),'mixed':(1,),'study':(5,),'wake':(6,)}
QUESTION='查原始編年史並查看圖片。依序給出秘銀星盤的正確密碼（阿拉伯數字）、圖片 ROUND 下的代號（保留連字號）。只用半形豎線分隔，不加任何解釋。'


def check(cond,detail):
    if not cond:
        raise ValueError(detail)


def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def read(name):
    return json.loads((HERE/name).read_text('utf-8-sig'))


def verify(base):
    manifest=base/'MANIFEST.json'
    check(digest(manifest)==EXPECTED,'Wrong RC2 manifest')
    for file,meta in json.loads(manifest.read_bytes()).items():
        check(digest(base/file)==meta['sha256'],file+' changed')
    for file,h in read('inputs.json').items():
        check(digest(HERE/file)==h,file+' changed')
    e=read('evidence.json')
    check(len(e['gateway'])==14 and e['ids']==list(read('questions.json'))[1:],'review input map')
    print('RC2: 90 files OK. 14 historical route records. No model started by this check.')


def raw(text,limit=64,effort='off'):
    return dict(messages=[dict(role='user',content=text)],max_tokens=limit,temperature=0,top_p=1,reasoning_effort=effort)


def packets(case,n,window=128):
    if case=='study':
        return []
    if case in ('lookup','mixed'):
        rows=[(r['key'],r['data'],r['gold']) for r in read(case+'.json')]
    elif case=='short':
        rows=[('short',dict(read('questions.json')['prose'],temperature=0.,top_p=1.),None)]
    elif case in ('M03','prose','hard30'):
        q=read('questions.json')
        names=read('evidence.json')['ids'] if case=='hard30' else [case]
        rows=[(key,q[key],None) for key in names]
    else:
        msg=raw('原封不動回覆下列號碼，僅輸出五個數字。85176')
        rows=[('text',msg,'85176')]
        if case=='smoke':
            import base64
            uri='data:image/png;base64,'+base64.b64encode((HERE/'photo.png').read_bytes()).decode('ascii')
            content=[{'type':'image_url','image_url':{'url':uri}},
                     {'type':'text','text':'只回答 ROUND 下面的代號，保留連字號，不加標點。'}]
            rows.append(('picture',dict(messages=[dict(role='user',content=content)],max_tokens=128,
                                        temperature=0,reasoning_effort='off'),'X8-35'))
        else:
            rows.append(('talk',msg,'85176'))
    if case in ('lookup','mixed','short','prose','M03','hard30'):
        rows.insert(0,('warm',raw('請只回答數字 42。',64,'low'),None))
    return [(name,dict(q,mode=str(n),context_window=window*1024,stream=False) if n!=6 else
             {k:q[k] for k in ('messages','max_tokens','reasoning_effort')},gold) for name,q,gold in rows]


def verify_route(route,mode,cap,reserve=None):
    ref=read('evidence.json')['gateway'][f'{mode}-{cap}']
    check((route['mode'],route['key'],route['capacity'])==(str(mode),ref['key'],cap),'unexpected model or window')
    check(route['pool_workers']==ref['workers'],'unexpected worker count')
    actual=route['vram_reserve_mib']
    if reserve is not None:
        check(actual==reserve,f'expected {reserve} MiB, got {actual} MiB')
    return actual


def result(name,r,run_s):
    u=r['usage']
    t=r['timings']
    gen=t['generation_s']
    first=t['first_token_s']
    count=u['completion_tokens']
    speed=round(count/(gen-first),1) if first is not None and gen>first else None
    route=r['route']
    out=dict(question=name,mode=route['mode'],key=route['key'],window=route['capacity'],
             reserve_mib=route['vram_reserve_mib'],workers=route['pool_workers'],reuse=route['reuse'],
             input_tokens=u['prompt_tokens'],output_tokens=count,first_s=first,visible_s=t['visible_s'],
             generation_s=gen,client_s=round(run_s,3),wall_tps=speed,
             cached=u.get('prompt_tokens_details',{}).get('cached_tokens'))
    if r.get('choices'):
        out['finish']=r['choices'][0].get('finish_reason')
    if 'stages' in r:
        out['staged_total_s']=r['stages']['elapsed_s']
    return out


def prose_rate(base,row):
    logs=list((base/'runtime').glob('session-*/engine/engine.log'))
    if len(logs)!=1:
        return None
    s=logs[0].read_bytes()[-131072:].decode('utf-8',errors='replace')
    hits=re.findall(r'prompt\s+(\d+)\s+tokens\s*=.*?\),\s*(\d+)\s+generated\s+in\s+\d+\s+ms\s*\(([\d.]+)\s+tok/s\)',s)
    if hits and tuple(map(int,hits[-1][:2]))==(row['input_tokens'],row['output_tokens']):
        return float(hits[-1][2])
    return None


def play(base,case,n,reserve,api,window=128):
    state=api('/health')
    check(not state['loaded'] and not state['busy'],'start from an idle, unloaded gateway')
    check(not state.get('portable_fast',False),'use normal worker settings')
    cap=524288 if case=='study' else (4096 if n==6 else window*1024)
    if reserve is None:
        reserve=1792 if case=='prose' else read('evidence.json')['gateway'][f'{n}-{cap}']['reserve']
    if n==4:
        check(bool(state['dedicated_text'])==(reserve==320),'verify --dedicated-text and --reserve')
    rows=[]
    if case=='study':
        from qwen import picture
        req=dict(document=(HERE/'sample.txt').read_text('utf-8-sig'),question=QUESTION,
                 image_url=picture(HERE/'photo.png'),max_tokens=1536)
        tick=time.perf_counter()
        r=api('/v1/document-image',req,timeout=5200)
        verify_route(r['route'],5,cap,reserve)
        out=result('study',r,time.perf_counter()-tick)
        out['correct']=r['choices'][0]['message']['content'].strip()=='120|X8-35'
        print(json.dumps(out,ensure_ascii=False))
        check(out['correct'] and (out['cached'] or 0)>499000,'answer or reuse failed')
        return
    for k,q,gold in packets(case,n,window):
        if n!=6:
            planned=api('/v1/plan',q,timeout=180)
            reserve=verify_route(planned,n,cap,reserve)
        tick=time.perf_counter()
        r=api('/v1/wake' if n==6 else '/v1/chat/completions',q,timeout=2450)
        elapsed=time.perf_counter()-tick
        if n==6:
            check(r.get('status')=='ok','companion busy')
        verify_route(r['route'],n,cap,reserve)
        out=result(k,r,elapsed)
        answer=(r['reply'] if n==6 else r['choices'][0]['message']['content']).strip()
        if gold is not None:
            out['exact']=answer==str(gold)
        if case=='lookup' and k=='key':
            out['same_prompt_length']=out['input_tokens']==102030
        if k=='M03':
            out['exact_final_line']=bool(re.search(r'(?m)^FINAL_ANSWER:\s*16279\s*\Z',answer))
        if k=='prose':
            time.sleep(.2)
            out['engine_decode_tps']=prose_rate(base,out)
        print(json.dumps(out,ensure_ascii=False),flush=True)
        if k!='warm':
            rows.append(out)
    if case=='mixed':
        print('Seven requests, gateway generation seconds (excluding warmup)',round(sum(t['generation_s'] for t in rows),3))
    if case=='hard30':
        check(len(rows)==30 and all(t['wall_tps'] is not None for t in rows),'invalid or missing timings')
        print('30-item equal weight t/s',round(statistics.mean(t['wall_tps'] for t in rows),1))
        print('Timing only. No model-generated code was executed or graded.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=PACKAGE)
    parser.add_argument('--case',choices=CASES)
    parser.add_argument('--mode',type=int)
    parser.add_argument('--reserve',type=int)
    parser.add_argument('--window',type=int,choices=[128,512],help='K tokens, short/smoke or mode 5 hard30')
    parser.add_argument('--run',action='store_true',help='Explicitly send to the running local RC2 service')
    a=parser.parse_args()
    base=a.root.resolve()
    verify(base)
    if not a.case:
        check(not a.run,'select a case and mode')
        return
    check(a.mode in CASES[a.case],'invalid case/mode combination')
    if a.window is not None:
        check(a.case in ('smoke','short') or (a.case=='hard30' and a.mode==5),'this case uses a fixed window')
    window=a.window or (512 if a.case=='study' else (4 if a.case=='wake' else 128))
    if a.mode==4 and a.reserve==320:
        check(a.case=='lookup','dedicated profile only for lookup')
    if not a.run:
        print('offline preview',a.case,a.mode,str(window)+'K',[t[0] for t in packets(a.case,a.mode,window)] or ['study'])
        return
    sys.path.insert(0,str(base/'src'))
    from access import api
    play(base,a.case,a.mode,a.reserve,api,window)


if __name__=='__main__':
    main()
