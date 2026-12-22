from pathlib import Path
import os,sys,json,time,threading,tempfile,subprocess as sp,shutil
from http.server import HTTPServer,BaseHTTPRequestHandler
from dataclasses import replace
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
import translator as tr
from settings_ui import Settings
import video_job
from make_sample import sample_video
received=[]
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def reply(self,obj):
        data=json.dumps(obj).encode()
        self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(data)
    def do_GET(self):
        if self.headers.get('x-api-key'):
            assert self.headers['x-api-key']=='ant-key' and self.headers['anthropic-version']=='2023-06-01'
            assert 'Authorization' not in self.headers
            if self.path=='/v1/models':
                self.reply({'data':[{'id':'claude-a'}],'last_id':'claude-a','has_more':True})
            else:
                assert self.path=='/v1/models?after_id=claude-a'
                self.reply({'data':[{'id':'claude-b'}]})
            return
        if self.headers.get('x-goog-api-key'):
            assert self.headers['x-goog-api-key']=='google-key' and 'Authorization' not in self.headers
            if self.path=='/v1beta/models':
                self.reply({'models':[{'name':'models/embed','supportedGenerationMethods':['embedContent']}],
                            'nextPageToken':'ab+c'})
            else:
                assert self.path=='/v1beta/models?pageToken=ab%2Bc'
                self.reply({'models':[{'name':'models/gemini-2.5-flash','supportedGenerationMethods':['generateContent']}]})
            return
        assert self.path=='/v1/models'
        if self.headers.get('Authorization')!='Bearer local-test-secret':self.send_error(401);return
        self.reply({'data':[{'id':'test-B'},{'id':'test-A'}]})
    def do_POST(self):
        o=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        received.append(o)
        result=json.dumps(dict(translations=[dict(id=1,zh='示例')]))
        if self.path=='/v1/messages':
            assert self.headers['x-api-key']=='ant-key' and self.headers['anthropic-version']=='2023-06-01'
            assert o['system']==tr.PROMPT and o['max_tokens']>0
            assert json.loads(o['messages'][0]['content'])['items'][0]['id']==1
            self.reply({'content':[{'type':'thinking','thinking':'ignore'},{'type':'text','text':result}]})
            return
        if self.path.startswith('/v1beta/models/'):
            assert self.path.endswith(':generateContent') and self.headers['x-goog-api-key']=='google-key'
            assert o['systemInstruction']['parts'][0]['text']==tr.PROMPT
            assert json.loads(o['contents'][0]['parts'][0]['text'])['items'][0]['id']==1
            self.reply({'candidates':[{'finishReason':'STOP','content':{'parts':[{'thought':True,'text':'ignore'},{'text':result}]}}]})
            return
        assert self.headers['Authorization']=='Bearer local-test-secret'
        if o['model']=='denied':
            self.send_error(403)
            return
        if o['model']=='balance':
            self.send_response(403)
            self.end_headers()
            self.wfile.write(json.dumps({'error':{'code':'InsufficientBalance','message':'账户余额不足 local-test-secret'}}).encode())
            return
        chat=self.path=='/v1/chat/completions'
        assert chat or self.path=='/v1/responses'
        doc=json.loads(o['messages'][1]['content'] if chat else o['input'])
        if o['model']=='limit' and len(doc['items'])>2:
            self.send_error(413)
            return
        arr=[dict(id=x['id'],zh='测试中文'+str(x['id'])) for x in reversed(doc['items'])]
        if o['model']=='bad':arr=[]
        s=json.dumps(dict(translations=arr))
        self.reply({'choices':[{'message':{'content':s}}]} if chat else {'output':[{'type':'message','content':[{'type':'output_text','text':s}]}]})
