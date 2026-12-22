import translator as llm
from pathlib import Path
import sys,os,json,subprocess as sp,hashlib,re,traceback
import av,soundfile as sf,numpy as np
import dub
from video_voice import cached,clip
from media_export import folders,project,current,temporary,copy_asset,NAMES,targets
root=dub.root
def info(p):
    with av.open(str(p)) as c:
        if not c.streams.video or not c.streams.audio:raise ValueError('需要同时包含画面和英文语音的视频')
        v=c.streams.video[0]
        length=float(v.duration*v.time_base) if v.duration else c.duration/1e6
        return v.width,v.height,length


class Progress:
    """Report only work that is actually scheduled for this particular export."""
    def __init__(self,steps):
        self.spans={}
        total=sum(steps.values())
        pos=0
        for name,weight in steps.items():
            self.spans[name]=(99*pos/total,99*weight/total)
            pos+=weight

    def __call__(self,name,done=0,total=1,detail='',work=None):
        start,span=self.spans[name]
        fraction=max(0,min(1,done/max(1,total)))
        print('STEP',json.dumps(dict(stage=name,pct=start+span*fraction,
              fraction=fraction if work is None else work,detail=detail),ensure_ascii=False),flush=True)


def run(args,handle=lambda line:None,wd=None):
    proc=sp.Popen(list(map(str,args)),cwd=wd,stdout=sp.PIPE,stderr=sp.STDOUT,text=True,encoding='utf8',errors='replace',creationflags=sp.CREATE_NO_WINDOW)
    tail=[]
    for line in proc.stdout:
        print(line.strip(),flush=True)
        tail=(tail+[line.strip()])[-6:]
        handle(line.strip())
    if proc.wait():raise RuntimeError(' '.join(tail)[-450:])


def save_text(path,text):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(text,'utf-8-sig')
    tmp.replace(path)


def subtitles(dest):
    blocks=(dest/'双语.srt').read_text('utf-8-sig').strip().split('\n\n')
    save_text(dest/'中文.srt','\n\n'.join('\n'.join(b.splitlines()[:3]) for b in blocks)+'\n')


def synthesize(rows,x,cache,dest,progress,remote=False):
    todo={r['zh'].strip():r['end']-r['start'] for r in rows if re.search(r'\w',r['zh'])}
    if not todo:raise ValueError('没有可以合成的台词')
    first=max(rows[:50],key=lambda r:min(6,r['end']-r['start']))
    ref=x[int(first['start']*16000):int(min(first['start']+6,first['end'])*16000)]
    if len(ref)<32000:ref=x[int(first['start']*16000):int((first['start']+5)*16000)]
    voice=cache/('C_'+hashlib.sha256(ref.tobytes()).hexdigest()[:10])
    voice.mkdir(exist_ok=True)
    sf.write(voice/'参考音色.wav',ref,16000)
    dub.write(voice/'任务.json',list(todo.items()))
    progress('voice',detail='加载模型与讲者音色')
    device='GPU'
    state=(0,len(todo),0.)
    batch=0
    def phase(line):
        nonlocal device,state,batch
        if line.startswith('DEVICE '):
            device=line[7:].replace('NVIDIA GeForce ','').replace(' Laptop GPU','')
        elif line.startswith('SYNTH '):
            _,i,n,work,budget=line.split()
            state=(int(i),int(n),float(work)/float(budget) if float(budget)>0 else 1.)
        elif line.startswith('BATCH '):
            batch=int(line.split()[1])
        elif not line.startswith(('COOLING ','COOLED ')):
            return
        i,n,fraction=state
        detail=f'{i} / {n} 句   ·   {device}'
        if line.startswith('COOLING '):
            detail=f'{i} / {n} 句   ·   显卡 {line.split()[1]}°C，降温后自动继续'
        elif batch and i<n:
            detail+=f'   ·   {batch} 句并行' if batch>1 else '   ·   单句'
        progress('voice',i,n,detail,fraction)
    remote_job=None
    if remote:
        import remote_config
        import remote_voice
        profile=remote_config.load()
        if profile.mode=='local' or remote!=profile.fingerprint:
            raise ValueError('算力配置已改变，请重新开始任务。')
        control=Path(os.environ['SHENGYING_RETRY_DIR'])
        (dest/'remote.pending').touch()
        remote_job=remote_voice.synthesize(voice,todo,progress,profile,control)
    elif any(not cached(clip(voice,z)) for z in todo):
        for attempt in range(3):
            try:
                run([root/'.dub/lab/env/Scripts/python.exe','-X','utf8','-u',root/'video_voice.py',voice],phase)
                break
            except RuntimeError as exc:
                if 'CoolingError' in str(exc) or attempt==2 or os.getenv('SHENGYING_UNATTENDED')!='1':raise
                progress('voice',detail='恢复合成引擎')
                os.environ['SHENGYING_BATCH_SIZE']=str([6,2][attempt])
                os.environ['SHENGYING_VOICE_ENGINE']='stock'
    progress('align')
    def align(i,n):
        progress('align',i,n,f'{i} / {n} 段')
    dub.render(rows,x,dest,cache,False,progress=align,
               read_voice=lambda z,*args:sf.read(clip(voice,z),dtype='float32')[0])
    subtitles(dest)
    if remote:
        return profile,remote_job,control


