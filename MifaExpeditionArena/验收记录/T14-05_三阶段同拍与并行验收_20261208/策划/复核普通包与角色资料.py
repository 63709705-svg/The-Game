"""从成品普通入口验证清单、干净存档、点选营地角色资料与原生退出。"""
import argparse
from contextlib import nullcontext
import ctypes as ct
from ctypes import wintypes as wt
from hashlib import sha256
import json
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile
import time
from zipfile import ZipFile
from PIL import Image, ImageGrab, ImageStat

HERE = Path(__file__).resolve().parent
PROJECT = next(p for p in HERE.parents if (p/'header.project').is_file())
TOOLS = PROJECT/'playtest_assets'
sys.path.insert(0, str(TOOLS))
from click_input_pair import (Input, MouseInput, activate_target, cursor_pos, expose_card_window, foreground_window,
                              get_rect, hit_window, move_cursor, root_window, same_window, send_mouse, set_dpi, to_screen)
from multiplayer_present import holders
from run_check import open_evidence
from solo_exit_window import windows_for, children_of, exit_confirmation
from y3_test_job import TestJob, checked, post_message

def read(path):
    with open_evidence(path) as f:
        return f.read()

def bind(log, job):
    owners = [o for o in holders(log) if o['pid'] in job._members()]
    windows = [w for o in owners for w in windows_for(o['pid']) if w['title']=='Y3' and w['enabled']
               and w['size'][0]>=600 and w['size'][1]>=360]
    if len(windows)!=1:
        raise RuntimeError(f'独立房间窗口尚未确定 {windows}')
    return windows[0]