def check():
    server=HTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url='http://127.0.0.1:'+str(server.server_port)
    app=QApplication([]);app.setStyle('Fusion')
    with tempfile.TemporaryDirectory() as folder:
        folder=Path(folder)
        tr.CONFIG=folder/'ShengYing'/'translator.dpapi'
        try:tr.load();raise AssertionError()
        except tr.Error:pass
        d=Settings();d.setAttribute(Qt.WA_DontShowOnScreen);d.show();app.processEvents()
        assert d.batch_chars.currentText()=='10000'
        d.hide();d.url.setText(url);d.key.setText('local-test-secret')
        def click(b):
            b.click()
            for _ in range(300):
                app.processEvents();time.sleep(.01)
                if b.isEnabled():return
            raise AssertionError(d.status.text())
        click(d.refresh)
        assert d.model.count()==2,d.status.text()
        d.model.setCurrentText('test-A');d.effort.setCurrentIndex(5)
        d.batch_chars.setEditText('0')
        d.save.click()
        assert not tr.CONFIG.exists() and '正整数' in d.status.text()
        d.batch_chars.setEditText('12345')
        click(d.test);assert '测试中文' in d.status.text(),d.status.text()
        d.save.click()
        assert b'local-test-secret' not in tr.CONFIG.read_bytes()
        c=tr.load();assert c==d.config() and c.batch_chars==12345
        assert Settings().config()==c
        assert received[-1]['reasoning']=={'effort':'high'}
        tr.CONFIG.write_bytes(tr.protect(json.dumps(vars(c)).encode()))
        assert tr.load()==c
        dialog=Settings()
        for i,key in [(1,'ant-key'),(2,'google-key')]:
            dialog.providers.g.button(i).click()
            assert dialog.key.text()=='' and not dialog.model.currentText()
            dialog.key.setText(key)
            dialog.url.setText(url)
            ids=tr.models(dialog.config())
            assert ids==(['claude-a','claude-b'] if i==1 else ['gemini-2.5-flash'])
            dialog.model.setCurrentText(ids[0])
            dialog.effort.setCurrentIndex(dialog.effort.findData('high'))
            native=dialog.config()
            assert tr.test(native)=='示例'
            if i==1:assert received[-1]['output_config']=={'effort':'high'}
            else:
                assert received[-1]['generationConfig']['thinkingConfig']=={'thinkingBudget':8192}
                assert tr.test(replace(native,model='gemini-3-flash-preview'))=='示例'
                assert received[-1]['generationConfig']['thinkingConfig']=={'thinkingLevel':'HIGH'}
            native.save()
            assert tr.load()==native and key.encode() not in tr.CONFIG.read_bytes()
        dialog=Settings()
        assert dialog.config()==native
        dialog.providers.g.button(0).click()
        assert dialog.config()==c
        c.save()
        try:tr.test(replace(c,model='denied'));raise AssertionError()
        except tr.Error as error:assert '翻译服务 · Responses · HTTP 403' in str(error)
        try:tr.test(replace(c,model='balance'));raise AssertionError()
        except tr.Error as error:assert '余额不足' in str(error) and c.key not in str(error)
        assert tr.test(replace(c,api='chat'))=='测试中文1'
        assert received[-1]['reasoning_effort']=='high'
        tr.test(replace(c,effort=''));assert 'reasoning' not in received[-1]
        for fn in [lambda:tr.models(replace(c,key='bad')),lambda:tr.test(replace(c,model='bad'))]:
            try:fn();raise AssertionError()
            except tr.Error:pass
        rows=[dict(en='hello',start=i,end=i+.9) for i in range(26)]
        n=len(received)
        tr.batch(c,rows,folder,lambda *a:None)
        assert rows[25]['zh']=='测试中文26' and len(received)==n+1
        n=len(received);tr.batch(c,rows,folder,lambda *a:None);assert len(received)==n
        short=rows[:4]
        tr.batch(replace(c,model='limit'),short,folder,lambda *a:None)
        assert [len(json.loads(x['input'])['items']) for x in received[n:]]==[4,2,2]
        assert [r['zh'] for r in short]==['测试中文'+str(i+1) for i in range(4)]
        assert c.tag()!=replace(c,effort='').tag()
        src=sample_video()
        import dub
        orig=dub.root
        os.chdir(orig/'.dub');dub.recognizer();os.chdir(orig)
        dub.root=folder
        (folder/'.dub').mkdir()
        cwd=Path.cwd()
        try:
            sys.argv=['dub.py',str(src),'--draft'];dub.main()
            assert len(list(folder.glob('*/OpenAI_*/讲稿.json')))==1
        finally:os.chdir(cwd);dub.root=orig
        video_job.folders=lambda *args:folder/'video'
        original=video_job.run
        def run(args,*a,**kw):
            if 'video_voice.py' in str(args):
                import soundfile as sf,numpy as np
                for z,dur in json.loads((args[-1]/'任务.json').read_text('utf8')):
                    sf.write(video_job.clip(args[-1],z),.1*np.sin(np.arange(12000)*.12),24000)
            else:original(args,*a,**kw)
        video_job.run=run
        try:
            video_job.main(src,0.,20.,'zh','top',dict(action='generate'))
            project=next(folder.glob('video/OpenAI_*'))
            assert not list(project.glob('*.mp4'))
            assert all((project/k).is_file() for k in ('中文.wav','中文.srt','双语.srt'))
            options=dict(action='export',project=project.name,directory=str(folder/'export'))
            with patch.object(tr,'load',side_effect=AssertionError('unexpected credentials')),patch.object(video_job,'synthesize',side_effect=AssertionError('unexpected synthesis')):
                with patch.object(video_job,'run',side_effect=AssertionError('unexpected encoding')):
                    video_job.main(src,0.,20.,'off','top',dict(options,items=['audio','zh']))
                out=folder/'export'
                assert not list(out.glob('*.mp4'))
                assert next(out.glob('*.wav')).read_bytes()==(project/'中文.wav').read_bytes()
                assert next(out.glob('*.srt')).read_bytes()==(project/'中文.srt').read_bytes()
                video_job.main(src,0.,20.,'zh','top',dict(options,items=['video','audio','both']))
                assert (project.parent/'缓存/captions.srt').read_bytes()==(project/'中文.srt').read_bytes()
                assert next(out.glob('*双语.srt')).read_bytes()==(project/'双语.srt').read_bytes()
                assert len(list(out.glob('*.wav')))==2
                assert not list(out.glob('.shengying-*'))
                assert abs(video_job.info(next(out.glob('*.mp4')))[2]-20)<.1
                assert len((project/'双语.srt').read_text('utf-8-sig').strip().splitlines())>len((project/'中文.srt').read_text('utf-8-sig').strip().splitlines())
            video_job.main(src,0.,20.,'zh','top')
            assert len(list(folder.glob('video/OpenAI_*/*顶部.mp4')))==1
        finally:os.chdir(cwd)
    server.shutdown()
    print('OK settings, protected config, models, chat, responses, retries/cache, audio draft and video integration with mock voice')
if __name__=='__main__':check()
