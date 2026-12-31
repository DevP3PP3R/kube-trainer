"""Exercise the actual browser and Linux shell on the temporary test cluster."""
import shutil
import threading
import time

import uvicorn
from playwright.sync_api import sync_playwright, expect
from web import server


def assert_terminal_geometry(page):
    page.wait_for_function("""() => {
        const frame = document.querySelector('#terminal-frame').getBoundingClientRect();
        const screen = document.querySelector('.xterm-screen').getBoundingClientRect();
        const viewport = document.querySelector('.xterm-viewport').getBoundingClientRect();
        const report = document.querySelector('#report').getBoundingClientRect();
        return screen.width > 0 && screen.height > 0 &&
            screen.right <= frame.right + 1 && screen.bottom <= frame.bottom + 1 &&
            viewport.bottom <= frame.bottom + 1 && frame.bottom <= report.top;
    }""")


def verify_terminal_size(page):
    """Check geometry in the remote PTY, not just in the browser."""
    dims = page.evaluate('() => [term.rows, term.cols]')
    page.locator('.xterm-screen').click()
    page.keyboard.type('stty size')
    page.keyboard.press('Enter')
    page.wait_for_function("""(expected) => {
        const buffer = term.buffer.active;
        for(let i=buffer.baseY+buffer.cursorY-1;i>=Math.max(0,buffer.baseY);i--){
            if(buffer.getLine(i).translateToString(true)===expected.join(' '))return true;
        }
        return false;
    }""", arg=dims)
    assert_terminal_geometry(page)
    return dims


def verify_long_input(page, length):
    alphabet = 'abcdefghijklmnopqrstuvwxyz0123456789'
    value = (alphabet*((length+len(alphabet)-1)//len(alphabet)))[:length]
    command = 'echo '+value
    page.keyboard.type(command)
    # Read all physical rows of Bash's logical input before Enter. This catches
    # early CRs that visually overwrite part of a still-valid command.
    page.wait_for_function("""(expected) => {
        const b=term.buffer.active;
        let end=b.baseY+b.cursorY, start=end;
        while(start>0 && b.getLine(start).isWrapped)start--;
        let actual='';
        for(let i=start;i<=end;i++)actual+=b.getLine(i).translateToString(i===end);
        return actual===expected;
    }""", arg='KT> '+command, timeout=10000)
    page.keyboard.press('Enter')
    page.wait_for_function("""(expected) => {
        const b=term.buffer.active;
        let last=b.baseY+b.cursorY-1;
        if(last<0)return false;
        let first=last;
        while(first>0 && b.getLine(first).isWrapped)first--;
        let actual='';
        for(let i=first;i<=last;i++)actual+=b.getLine(i).translateToString(i===last);
        return actual===expected;
    }""", arg=value, timeout=10000)


def exercise_terminal_layout(page):
    dims=verify_terminal_size(page)
    page.keyboard.type("PS1='KT> '")
    page.keyboard.press('Enter')
    page.wait_for_function("() => term.buffer.active.getLine(term.buffer.active.baseY+term.buffer.active.cursorY).translateToString(true).trimEnd()==='KT>'")
    verify_long_input(page,dims[1]-13)
    verify_long_input(page,dims[1]*2+7)
    # Force width changes in both directions, plus a font-size change.
    for key in ('ArrowRight','ArrowRight','ArrowLeft'):
        previous=page.evaluate('term.cols')
        page.locator('#handle').press(key)
        page.wait_for_function('(old) => term.cols!==old',arg=previous)
        verify_terminal_size(page)
    previous=page.evaluate('term.cols')
    page.locator('#larger').click()
    page.wait_for_function('(old) => term.cols!==old',arg=previous)
    _, cols=verify_terminal_size(page)
    verify_long_input(page,cols*2+7)
    prior=page.evaluate('() => [term.rows,term.cols]')
    page.set_viewport_size({'width':1440,'height':900})
    page.wait_for_function('(old) => term.rows!==old[0] && term.cols!==old[1]',arg=prior)
    verify_terminal_size(page)
    print('Terminal geometry, near-edge and multi-line input, remote PTY resize passed',flush=True)

    # Exercise a real intermediate result after enough output to fill the screen.
    page.locator('#menu').click()
    page.locator('#list button').nth(2).click()
    page.locator('.xterm-screen').click()
    page.keyboard.type('kubectl run solo --image=nginx:1.28 -n practice')
    page.keyboard.press('Enter')
    page.keyboard.type('kubectl wait pod/solo --for=condition=Ready -n practice --timeout=90s')
    page.keyboard.press('Enter')
    expect(page.locator('.xterm-rows')).to_contain_text('pod/solo condition met',timeout=100000)
    page.keyboard.type('for n in $(seq 1 60); do echo terminal-line-$n; done')
    page.keyboard.press('Enter')
    expect(page.locator('.xterm-rows')).to_contain_text('terminal-line-60')
    before=page.evaluate('() => [term.rows, term.cols, document.querySelector("#term").getBoundingClientRect().bottom]')
    page.locator('#check').click()
    expect(page.locator('#result')).to_contain_text('기록했어요.',timeout=20000)
    after=page.evaluate('() => [term.rows, term.cols, document.querySelector("#term").getBoundingClientRect().bottom]')
    assert before==after,(before,after)
    assert_terminal_geometry(page)
    page.locator('.xterm-screen').click()
    page.keyboard.type('echo terminal-still-visible')
    page.keyboard.press('Enter')
    expect(page.locator('.xterm-rows')).to_contain_text('terminal-still-visible')
    page.keyboard.type('kubectl delete pod solo -n practice')
    page.keyboard.press('Enter')
    expect(page.locator('.xterm-rows')).to_contain_text('deleted',timeout=20000)
    # kubectl prints "deleted" before waiting for the Pod to disappear.
    # Wait for the next prompt before checking the completed state.
    page.wait_for_function("() => term.buffer.active.getLine(term.buffer.active.baseY+term.buffer.active.cursorY).translateToString(true).trimEnd()==='KT>'",timeout=90000)
    page.locator('#check').click()
    expect(page.locator('#result')).to_contain_text('완료했어요.',timeout=20000)
    # Return to the fresh state expected by the rest of the live suite.
    page.once('dialog',lambda dialog:dialog.accept())
    page.locator('#reset').click()
    expect(page.locator('#result')).to_contain_text('초기화 완료',timeout=100000)
    print('Terminal dimensions, wrapping, resize and intermediate result layout passed',flush=True)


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
            try:
                exercise_terminal_layout(page)
            except Exception:
                print('Result diagnostic:',page.locator('#result').inner_text(),flush=True)
                print('Terminal diagnostic:',page.evaluate("""() => {
                    const b=term.buffer.active;
                    return {rows:term.rows,cols:term.cols,cursorX:b.cursorX,cursorY:b.cursorY,
                            lines:Array.from({length:term.rows},(_,i)=>{
                                const l=b.getLine(b.baseY+i);
                                return [l.isWrapped,l.translateToString(true)];
                            })};
                }"""),flush=True)
                raise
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
