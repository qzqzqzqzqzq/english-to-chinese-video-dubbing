"""Exercise translation batching and resume without a translation service."""
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import translator as tr


def subtitles(*lines):
    return [dict(start=i,end=i+1,en=line) for i,line in enumerate(lines)]


class BatchTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.cfg=tr.Config('https://example.invalid','dummy','test',batch_chars=12)
        self.calls=[]
        self.progress=[]
        mock=patch.object(tr,'request',side_effect=self.reply)
        mock.start()
        self.addCleanup(mock.stop)

    def reply(self,cfg,path,body,timeout):
        chat=path=='chat/completions'
        data=json.loads(body['messages'][1]['content'] if chat else body['input'])
        group=data['items']
        self.assertLessEqual(sum(len(r['text']) for r in group),cfg.batch_chars)
        self.calls.append([r['id'] for r in group])
        result=[dict(id=r['id'],zh=r['text']) for r in reversed(group)]
        if cfg.model=='interrupt':
            if len(group)>2:
                return {'status':'incomplete','incomplete_details':{'reason':'max_output_tokens'}}
            if len(self.calls)==3:
                raise tr.Error('stopped')
        if cfg.model=='missing' and len(group)>1:
            result.pop()
        if cfg.model=='truncated' and len(group)>1:
            return {'choices':[{'finish_reason':'length'}]}
        text=json.dumps(dict(translations=result))
        if chat:
            return {'choices':[{'message':{'content':text}}]}
        return {'output':[{'type':'message','content':[{'type':'output_text','text':text}]}]}

    def translate(self,rows,**overrides):
        cfg=replace(self.cfg,**overrides)
        tr.batch(cfg,rows,self.folder,lambda n,total:self.progress.append(n))

    def test_sentence_and_limit(self):
        rows=subtitles('Hi','all!”','Good','day.','ABCD')
        self.translate(rows)
        self.assertEqual(self.calls,[[1,2],[3,4,5]])
        self.assertEqual([row['zh'] for row in rows],[row['en'] for row in rows])

    def test_fallback_and_single_long_subtitle(self):
        rows=subtitles('ab','cd','ef','甲乙。丙丁戊己庚辛')
        self.translate(rows,batch_chars=4)
        self.assertEqual(self.calls,[[1,2],[3],[4],[4],[4]])
        self.assertEqual(rows[-1],dict(start=3,end=4,en='甲乙。丙丁戊己庚辛',zh='甲乙。丙丁戊己庚辛'))
        self.assertEqual(self.progress,[2,3,4])

    def test_retry_smaller_and_resume_with_changed_limit(self):
        rows=subtitles('A.','B.','C.','D.')
        with self.assertRaisesRegex(tr.Error,'stopped'):
            self.translate(rows,model='interrupt')
        self.assertEqual(self.calls,[[1,2,3,4],[1,2],[3,4]])
        self.assertEqual(self.progress,[2])
        fresh=subtitles('A.','B.','C.','D.')
        self.translate(fresh,model='interrupt',batch_chars=2)
        self.assertEqual(self.calls[3:],[[3],[4]])
        self.assertEqual([r['zh'] for r in fresh],['A.','B.','C.','D.'])

    def test_missing_ids_and_chat_length(self):
        for model in ('missing','truncated'):
            self.calls.clear()
            self.translate(subtitles('A.','B.'),model=model,api='chat')
            self.assertEqual(self.calls,[[1,2],[1],[2]])

    def test_older_cache(self):
        rows=subtitles(*(['A.']*30))
        first=[dict(id=i+1,duration=1,text='A.') for i in range(24)]
        key=tr.digest([self.cfg.tag(),first,[],['A.']*3])[:24]
        (self.folder/f'api-{key}.json').write_text(json.dumps(['已译']*24),'utf8')
        self.translate(rows)
        self.assertEqual(self.calls,[list(range(25,31))])
        self.assertEqual(rows[23]['zh'],'已译')
        self.assertEqual(self.progress,[24,30])

    def test_invalid_limits(self):
        for limit in (0,-1,1.5,False):
            with self.assertRaises(tr.Error):
                self.translate(subtitles('Hello.'),batch_chars=limit)
        self.assertEqual(self.calls,[])


if __name__=='__main__':
    unittest.main()
