"""Exercise the actual browser and Linux shell on the temporary test cluster."""
import shutil
import threading
import time

import uvicorn
from playwright.sync_api import sync_playwright, expect
from web import server


def exercise_browser(lab):
    server.lab=lab
    server.status.update(ready=False,message='전용 클러스터를 준비하세요.')
    runner=uvicorn.Server(uvicorn.Config(server.app,host='127.0.0.1',port=8765,
                                        proxy_headers=False,access_log=False))
    thread=threading.Thread(target=runner.run,daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if runner.started:
                break
            time.sleep(0.1)
        assert runner.started
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=shutil.which('google-chrome'))
            page=browser.new_page(viewport={'width':1280,'height':800})
            errors=[]
            page.on('pageerror',lambda err:errors.append(str(err)))
            page.goto(server.ORIGIN+'/#'+server.TOKEN)
            expect(page.locator('#heading')).to_contain_text('입력할 곳')
            page.locator('#prepare').click()
            expect(page.locator('#connection')).to_contain_text('Linux',timeout=20000)
            page.locator('.xterm-screen').click()
            page.keyboard.type('pwd')
            page.keyboard.press('Enter')
            expect(page.locator('.xterm-rows')).to_contain_text('/home/student')
            page.keyboard.type('sleep 30')
            page.keyboard.press('Enter')
            page.keyboard.press('Control+c')
            page.keyboard.type('echo $((61*83))')
            page.keyboard.press('Enter')
            expect(page.locator('.xterm-rows')).to_contain_text('5063')
            page.locator('#quiz input').first.check()
            page.locator('#check').click()
            expect(page.locator('#count')).to_contain_text('1 / 14')
            page.locator('[data-tab=editor]').click()
            expect(page.locator('#filemsg')).to_contain_text('deployment.yaml',timeout=15000)
            page.locator('#source').fill('# browser\n'+page.locator('#source').input_value())
            page.locator('#save').click()
            expect(page.locator('#filemsg')).to_contain_text('저장 완료',timeout=15000)
            assert lab.file('deployment.yaml').startswith('# browser')
            page.locator('[data-tab=overview]').click()
            expect(page.locator('#graph')).to_contain_text('client',timeout=15000)
            page.locator('#menu').click()
            page.locator('#list button').last.click()
            expect(page.locator('article')).to_contain_text('dock-internal')
            assert not errors,errors
            browser.close()
            print('Browser, terminal, editor, state and course navigation passed',flush=True)
    finally:
        runner.should_exit=True
        thread.join(timeout=8)
