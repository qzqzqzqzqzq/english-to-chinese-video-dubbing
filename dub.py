import translator as llm
from pathlib import Path
import os,sys,re,hashlib,json,subprocess as sp,asyncio,argparse,time
import numpy as np,soundfile as sf,imageio_ffmpeg
from functools import lru_cache
root=Path(__file__).resolve().parent
ff=imageio_ffmpeg.get_ffmpeg_exe()
S=24000

def write(p,data):
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    tmp.replace(p)

def cmd(*a):
    return sp.check_output([ff,'-nostdin','-v','error','-y',*map(str,a)])

@lru_cache(None)
def recognizer():
    from faster_whisper import WhisperModel
    return WhisperModel('.',device='cpu',compute_type='int8',cpu_threads=6)

def phrases(words):
    buf=[]
    for i,(a,b,w) in enumerate(words):
        buf.append(w)
        if len(buf)==1: start=a
        gap=words[i+1][0]-b if i+1<len(words) else 999
        if (gap>.55 or (b-start>2.5 and i+1<len(words) and words[i+1][2].strip().lower() in ('and','but','so')) or (b-start>2.5 and w.endswith(',')) or i==len(words)-1 or
            (b-start>1.3 and (w.endswith(('.','?','!')) or gap>.36)) or
            (b-start>4 and (w.endswith(',') or gap>.17)) or b-start>8):
            yield dict(start=round(start,3),end=round(b,3),en=''.join(buf).strip())
            buf=[]

def transcribe(x,folder,progress=None):
    rows=[]
    a=0
    def report(pos):
        if progress:
            progress(min(int(pos),len(x)),len(x))
            return
        print('进度 2/4·识别',min(int(pos),len(x)),len(x),stamp(pos/16000)[:8],'/',stamp(len(x)/16000)[:8],flush=True)
    while a<len(x):
        b=len(x)
        if b-a>185*16000:
            mid=a+170*16000
            window=x[mid:mid+15*16000].astype('f').reshape(-1,4000)
            b=mid+int(np.argmin(np.mean(window**2,axis=1)))*4000+2000
        cache=folder/f'asr2-{a}.json'
        if not cache.exists():
            y=x[a:b].astype('f')/32768
            words=[]
            if np.max(abs(y))>.002:
                segments=recognizer().transcribe(y,language='en',beam_size=4,word_timestamps=True,
                    vad_filter=True,vad_parameters=dict(min_silence_duration_ms=650),condition_on_previous_text=False)[0]
                for seg in segments:
                    report(a+seg.end*16000)
                    for w in seg.words:
                        if w.end>w.start and w.word.strip():
                            words.append((a/16000+w.start,min(b/16000,a/16000+w.end),w.word))
            # Recover pauses included in Whisper word timestamps.
            for j,(t,u,w) in enumerate(words):
                if u-t<.48:continue
                offset=max(0,round(t*16000)-a)
                clip=y[offset:round(u*16000)-a]
                active=np.flatnonzero(abs(clip)>max(.004,np.max(abs(clip))*.045)) if len(clip) else []
                if len(active):
                    words[j]=(t+max(0,active[0]-480)/16000,min(u,t+(active[-1]+640)/16000),w)
            write(cache,list(phrases(words)))
        rows+=json.loads(cache.read_text('utf8'))
        report(b)
        a=b
    return rows

@lru_cache(None)
def voice():
    import sherpa_onnx as s
    d='kokoro-int8-multi-lang-v1_0/'
    k=s.OfflineTtsKokoroModelConfig(model=d+'model.int8.onnx',voices=d+'voices.bin',tokens=d+'tokens.txt',
        lexicon=d+'lexicon-zh.txt,'+d+'lexicon-us-en.txt',data_dir=d+'espeak-ng-data',dict_dir=d+'dict')
    return s.OfflineTts(s.OfflineTtsConfig(model=s.OfflineTtsModelConfig(kokoro=k,num_threads=4),rule_fsts=d+'number-zh.fst'))

def synth(z,folder,online):
    key=hashlib.sha256((str(online)+z).encode()).hexdigest()[:20]
    p=folder/(key+'.wav')
    if not p.exists():
        if online:
            import edge_tts
            mp=folder/(key+'.mp3')
            for i in range(4):
                try:
                    asyncio.run(edge_tts.Communicate(z,'zh-CN-YunxiNeural',rate='+6%').save(str(mp)))
                    v=np.frombuffer(cmd('-i',mp,'-ar',S,'-ac',1,'-f','f32le','-'),'<f4')
                    if len(v)>100: break
                except Exception:
                    if i==3: raise
                    time.sleep(2**i)
        else:
            v=np.array(voice().generate(z,sid=50,speed=1.04).samples)
        hit=np.flatnonzero(abs(v)>.004)
        if not len(hit): raise ValueError('合成无声，请校对 '+z)
        tmp=folder/'voice.tmp.wav'
        sf.write(tmp,v[max(0,hit[0]-600):hit[-1]+1000],S)
        tmp.replace(p)
    return sf.read(p,dtype='float32')[0]

def review(rows):
    flags=[]
    for i,r in enumerate(rows):
        en=r['en'].lower()
        z=r['zh']
        missing=[k for k,v in {'dendrite':'树突','soma':'胞体','neuron':'神经元','gradient':'梯度','threshold':'阈值','learning rate':'学习率'}.items() if re.search(r'\b'+k+r's?\b',en) and v not in z]
        if missing or not z or len(z)<len(en.split())*.65 or len(en.split())>6*(r['end']-r['start'])+1:
            flags.append(f"{stamp(r['start'])} 核对原文或术语 {' '.join(missing)}  {r['en']} / {z}")
    return flags

