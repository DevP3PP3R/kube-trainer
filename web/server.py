"""Single-user local classroom. Start with python -m web.server."""
import asyncio
import fcntl
import hmac
import json
import os
import pty
import secrets
import signal
import struct
import subprocess
import sys
import termios
import threading
import webbrowser
from contextlib import contextmanager

import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .coach import coach, summary
from .grade import QUIZ, grade, inspect
from .lab import LABS, NS, ROOT, Lab, LabError, prerequisite

HOST='127.0.0.1:8765'
ORIGIN='http://'+HOST
TOKEN=secrets.token_urlsafe(32)
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
lab=Lab()
lock=threading.Lock()
last_check={}
status=dict(ready=False,busy=False,message=prerequisite() or '전용 클러스터를 준비하세요.')


def auth(value):
    return isinstance(value,str) and hmac.compare_digest(value.encode(),TOKEN.encode())


@app.middleware('http')
async def protect(req: Request, call_next):
    if (req.headers.get('host')!=HOST or req.headers.get('origin',ORIGIN)!=ORIGIN or
            (req.url.path.startswith('/api/') and not auth(req.headers.get('x-kt')))):
        return JSONResponse({'error':'실행기에 나온 링크로 다시 접속하세요.'},403)
    r=await call_next(req)
    r.headers['Cache-Control']='no-store'
    r.headers['Content-Security-Policy']=("default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "connect-src 'self' ws://"+HOST+"; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
    r.headers['X-Content-Type-Options']='nosniff'
    r.headers['Referrer-Policy']='no-referrer'
    return r


@app.exception_handler(LabError)
async def error(request, exc):
    return JSONResponse({'error':str(exc)},409)


@app.get('/')
def home():
    return FileResponse(ROOT/'static'/'index.html')


@app.get('/assets/{filename}')
def asset(filename:str):
    packages=ROOT/'node_modules'/'@xterm'
    assets={'xterm.js':packages/'xterm/lib/xterm.js','xterm.css':packages/'xterm/css/xterm.css',
            'fit.js':packages/'addon-fit/lib/addon-fit.js'}
    for f in ('style.css','app.js','lessons.json'):
        assets[f]=ROOT/'static'/f
    if filename not in assets or not assets[filename].is_file():
        return JSONResponse({'error':'실행기로 의존성을 설치하세요.'},404)
    return FileResponse(assets[filename])


@app.get('/api/status')
def info():
    return {**status,'name':lab.name,'labs':LABS,'quiz':{k:v[:2] for k,v in QUIZ.items()}}


def provision():
    try:
        lab.setup(lambda msg:status.update(message=msg))
        status.update(ready=True,message='실습 준비 완료')
    except Exception as e:
        status.update(ready=False,message=str(e) if isinstance(e,LabError) else '환경 준비 오류 · '+type(e).__name__)
    finally:
        status.update(busy=False)
        lock.release()


@app.post('/api/setup')
def setup():
    if lock.acquire(blocking=False):
        status.update(busy=True,ready=False,message='Docker 확인 중')
        threading.Thread(target=provision,daemon=True).start()
    return info()


@contextmanager
def active():
    if not status['ready'] or not lock.acquire(blocking=False):
        raise LabError('실습 환경이 준비 중이거나 다른 작업이 진행 중이에요.')
    try:
        lab.guard()
        yield
    finally:
        lock.release()


class Submission(BaseModel):
    step:str
    answer:int|None=None


class Document(BaseModel):
    path:str
    body:str=Field(max_length=65536)
    previous:str|None=Field(None,max_length=65536)


@app.post('/api/check')
def check(data:Submission):
    if data.step not in LABS:
        raise LabError('수업을 찾지 못했어요.')
    if data.step in QUIZ:
        return grade(lab,data.step,data.answer)
    with active():
        value=grade(lab,data.step)
        last_check[data.step]=summary(data.step,value)
        return {**value,'snapshot':last_check[data.step]}


class RequestHint(Submission):
    snapshot:str=Field(max_length=2500)


@app.post('/api/coach')
def tutor(data:RequestHint):
    snapshot=last_check.get(data.step)
    if not snapshot or data.snapshot!=snapshot:
        raise LabError('최근 검사 결과가 바뀌었어요. 다시 확인하세요.')
    return {'hint':coach(snapshot)}


@app.post('/api/reset')
def reset(data:Submission):
    if not LABS.get(data.step):
        raise LabError('초기화할 공간이 없어요.')
    with active():
        last_check.clear()
        lab.reset(data.step)
    return {'ok':True}


@app.get('/api/map')
def cluster(ns:str):
    if ns not in NS:
        raise LabError('잘못된 실습 공간이에요.')
    with active():
        return inspect(lab,ns)


@app.get('/api/files')
def files():
    with active():
        return lab.files()


@app.get('/api/file')
def read(path:str):
    with active():
        body=lab.file(path)
        if len(body.encode())>65536:
            raise LabError('64KB가 넘는 파일은 터미널에서 열어 주세요.')
        return dict(body=body)


@app.post('/api/file')
def write(data:Document):
    with active():
        if len(data.body.encode())>65536:
            raise LabError('64KB 이내로 작성하세요.')
        if data.path in lab.files():
            if data.previous is None or lab.file(data.path)!=data.previous:
                raise LabError('이미 있거나 다른 곳에서 수정한 파일이에요. 다시 열어 확인하세요.')
        elif data.previous is not None:
            raise LabError('파일이 이동됐어요. 목록을 새로고침하세요.')
        lab.file(data.path,data.body)
        return {'ok':True}


def resize(fd,rows,cols,proc=None):
    fcntl.ioctl(fd,termios.TIOCSWINSZ,struct.pack('HHHH',max(2,min(200,int(rows))),
                                                max(8,min(500,int(cols))),0,0))
    # kubectl runs in a detached session without a controlling terminal. ioctl
    # changes the PTY dimensions, but it need not notify that process.
    if proc is not None and proc.poll() is None:
        try:
            proc.send_signal(signal.SIGWINCH)
        except ProcessLookupError:
            pass


@app.websocket('/shell')
async def terminal(ws:WebSocket):
    if ws.headers.get('origin')!=ORIGIN or ws.headers.get('host')!=HOST:
        await ws.close(code=1008)
        return
    await ws.accept()
    try:
        hello=await asyncio.wait_for(ws.receive_json(),5)
        if not auth(hello.get('token')) or not status['ready']:
            await ws.close(code=1008)
            return
        await asyncio.to_thread(lab.guard)
    except (WebSocketDisconnect,LabError,ValueError,AttributeError,TimeoutError):
        await ws.close(code=1011)
        return
    master,slave=pty.openpty()
    loop=asyncio.get_running_loop()
    proc=None
    tasks=[]
    try:
        resize(slave,hello.get('rows',24),hello.get('cols',80))
        proc=subprocess.Popen(lab.term('env','PS1=student@lab:\\w$ ','bash','--noprofile','--norc','-i',
                                      interactive=True),stdin=slave,stdout=slave,stderr=slave,start_new_session=True)
        os.close(slave)
        slave=None
        async def output():
            while True:
                event=asyncio.Event()
                loop.add_reader(master,event.set)
                try:
                    await event.wait()
                    buf=os.read(master,16384)
                finally:
                    loop.remove_reader(master)
                if not buf:
                    return
                await ws.send_bytes(buf)
        async def inputs():
            while True:
                msg=await ws.receive_json()
                if msg.get('type')=='resize':
                    resize(master,msg['rows'],msg['cols'],proc)
                elif isinstance(msg.get('input'),str):
                    buf=msg['input'].encode()
                    if len(buf)>65536:
                        return
                    while buf:
                        buf=buf[await asyncio.to_thread(os.write,master,buf):]
        tasks=[asyncio.create_task(f()) for f in (output,inputs)]
        await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        os.close(master)
        if slave is not None:
            os.close(slave)
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                await asyncio.to_thread(proc.wait,timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                await asyncio.to_thread(proc.wait)


def open_classroom(url):
    """Browser launch is optional. macOS Launch Services needs no AppleScript."""
    if os.environ.get('KT_NO_BROWSER') == '1':
        return
    try:
        if sys.platform == 'darwin':
            subprocess.run(['/usr/bin/open', url], check=True, timeout=8,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        if webbrowser.open(url):
            return
    except (OSError, subprocess.SubprocessError, webbrowser.Error):
        pass
    print('브라우저를 자동으로 열지 못했어요. 위의 접속 주소 전체를 브라우저에 붙여 넣으세요.', flush=True)


if __name__=='__main__':
    class ClassroomServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets)
            if self.started:
                url = ORIGIN + '/#' + TOKEN
                print('\nKube Trainer 실행 중 · 이 창을 열어 두세요. 종료는 Ctrl+C'
                      '\n브라우저가 열리지 않으면 아래 주소 전체를 복사해 직접 여세요.'
                      '\n접속 키가 포함되어 있으니 공유하지 마세요.\n' + url + '\n', flush=True)
                threading.Thread(target=open_classroom, args=(url,), daemon=True).start()
    config=uvicorn.Config(app,host='127.0.0.1',port=8765,proxy_headers=False,
                          access_log=False,ws_max_size=300000)
    try:
        ClassroomServer(config).run()
    except KeyboardInterrupt:
        pass