def finish_remote(session,progress):
    import remote_config
    import remote_voice
    profile,job,control=session
    authorization=control/'power.dpapi'
    if not authorization.is_file():return
    message='未执行关机，请检查趣算云实例状态'
    try:
        auth=remote_config.secure_read(authorization)
        authorization.unlink()
        if job and profile.mode=='funhpc' and auth.get('fingerprint')==profile.fingerprint:
            report=lambda detail:progress('align',1,1,detail)
            message=remote_voice.release(profile,job,auth,report)
        else:
            message='未执行关机，请在趣算云检查实例'
    except remote_config.RemoteError as exc:
        message=str(exc)
    except Exception:
        message='关机状态待确认，请在趣算云控制台检查'
    print('POWER',message,flush=True)


def check_remote_output(dest,rows):
    from caption_layout import read_cues
    count=sum(bool(re.search(r'\w',r['zh'])) for r in rows)
    audio=sf.info(str(dest/'中文.wav'))
    if (audio.samplerate!=24000 or not audio.frames or
            any(len(read_cues(dest/name))!=count for name in ('中文.srt','双语.srt'))):
        raise ValueError('本机配音或字幕不完整，已保留远程实例。')


def encode(p,a,duration,mode,place,cache,dest,tmp,progress,layout=None):
    progress('encode',detail='准备画面与音轨')
    vf='pad=ceil(iw/2)*2:ceil(ih/2)*2'
    extra=[]
    layer=None
    layer_weight=0
    if layout is not None:
        from caption_layout import Layout,read_cues,still_args,write_layer
        from PySide6.QtGui import QImage
        layout=Layout.parse(layout)
        first=QImage.fromData(dub.cmd(*still_args(p,a)))
        if first.isNull():raise ValueError('无法读取视频画面尺寸')
        geo=layout.geometry(first.width(),first.height())
        if mode=='off':
            vf=geo.video_filter()
        else:
            cues=read_cues(dest/('双语.srt' if mode=='both' else '中文.srt'))
            layer=temporary(tmp.with_suffix('.mkv'))
            print('STAGING',layer,flush=True)
            layer_weight=.04
            def preparing(i,n):
                progress('encode',i*layer_weight,n,f'字幕排版  {i} / {n}')
            extra=['-i',layer,'-filter_complex',geo.filters(),'-map','[out]','-map','1:a:0']
    elif mode!='off':
        sub=dest/('双语.srt' if mode=='both' else '中文.srt')
        (cache/'captions.srt').write_bytes(sub.read_bytes())
        size=15 if mode=='both' else 18
        vf+=f",subtitles=captions.srt:force_style='FontName=Microsoft YaHei,FontSize={size},Outline=1.2,Shadow=0,MarginV=16,Alignment={8 if place=='top' else 2}'"
    def report(line):
        if line.startswith('out_time_us=') and line[12:].isdigit():
            t=min(duration,int(line[12:])/1e6)
            progress('encode',duration*layer_weight+t*(1-layer_weight),duration,f'{dub.stamp(t)[:8]} / {dub.stamp(duration)[:8]}')
    try:
        if layer:
            write_layer(layer,cues,geo,layout,mode=='both',preparing)
        else:extra=['-map','0:v:0','-map','1:a:0','-vf',vf]
        run([dub.ff,'-nostdin','-v','error','-y','-ss',a,'-i',p,'-i',dest/'中文.wav',*extra,'-t',duration,
             '-c:v','libx264','-preset','veryfast','-crf','18','-pix_fmt','yuv420p',
             '-c:a','aac','-b:a','160k','-movflags','+faststart','-progress','pipe:1',tmp],report,cache)
    finally:
        if layer:layer.unlink(missing_ok=True)
    progress('encode',1,1,'校验画面与音轨')
    if abs(info(tmp)[2]-duration)>.25:raise ValueError('输出长度异常，请检查视频时间戳')