def stamp(t):
    s,ms=divmod(round(t*1000),1000)
    m,s=divmod(s,60)
    return f'{m//60:02}:{m%60:02}:{s:02},{ms:03}'

def render(rows,x,dest,folder,online,progress=None,read_voice=None):
    total=round(len(x)*S/16000)
    out=folder/'mix.wav'
    subtitles=[]
    issues=review(rows)
    cursor=0
    silence=np.zeros(S,'f')
    with sf.SoundFile(out,'w',S,1) as track:
        for i,r in enumerate(rows):
            z=r['zh'].strip()
            if not z:continue
            begin=max(cursor,round(r['start']*S))
            end=round(r['end']*S)
            nxt=round(rows[i+1]['start']*S) if i+1<len(rows) else total
            if not re.search(r'\w',z):
                issues.append(f"{stamp(r['start'])} 空白或标点 {r['en']}")
                continue
            v=(read_voice or synth)(z,folder,online)
            limit=max(1,min(total,nxt-960,end+round(max(0,nxt-end)*.35))-begin)
            ratio=len(v)/max(1,min(limit,end-begin))
            speed=max(.88,min(1.22,ratio),len(v)/limit)
            if speed>1.35 or ratio<.58:
                issues.append(f"{stamp(r['start'])}  {speed:.2f}x  {r['en']}  /  {z}")
            if abs(speed-1)>.02:
                filters=[]
                while speed>2:
                    filters.append('atempo=2')
                    speed/=2
                filters.append('atempo='+str(speed))
                unscaled=v
                v=np.frombuffer(sp.run([ff,'-v','error','-f','f32le','-ar',str(S),'-ac','1','-i','pipe:0','-af',','.join(filters),'-f','f32le','-'],input=v.astype('<f4').tobytes(),stdout=sp.PIPE,check=True).stdout,'<f4').copy()
                if not len(v) or not np.isfinite(v).all() or np.std(v)<.0001:
                    v=unscaled
            if len(v)>limit:
                v=np.interp(np.linspace(0,len(v)-1,limit),np.arange(len(v)),v)
            if not len(v):raise ValueError('请在讲稿中合并过短片段 '+str(r))
            k=min(280,len(v)//2)
            if k:
                v[:k]*=np.linspace(0,1,k)
                v[-k:]*=np.linspace(1,0,k)
            original=x[int(r['start']*16000):int(r['end']*16000)]
            gain=np.clip((max(1,np.std(original))/1500)**.25,.8,1.16) if len(original) else 1.
            while cursor<begin:
                n=min(begin-cursor,S)
                track.write(silence[:n])
                cursor+=n
            track.write(np.tanh(v*.095*gain/max(.001,np.std(v))))
            cursor+=len(v)
            subtitles.append(f'{len(subtitles)+1}\n{stamp(begin/S)} --> {stamp(cursor/S)}\n{z}\n{r["en"]}\n\n')
            if progress:progress(i+1,len(rows))
            else:print('进度 4/4·配音',i+1,len(rows),f'第 {i+1} / {len(rows)} 句',z[:26],flush=True)
        while cursor<total:
            n=min(total-cursor,S)
            track.write(silence[:n])
            cursor+=n
    dest.mkdir(exist_ok=True)
    out.replace(dest/'中文.wav')
    (dest/'双语.srt').write_text(''.join(subtitles),'utf-8-sig')
    (dest/'建议复核.txt').write_text('\n'.join(issues),'utf-8-sig')
    if not progress:print('完成',dest,'需复核',len(issues))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('source',type=Path)
    ap.add_argument('--draft',action='store_true')
    ap.add_argument('--online',action='store_true')
    ap.add_argument('--start',type=float,default=0)
    ap.add_argument('--duration',type=float)
    args=ap.parse_args()
    try:cfg=llm.load()
    except llm.Error as e:raise SystemExit(str(e))
    p=args.source.resolve()
    os.chdir(root/'.dub')
    key=hashlib.sha256(str((str(p),p.stat().st_size,p.stat().st_mtime_ns,args.start,args.duration)).encode()).hexdigest()[:8]
    base=root/(p.stem[:35]+'_'+key)
    folder=base/'缓存'
    base=base/('OpenAI_'+cfg.tag())
    base.mkdir(parents=True,exist_ok=True)
    print('目录',base,flush=True)
    print('阶段 1/4  解码音频',flush=True)
    folder.mkdir(exist_ok=True)
    raw=folder/'audio.pcm'
    if not raw.exists():
        cmd('-ss',args.start,'-i',p,*(['-t',args.duration] if args.duration else []),'-vn','-ar',16000,'-ac',1,'-f','s16le',folder/'tmp.pcm')
        (folder/'tmp.pcm').replace(raw)
    x=np.memmap(raw,dtype='<i2',mode='r')
    script=base/'讲稿.json'
    if not script.exists():
        print('阶段 2/4  加载英文识别模型',flush=True)
        rows=transcribe(x,folder)
        if not rows:raise ValueError('所选范围没有检测到英文讲话')
        print('阶段 3/4  外接语言模型翻译',flush=True)
        llm.batch(cfg,rows,folder,lambda i,n:print('进度 3/4·翻译',i,n,'已翻译',i,'/',n,'句',flush=True))
        flags=review(rows)
        (base/'初稿复核.txt').write_text('\n'.join(flags),'utf-8-sig')
        write(script,rows)
    if args.draft:
        print('可校对的讲稿',script)
        return
    rows=json.loads(script.read_text('utf-8-sig'))
    print('阶段 4/4  准备合成中文语音',flush=True)
    render(rows,x,base/('在线男声' if args.online else '本地男声'),folder,args.online)

if __name__=='__main__':main()
