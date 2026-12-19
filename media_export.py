"""Local project assets and non-destructive export destinations."""
import hashlib
from pathlib import Path
from uuid import uuid4

ROOT=Path(__file__).resolve().parent
NAMES={'audio':'中文.wav','zh':'中文.srt','both':'双语.srt'}
LABELS={'video':'配音视频','audio':'中文配音','zh':'中文字幕','both':'双语字幕'}


def folders(p,a,d):
    tag=hashlib.sha256(str((str(p),p.stat().st_size,p.stat().st_mtime_ns,a,d)).encode()).hexdigest()[:8]
    return ROOT/'视频输出'/(p.stem[:32]+'_'+tag)


def project(base,tag=None):
    if tag:
        return base/('OpenAI_'+tag)
    # Saved material can still be exported if the credentials are no longer available.
    candidates=[p.parent for p in base.glob('OpenAI_*/讲稿.json')]
    return max(candidates,key=lambda p:(p/'讲稿.json').stat().st_mtime_ns,default=None)


def current(dest,keys):
    if dest is None:return False
    try:
        stamp=(dest/'讲稿.json').stat().st_mtime_ns
        for k in keys:
            asset=(dest/NAMES[k]).stat()
            if asset.st_size<=(44 if k=='audio' else 3) or asset.st_mtime_ns<stamp:
                return False
        return True
    except OSError:
        return False


def temporary(target):
    return target.with_name('.shengying-'+uuid4().hex+target.suffix)


def targets(directory,stem,items):
    """Keep a matching set of names without overwriting an earlier export."""
    directory.mkdir(parents=True,exist_ok=True)
    suffixes={'audio':'_中文配音.wav','zh':'_中文.srt','both':'_双语.srt','video':'_中文配音.mp4'}
    number=1
    while True:
        prefix=stem if number==1 else f'{stem} ({number})'
        paths={k:directory/(prefix+suffixes[k]) for k in items}
        if not any(p.exists() for p in paths.values()):return paths
        number+=1


def copy_asset(source,tmp,progress):
    size=source.stat().st_size
    done=0
    with source.open('rb') as incoming,tmp.open('xb') as output:
        while chunk:=incoming.read(4*1024*1024):
            output.write(chunk)
            done+=len(chunk)
            progress('copy',done,size,source.name)
    if tmp.stat().st_size!=size:
        raise OSError('文件写入不完整，请检查磁盘空间。')