def main(p,a,d,mode,place='bottom',options=None):
    legacy=options is None
    action='export' if legacy else options['action']
    items=['video'] if legacy else options.get('items',[])
    if action not in ('generate','export') or (action=='export' and not items) or set(items)-{'video',*NAMES}:
        raise ValueError('导出类型无效。')
    base=folders(p,a,d)
    cache=base/'缓存'
    if legacy or action=='generate':
        cfg=llm.load()
        dest=project(base,cfg.tag())
    else:
        # An export only reads the selected project's finished assets.
        name=options['project']
        if not re.fullmatch(r'OpenAI_[0-9a-f]{12}',name):raise ValueError('项目无效。')
        dest=base/name
        if not current(dest,NAMES):raise ValueError('项目素材已变化，请重新生成配音。')
    print('DEST',dest,flush=True)
    if os.getenv('SHENGYING_UNATTENDED')=='1':
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    doc=dest/'讲稿.json'
    translated=doc.is_file()
    voice=not current(dest,NAMES)
    if voice or 'video' in items:
        length=info(p)[2]
        duration=min(d or length,length-a)
        if duration<.5:raise ValueError('剩余片段太短，请向前拖动播放位置')
        cache.mkdir(parents=True,exist_ok=True)
        dest.mkdir(parents=True,exist_ok=True)
    steps={}
    if voice:steps['extract']=1
    if not translated:steps.update(recognize=15,translate=10)
    if voice:steps.update(voice=68,align=3)
    if 'video' in items:steps['encode']=5
    if any(k in NAMES for k in items):steps['copy']=.15
    progress=Progress(steps)
    os.chdir(root/'.dub')
    session=None
    if voice:
        progress('extract')
        raw=cache/'audio.pcm'
        if not raw.exists():
            run([dub.ff,'-nostdin','-v','error','-y','-ss',a,'-i',p,'-t',duration,'-map','0:a:0',
                 '-af','aresample=async=1:first_pts=0,apad','-ar',16000,'-ac',1,'-f','s16le',cache/'tmp.pcm'])
            (cache/'tmp.pcm').replace(raw)
        x=np.memmap(raw,dtype='<i2',mode='r')
        if not translated:
            progress('recognize')
            def recognized(i,n):
                progress('recognize',i,n,f'{dub.stamp(i/16000)[:8]} / {dub.stamp(n/16000)[:8]}')
            rows=dub.transcribe(x,cache,progress=recognized)
            if not rows:raise ValueError('片段里没检测到讲话，请选择有英文讲话的位置')
            progress('translate')
            llm.batch(cfg,rows,cache,lambda j,n:progress('translate',j,n,f'{j} / {n} 段'))
            dub.write(doc,rows)
        rows=json.loads(doc.read_text('utf-8-sig'))
        session=synthesize(rows,x,cache,dest,progress,(options or {}).get('remote'))
    if not current(dest,NAMES):raise ValueError('项目文件不完整，请检查保存目录。')
    if action=='generate':
        if session:check_remote_output(dest,rows)
        (dest/'remote.pending').unlink(missing_ok=True)
        if session and options.get('power'):finish_remote(session,progress)
        print('SAVED',json.dumps({'generate':str(dest)},ensure_ascii=False),flush=True)
        return

    if legacy:
        filename='中文配音_'+dict(zh='中文字幕',both='双语字幕',off='无字幕')[mode]+('_顶部' if place=='top' and mode!='off' else '')+'.mp4'
        paths={'video':dest/filename}
    else:
        suffix=f'_{round(a*1000)}-{round((a+d)*1000)}ms' if d else ''
        paths=targets(Path(options['directory']).resolve(),p.stem[:80]+suffix,items)
    copied=0
    total=sum((dest/NAMES[k]).stat().st_size for k in paths if k in NAMES)
    # Stage files beside their destination so a stopped encode leaves no partial MP4.
    staged={}
    try:
        for k,target in paths.items():
            tmp=temporary(target)
            staged[target]=tmp
            print('STAGING',tmp,flush=True)
            if k=='video':
                encode(p,a,duration,mode,place,cache,dest,tmp,progress,
                       options.get('layout') if not legacy else None)
            else:
                def saving(stage,n,size,name):
                    progress('copy',copied+n,total,name)
                progress('copy',copied,total,NAMES[k])
                copy_asset(dest/NAMES[k],tmp,saving)
                copied+=tmp.stat().st_size
            if not tmp.stat().st_size:raise ValueError('文件写入失败。')
        for target,tmp in staged.items():
            if legacy:tmp.replace(target)
            else:tmp.rename(target)
    finally:
        for tmp in staged.values():tmp.unlink(missing_ok=True)
    if 'video' in paths:print('VIDEO',paths['video'],flush=True)
    print('SAVED',json.dumps({k:str(v) for k,v in paths.items()},ensure_ascii=False),flush=True)
    if legacy:print('STATUS 100 导出完成',flush=True)


if __name__=='__main__':
    try:
        main(Path(sys.argv[1]).resolve(),float(sys.argv[2]),float(sys.argv[3]),sys.argv[4],
             sys.argv[5] if len(sys.argv)>5 else 'bottom',json.loads(sys.argv[6]) if len(sys.argv)>6 else None)
    except llm.Error as e:
        print('TRANSLATION_ERROR',str(e).replace('\n',' '),flush=True)
        sys.exit(1)
    except Exception as e:
        traceback.print_exc()
        print('ERROR',str(e).replace('\n',' '),flush=True)
        sys.exit(1)