def audit(package, output):
    output.mkdir(exist_ok=True,parents=True)
    report={'入口':'开始单人试玩.cmd','包':package.name,'SHA256':sha256(package.read_bytes()).hexdigest(),
            '模式':'ordinary','人数':1,'阶段':'prepare','新账号余额':0,'点击':[], '原图':[]}
    with tempfile.TemporaryDirectory(prefix='MifaTrialBio-',ignore_cleanup_errors=True) as temp:
        dest=Path(temp).resolve()
        with ZipFile(package) as z:
            names=z.namelist();manifest=json.loads(z.read('资源与文件清单.json'))
            assert len(set(names))==len(names) and set(names)==set(manifest)|{'试玩说明.txt','资源与文件清单.json'}
            for key in names:
                assert (dest/key).resolve().is_relative_to(dest) and '\\' not in key
            for key,expected in manifest.items():
                assert sha256(z.read(key)).hexdigest()==expected and Path(key).name!='archive_storage.json' and '.log' not in Path(key).parts,key
            report.update(项目文件数=len(manifest),包字节=package.stat().st_size,干净档=True)
            z.extractall(dest)
        proj=dest/'MifaExpeditionArena'
        assert json.loads((proj/'header.project').read_text('utf-8-sig'))['project_id']!=json.loads((PROJECT/'header.project').read_text('utf-8-sig'))['project_id']
        base=proj/'maps/EntryMap/script/.log'
        base.mkdir(exist_ok=True);(base/'lua_player01_玩家_1.log').touch()
        def persist(): (output/'试玩包复核.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n','utf-8')
        job=TestJob(os.environ['COMSPEC'],['/d','/c','开始单人试玩.cmd'],cwd=proj)
        with job:
            end=time.monotonic()+155
            window=None
            while not window:
                if not job.active_process_count or time.monotonic()>end:raise TimeoutError('未取得普通干净营地的独占窗口')
                for log in base.rglob('lua_player01_*.log'):
                    body=read(log)
                    if all(k.encode() in body for k in ['[MIFA_ACCESS] entry=ordinary','event=READY players=1','phase=prepare','action=load status=new balance=0']):
                        try:window=bind(log,job)
                        except RuntimeError:continue
                        break
                if not window:time.sleep(.4)
            (output/'普通房启动.log').write_bytes(body)
            report['窗口']=window;persist()
            hwnd=window['hwnd']
            def owner():
                if window['pid'] not in job._members() or not same_window(window):raise RuntimeError('窗口所有权变化')
            def capture(label):
                owner();path=output/(label+'.png')
                binding=Path(sysconfig.get_path('purelib'))/'windows_capture/windows_capture.pyd'
                spec=importlib.util.spec_from_file_location('windows_capture',binding)
                native=importlib.util.module_from_spec(spec);spec.loader.exec_module(native)
                info={}
                def frame_received(frame,size,width,height,stop,ticks):
                    if width>0 and height>0 and ticks>0 and frame.bytes_per_row*height==size:
                        with Image.frombytes('RGB',(width,height),frame.buffer_view(),'raw','BGRX',frame.bytes_per_row,1) as im:
                            im.save(path);info.update(source='WGC-default',size=list(im.size),frame_qpc_100ns=ticks,
                                rms_contrast=round(ImageStat.Stat(im.convert('L')).stddev[0],2))
                        stop[0]=True
                native.NativeWindowsCapture(frame_received,lambda:None,False,None,None,None,None,None,None,hwnd).start()
                owner()
                assert info['rms_contrast']>3
                report['原图'].append({'文件':path.name,**info});persist()
                print(label,info,flush=True)
            def click(label,x,y):
                owner()
                rect=wt.RECT();checked(get_rect(hwnd,ct.byref(rect)))
                scale=min(rect.right/1920,rect.bottom/1080)
                point=wt.POINT(round(rect.right/2+x*scale),round(rect.bottom/2-y*scale))
                local=[point.x,point.y];checked(to_screen(hwnd,ct.byref(point)))
                checked(move_cursor(point.x,point.y));time.sleep(.09)
                actual=wt.POINT();checked(cursor_pos(ct.byref(actual)))
                physical=(actual.x,actual.y)==(point.x,point.y) and root_window(hit_window(actual),2)==hwnd
                owner()
                if physical:
                    checked(send_mouse(1,ct.byref(Input(0,MouseInput(dwFlags=2))),ct.sizeof(Input)))
                    try:time.sleep(.10)
                    finally:checked(send_mouse(1,ct.byref(Input(0,MouseInput(dwFlags=4))),ct.sizeof(Input)))
                else:
                    coord=local[0]|(local[1]<<16)
                    checked(post_message(hwnd,0x0200,0,coord));checked(post_message(hwnd,0x0201,1,coord))
                    time.sleep(.10);checked(post_message(hwnd,0x0202,0,coord))
                report['点击'].append(dict(按钮=label,客户区坐标=local,方式='SendInput' if physical else 'WM_LBUTTON',前台=foreground_window()==hwnd));time.sleep(.45)
            set_dpi(-4)
            time.sleep(1)
            focus={};active=activate_target(window,focus,owner,restore=True)
            with (nullcontext() if active else expose_card_window(window,focus,owner)):
                capture('01_原生选角')
                click('人物资料',307,-70);capture('02_闻烛')
                click('下一位',330,-206);capture('03_赫照')
                click('下一位',330,-206);capture('04_弦舟未开放')
                click('返回选角',0,-206);capture('05_返回选角')
                before=read(log)
                assert b'event=ROLE_SELECT' not in before
                click('选择闻烛',-307,-70)
                end=time.monotonic()+7
                while b'role=CH_001 starter=SP_003 accepted=1' not in read(log):
                    if time.monotonic()>end:raise TimeoutError('未观测到真实的闻烛选择')
                    time.sleep(.25)
                capture('06_闻烛准备')
                click('更换角色',-46,8);click('人物资料',307,-70);capture('07_已选闻烛资料')
                click('下一位',330,-206);click('下一位',330,-206);capture('08_已准备时预览弦舟')
                click('返回选角',0,-206);capture('09_预览后返回')
                after=read(log);assert after.count(b'event=ROLE_SELECT ')==1 and b'event=TRAINING_PHASE' in after
                assert b' phase=battle ' not in after and b'action=purchase' not in after
                (output/'普通房交互.log').write_bytes(after)
            report['退出请求']=bool(post_message(hwnd,0x0010,0,0))
            end=time.monotonic()+18
            while window['pid'] in job._members() and time.monotonic()<end:
                for dialog in windows_for(window['pid']):
                    if dialog['class']=='#32770' and dialog['owner']==hwnd:
                        dialog['controls']=children_of(dialog['hwnd'],window['pid']);button=exit_confirmation(dialog)
                        if button and '原生确认' not in report:
                            report['原生确认']=bool(post_message(button['hwnd'],0x00F5,0,0))
                time.sleep(.2)
            report['渲染进程已自然退出']=window['pid'] not in job._members()
            job.graceful_close();persist()
        report['已关闭本次进程']=job.active_process_count==0
        persist()
    print(json.dumps({k:v for k,v in report.items() if k not in ('点击','原图','窗口')},ensure_ascii=False),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('package',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args();audit(args.package.resolve(strict=True),args.output.resolve())
