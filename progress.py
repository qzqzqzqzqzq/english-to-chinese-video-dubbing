from pathlib import Path
import sys,os,subprocess as sp,threading,time,queue,re,traceback,msvcrt
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
root=Path(__file__).resolve().parent
os.chdir(root)
mode=sys.argv[1]
names={'local':'本地配音','online':'在线男声','draft':'生成讲稿'}
app=tk.Tk()
app.title('英文转中文  ·  '+names[mode])
app.geometry('690x385')
app.minsize(590,370)
app.option_add('*Font',('Microsoft YaHei UI',10))
box=ttk.Frame(app,padding=22)
box.pack(fill='both',expand=True)
def label(t,font=10):
    v=ttk.Label(box,text=t,font=('Microsoft YaHei UI',font),anchor='w')
    v.pack(fill='x',pady=4)
    return v
heading=label('正在启动  ·  '+names[mode],16)
name=label('读取文件…')
bar=ttk.Progressbar(box,mode='indeterminate')
bar.pack(fill='x',pady=10)
bar.start()
detail=label('准备运行')
timer=label('')
buttons=ttk.Frame(box)
buttons.pack(side='bottom',fill='x')
log=root/'配音进度.log'
dest=root
started=time.monotonic()
messages=queue.Queue()
proc=None
running=False
stop=False
def worker(paths):
    global proc
    try:
        with log.open('w',encoding='utf8',buffering=1) as f:
            for i,p in enumerate(paths,1):
                if stop:break
                messages.put(('file',f'{i}/{len(paths)}   '+Path(p).name))
                print(time.ctime(),names[mode],p,file=f)
                flags={'local':[],'online':['--online'],'draft':['--draft']}[mode]
                proc=sp.Popen([str(root/'.dub/venv/Scripts/python.exe'),'-X','utf8','-u','dub.py',p,*flags],stdout=sp.PIPE,stderr=sp.STDOUT,encoding='utf8',errors='replace',creationflags=sp.CREATE_NO_WINDOW)
                for line in proc.stdout:
                    print(line.rstrip(),file=f)
                    messages.put(('line',line.strip()))
                rc=proc.wait()
                if rc or stop:
                    messages.put(('end','已停止，重新拖入可继续' if stop else '处理失败，请查看日志'))
                    return
        messages.put(('end','已停止' if stop else '处理完成'))
    except Exception:
        with log.open('a',encoding='utf8') as f:traceback.print_exc(file=f)
        messages.put(('end','启动异常，请查看日志'))
def halt():
    global stop
    if not running:app.destroy();return
    if messagebox.askyesno('停止配音','停止当前任务？已完成的分段会保留。'):
        stop=True
        if proc and proc.poll() is None:proc.terminate()
def tick():
    global running,dest
    while not messages.empty():
        kind,t=messages.get()
        if kind=='file':
            name.config(text=t,wraplength=625)
            heading.config(text='正在启动  ·  '+names[mode])
            detail.config(text='加载音频处理工具…')
            bar.stop();bar.config(mode='indeterminate');bar.start()
        elif kind=='end':
            running=False
            bar.stop()
            bar.config(mode='determinate',value=100 if t=='处理完成' else 0)
            heading.config(text=t)
            close.config(text='关闭')
            if t=='处理完成':detail.config(text='已保存到输出目录，点击下方按钮查看。')
        elif t.startswith('目录 '):
            dest=Path(t[3:])
        elif t.startswith('阶段 '):
            heading.config(text=t[3:])
            detail.config(text='处理中，请稍候…')
            bar.stop();bar.config(mode='indeterminate');bar.start()
        elif t.startswith('进度 '):
            _,stage,n,total,*extra=t.split()
            ratio=float(n)/float(total)
            bar.stop();bar.config(mode='determinate',value=100*ratio)
            heading.config(text=f'{stage}    {ratio:.1%}')
            detail.config(text=' '.join(extra) or f'{n} / {total}')
        elif t:detail.config(text=t[-90:],wraplength=620)
    if running:timer.config(text='已用时  '+time.strftime('%H:%M:%S',time.gmtime(time.monotonic()-started))+'     ·     百分比为当前阶段进度')
    app.after(200,tick)
ttk.Button(buttons,text='打开输出目录',command=lambda:os.startfile(dest)).pack(side='left')
ttk.Button(buttons,text='查看日志',command=lambda:sp.Popen(['notepad.exe',str(log)])).pack(side='left',padx=10)
close=ttk.Button(buttons,text='停止',command=halt)
close.pack(side='right')
app.protocol('WM_DELETE_WINDOW',halt)
def launch():
    import translator
    try:translator.load()
    except translator.Error:
        app.withdraw()
        if sp.call([sys.executable,'-X','utf8',str(root/'settings_ui.py')]):
            app.destroy();return
        app.deiconify()
    global running,lock
    paths=sys.argv[2:] or filedialog.askopenfilenames(title='选择要配音的英文音频')
    if not paths:app.destroy();return
    lock=open(root/'.dub/gui.lock','a+b')
    lock.seek(0)
    try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    except OSError:
        messagebox.showinfo('已有任务','另一个配音窗口正在运行，请查看已有窗口或配音进度.log。')
        app.destroy();return
    running=True
    threading.Thread(target=worker,args=(paths,),daemon=True).start()
    tick()
app.after(100,launch)
app.mainloop()
