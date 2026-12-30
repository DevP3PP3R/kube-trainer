"""Opt-in disposable kind smoke test · python -m tests_web.live"""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep, monotonic

from web.grade import grade
from web.lab import Lab, run


def exercise(lab):
    def student(*args):
        return run(lab.term('kubectl',*args),data='',timeout=100)
    def expect(step,intermediate=False):
        until=monotonic()+120
        while True:
            out=grade(lab,step)
            print(step,out,flush=True)
            if out['note'] if intermediate else out['passed']:
                return
            if monotonic()>until:
                raise RuntimeError(f'step {step} did not pass')
            sleep(3)

    lab.setup(lambda msg:print(msg,flush=True))
    assert 'deployment.yaml' in lab.files()
    if os.getenv('KT_TEST_BROWSER')=='1':
        from tests_web.browser import exercise_browser
        exercise_browser(lab)
    print(student('get','nodes','-o','wide'))
    student('run','solo','--image=nginx:1.28','-n','practice')
    expect('3',True)
    student('delete','pod','solo','-n','practice')
    expect('3')
    student('create','deployment','exam-web','--image=nginx:1.28','-n','practice')
    expect('4',True)
    student('delete','pod','-l','app=exam-web','-n','practice')
    expect('4')
    student('scale','deployment','exam-web','--replicas=3','-n','practice')
    expect('5')
    for ns,name,svc,port in [('practice','exam-web','exam-svc',80),('studio','player','music',8080)]:
        student('expose','deployment',name,'--name='+svc,'--port='+str(port),'--target-port=80','-n',ns)
    expect('6')
    lab.file('deployment.yaml',lab.file('deployment.yaml').replace('replicas: 3','replicas: 2'))
    for f in ('pod.yaml','deployment.yaml','service.yaml'):
        student('apply','-f',f)
    expect('7C')
    student('scale','deployment','dock','--replicas=2','-n','harbor')
    student('expose','deployment','dock','--name=dock-internal','--port=8080','--target-port=80','-n','harbor')
    expect('8')
    lab.reset('8')
    assert not grade(lab,'8')['passed']


if __name__=='__main__':
    with TemporaryDirectory() as tmp:
        lab=Lab(Path(tmp))
        try:
            exercise(lab)
        finally:
            if lab.state.get('uid'):
                lab.guard()
                run(['kind','delete','cluster','--name',lab.name,'--kubeconfig',str(lab.config)],timeout=180)
