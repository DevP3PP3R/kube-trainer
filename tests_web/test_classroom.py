import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from web import server
from web.grade import grade, QUIZ
from web.lab import ROOT, LABS, Lab, LabError


class Classroom(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lab=Lab(Path(tmp.name))
        self.client=TestClient(server.app,base_url=server.ORIGIN)
        self.addCleanup(self.client.close)
        self.headers={'X-KT':server.TOKEN}

    def test_auth(self):
        self.assertEqual(self.client.get('/api/status').status_code,403)
        self.assertEqual(self.client.get('/api/status',headers=self.headers).status_code,200)
        for key,value in [('Host','other.example'),('Origin','https://other.example')]:
            self.assertEqual(self.client.post('/api/setup',headers={**self.headers,key:value}).status_code,403)

    def test_paths(self):
        for path in ('../lab.yaml','/tmp/a.yaml','-o.yaml','x.yml;id','a.txt','yaml-lab/../a.yaml'):
            with self.assertRaises(LabError):
                self.lab.file(path)
        self.assertEqual(self.client.get('/assets/server.py').status_code,404)

    def test_content(self):
        items=json.loads((ROOT/'static/lessons.json').read_text())
        self.assertEqual([i['id'] for i in items],list(LABS))
        self.assertIn('kubectl diff',items[10]['html'])
        self.assertIn('dock-internal',items[-1]['html'])

    def test_quiz(self):
        for step,(_,answers,key) in QUIZ.items():
            for i in range(len(answers)):
                data=self.client.post('/api/check',json={'step':step,'answer':i},headers=self.headers).json()
                self.assertEqual(data['passed'],i==key)
        self.assertEqual(self.client.post('/api/check',json={'step':'3'},headers=self.headers).status_code,409)

    def test_guard(self):
        self.lab.state['uid']='original'
        self.lab.config.touch()
        with patch.object(self.lab,'read',return_value={'metadata':{'uid':'different'}}), \
             patch.object(self.lab,'k') as k, self.assertRaises(LabError):
            self.lab.reset('3')
        k.assert_not_called()

    def test_solo_requires_observation(self):
        pod={'metadata':{'uid':'solo'},'spec':{'containers':[{'image':'nginx:1.28'}]},
             'status':{'conditions':[{'type':'Ready','status':'True'}]}}
        with patch.object(self.lab,'guard'),patch.object(self.lab,'read',side_effect=[{},pod,pod,{}]):
            self.assertFalse(grade(self.lab,'3')['passed'])
            self.assertTrue(grade(self.lab,'3')['note'])
            self.assertFalse(grade(self.lab,'3')['passed'])
            self.assertTrue(grade(self.lab,'3')['passed'])

    def test_save_conflict(self):
        with patch.dict(server.status,ready=True),patch.object(server.lab,'guard'), \
             patch.object(server.lab,'files',return_value=['a.yaml']),patch.object(server.lab,'file',return_value='other') as f:
            r=self.client.post('/api/file',json={'path':'a.yaml','previous':'old','body':'new'},headers=self.headers)
            self.assertEqual(r.status_code,409)
            f.assert_called_once_with('a.yaml')

    def test_tutor_requires_recent_snapshot(self):
        with patch.object(server,'coach') as tutor, patch.dict(server.last_check,{'6':'current'},clear=True):
            r=self.client.post('/api/coach',json={'step':'6','snapshot':'invented'},headers=self.headers)
            self.assertEqual(r.status_code,409)
            tutor.assert_not_called()
            tutor.return_value='hint'
            r=self.client.post('/api/coach',json={'step':'6','snapshot':'current'},headers=self.headers)
            self.assertEqual(r.json(),{'hint':'hint'})
            tutor.assert_called_once_with('current')

    def test_tutor_omits_client_output_and_secrets(self):
        from web.coach import summary,coach
        value=summary('6',dict(passed=False,note='',checks=[dict(ok=False,label='client → music · HTTP private-output')]))
        self.assertNotIn('private-output',value)
        def fake(args,**options):
            self.assertNotIn('OPENAI_API_KEY',options['env'])
            self.assertIn('read-only',args)
            self.assertIn(value,options['input'])
            Path(args[args.index('-o')+1]).write_text('관찰 질문')
        with patch.dict('os.environ',{'OPENAI_API_KEY':'do-not-pass'}),patch('web.coach.subprocess.run',side_effect=fake):
            self.assertEqual(coach(value),'관찰 질문')

    def test_service_with_zero_endpoints(self):
        from web.grade import ready_targets
        empty=[{'endpoints':None},{'endpoints':[]},{}]
        self.assertEqual(ready_targets(empty),set())
        mixed=empty+[{'endpoints':[{'targetRef':{'uid':'pod1'},'conditions':{'ready':True}},
                                  {'targetRef':{'uid':'pod2'},'conditions':{'ready':False}}]}]
        self.assertEqual(ready_targets(mixed),{'pod1'})


class BrowserLaunch(unittest.TestCase):
    url = 'http://127.0.0.1:8765/#test-key'

    @patch.dict('os.environ', {'KT_NO_BROWSER': '0'})
    @patch('web.server.sys.platform', 'darwin')
    @patch('web.server.webbrowser.open')
    @patch('web.server.subprocess.run')
    def test_mac_uses_open_without_applescript(self, run, browser):
        server.open_classroom(self.url)
        self.assertEqual(run.call_args.args[0], ['/usr/bin/open', self.url])
        browser.assert_not_called()

    @patch.dict('os.environ', {'KT_NO_BROWSER': '0'})
    @patch('web.server.sys.platform', 'darwin')
    @patch('web.server.webbrowser.open')
    @patch('web.server.subprocess.run', side_effect=OSError('unavailable'))
    @patch('builtins.print')
    def test_failed_open_explains_manual_access(self, output, run, browser):
        server.open_classroom(self.url)
        self.assertIn('접속 주소', output.call_args.args[0])
        browser.assert_not_called()

    @patch.dict('os.environ', {'KT_NO_BROWSER': '1'})
    @patch('web.server.webbrowser.open')
    @patch('web.server.subprocess.run')
    def test_manual_mode_does_not_spawn(self, run, browser):
        server.open_classroom(self.url)
        run.assert_not_called()
        browser.assert_not_called()


class TerminalResize(unittest.TestCase):
    def test_pty_and_detached_child_get_new_size(self):
        import os
        import pty
        import signal
        from unittest.mock import Mock
        master, slave = pty.openpty()
        try:
            proc = Mock()
            proc.poll.return_value = None
            server.resize(master, 32, 97, proc)
            self.assertEqual(os.get_terminal_size(slave), (97, 32))
            proc.send_signal.assert_called_once_with(signal.SIGWINCH)
            # A completed process should not be signaled.
            proc.reset_mock()
            proc.poll.return_value = 0
            server.resize(master, 20, 70, proc)
            self.assertEqual(os.get_terminal_size(slave), (70, 20))
            proc.send_signal.assert_not_called()
        finally:
            os.close(master)
            os.close(slave)
