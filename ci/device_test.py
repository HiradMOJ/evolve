"""Emulator test.

1. Installs the published APK, then the new release APK: full screen and keyboard checks.
2. Installs a debuggable build of the same code, taps through it and reads the page state.
"""
import json, os, re, subprocess, sys, time, urllib.request
import websocket

PKG = 'com.hiradmoj.evolve'
OUT = 'screens'
os.makedirs(OUT, exist_ok=True)
report = []
failed = []


def adb(*args, binary=False):
    r = subprocess.run(['adb', *args], capture_output=True, timeout=180)
    return r.stdout if binary else (r.stdout + r.stderr).decode('utf-8', 'replace')


def note(text):
    report.append(text)
    print(text, flush=True)
    with open(f'{OUT}/report.txt', 'w') as f:
        f.write('\n'.join(report) + '\n')


def check(ok, text):
    note(('PASS ' if ok else 'FAIL ') + text)
    if not ok:
        failed.append(text)
    return ok


def shot(name, settle=4):
    time.sleep(settle)
    with open(f'{OUT}/{name}.png', 'wb') as f:
        f.write(adb('exec-out', 'screencap', '-p', binary=True))


def start(wait=10):
    adb('shell', 'am', 'start', '-n', f'{PKG}/.MainActivity')
    time.sleep(wait)


def foreground():
    out = adb('shell', 'dumpsys', 'activity', 'activities')
    lines = [l for l in out.splitlines() if 'ResumedActivity' in l]
    return lines[0] if lines else ''


def keyboard_shown():
    return 'mInputShown=true' in adb('shell', 'dumpsys', 'input_method')


class Page:
    """Talks to the WebView of the debuggable build."""

    def __init__(self):
        url, problem, pid = None, 'app is not running', ''
        for _ in range(30):
            pid = adb('shell', 'pidof', PKG).strip()
            if pid:
                adb('forward', 'tcp:9222', f'localabstract:webview_devtools_remote_{pid.split()[0]}')
                try:
                    with urllib.request.urlopen('http://127.0.0.1:9222/json', timeout=10) as reply:
                        pages = json.load(reply)
                    url = next((p.get('webSocketDebuggerUrl') for p in pages if 'appassets' in p.get('url', '')), None)
                    problem = f'pages: {pages}'
                except Exception as error:
                    problem = repr(error)
            if url:
                break
            time.sleep(3)
        if not url:
            sockets = [l.split()[-1] for l in adb('shell', 'cat', '/proc/net/unix').splitlines() if 'devtools' in l]
            check(False, f'cannot read the page. pid={pid} sockets={sockets} {problem}')
            raise SystemExit(1)
        self.ws = websocket.create_connection(url, timeout=60, suppress_origin=True)
        self.n = 0

    def js(self, expression):
        try:
            return self.evaluate(expression)
        except websocket.WebSocketTimeoutException:
            # A software emulator can stall for a long time. Say so, reconnect once and ask again.
            note('NOTE the emulator did not answer for 60s, reconnecting')
            self.__init__()
            return self.evaluate(expression)

    def evaluate(self, expression):
        self.n += 1
        self.ws.send(json.dumps({'id': self.n, 'method': 'Runtime.evaluate',
                                 'params': {'expression': expression, 'returnByValue': True, 'awaitPromise': True}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get('id') == self.n:
                return msg['result']['result'].get('value')

    def wait(self, expression, timeout=40):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.js(f'!!({expression})'):
                return True
            time.sleep(0.5)
        return False

    def tap(self, selector):
        """A real touch on the screen at the middle of the element."""
        if not self.wait(f"document.querySelector('{selector}')"):
            return check(False, f'element {selector} is missing')
        self.js(f"document.querySelector('{selector}').scrollIntoView({{block:'nearest'}})")
        time.sleep(1.5)
        x, y = self.js(f"(()=>{{const r=document.querySelector('{selector}').getBoundingClientRect();"
                       "return [(r.x+r.width/2)*devicePixelRatio,(r.y+r.height/2)*devicePixelRatio]})()")
        adb('shell', 'input', 'tap', str(int(x)), str(int(y)))
        time.sleep(1)
        return True


def type_text(page, selector, text):
    page.tap(selector)
    time.sleep(2)
    up = keyboard_shown()
    adb('shell', 'input', 'text', text)
    time.sleep(2)
    visible = page.js(f"(()=>{{const r=document.querySelector('{selector}').getBoundingClientRect();"
                      "return r.top>=0&&r.bottom<=innerHeight})()")
    return up, visible


def close_keyboard():
    if keyboard_shown():
        adb('shell', 'input', 'keyevent', 'KEYCODE_BACK')
        time.sleep(2)


def crashed(kind, error, trace):
    # Record whether the emulator is still there, so the workflow knows if a second run makes sense.
    state = adb('get-state').strip()
    note('NOTE test stopped: ' + repr(error)[:200])
    if state != 'device':
        note(f"NOTE device 'emulator-5554' not found ({state[:100]})")
    sys.__excepthook__(kind, error, trace)


sys.excepthook = crashed
adb('shell', 'settings', 'put', 'secure', 'immersive_mode_confirmations', 'confirmed')
# A slow emulator shows "Pixel Launcher isn't responding" on top of the app and swallows every tap.
# Crashes of our own app are still caught: they are read from logcat.
adb('shell', 'settings', 'put', 'global', 'hide_error_dialogs', '1')
adb('shell', 'am', 'broadcast', '-a', 'android.intent.action.CLOSE_SYSTEM_DIALOGS')
adb('logcat', '-c')
logfile = open(f'{OUT}/logcat.txt', 'w')
logger = subprocess.Popen(['adb', 'logcat', '-s', 'chromium', 'AndroidRuntime', 'ActivityManager',
                           'ActivityTaskManager', 'libc', 'DEBUG'], stdout=logfile)

# --- part 1: the file people download ---
check('Success' in adb('install', 'previous.apk'), 'install the published version')
start()
update = adb('install', '-r', 'evolve.apk')
if 'INSTALL_FAILED_UPDATE_INCOMPATIBLE' in update:
    # Only reachable for v1.1: the build job fails on any other key mismatch.
    note('NOTE published version uses a different key, uninstalling first')
    adb('uninstall', PKG)
    update = adb('install', 'evolve.apk')
check('Success' in update, 'install the new release')
time.sleep(15)
# The file people install: several cold starts, and it has to stay on screen every time.
def open_release():
    adb('shell', 'am', 'force-stop', PKG)
    note(' '.join(adb('shell', 'am', 'start', '-W', '-n', f'{PKG}/.MainActivity').split()))
    time.sleep(20)


for attempt in range(1, 6):
    open_release()
    info = adb('shell', 'dumpsys', 'activity', 'exit-info', PKG)
    latest = next((b for b in info.split('ApplicationExitInfo')[1:] if f'process={PKG} ' in b), '')
    if PKG not in foreground() and 'DEPENDENCY DIED' in latest and 'com.google.android.gms' in latest:
        # Android closes apps when Google Play services restarts, which a fresh emulator does.
        note('NOTE Android closed the app because Google Play services restarted; starting again')
        open_release()
    if not check(PKG in foreground() and adb('shell', 'pidof', PKG).strip() != '',
                 f'release app is still on screen after start {attempt}'):
        note('foreground: ' + foreground().strip())
        note(adb('shell', 'dumpsys', 'activity', 'exit-info', PKG)[:2500])
    shot(f'01-release-start-{attempt}', 1)
size = re.findall(r'(\d+)x(\d+)', adb('shell', 'wm', 'size'))[-1]
note(f'screen {size[0]}x{size[1]}')
for _ in range(5):
    adb('shell', 'uiautomator', 'dump', '/sdcard/ui.xml')
    web = re.findall(r'class="android.webkit.WebView"[^>]*?bounds="([^"]+)"', adb('shell', 'cat', '/sdcard/ui.xml'))
    if web:
        break
    time.sleep(3)
check(bool(web) and web[0] == f'[0,0][{size[0]},{size[1]}]', f'release app covers the whole screen {web[:1]}')
adb('uninstall', PKG)

# --- part 2: same code, debuggable ---
check('Success' in adb('install', 'test-build.apk'), 'install the test build')
# Android 13+ would show its permission dialog on the first mission and cover the page for the tap-driven test below.
adb('shell', 'pm', 'grant', PKG, 'android.permission.POST_NOTIFICATIONS')
start(20)
page = Page()
check(page.wait("document.querySelector('.langs')"), 'language screen loads')
check(page.js('innerHeight*devicePixelRatio') >= int(size[1]) - 3, 'page is as tall as the screen')
page.tap('.langs [data-v=fa]')
if not check(page.wait("S.lang==='fa'&&document.querySelector('#on')"), 'Persian selected by touch'):
    # Nothing after this can work, so stop here instead of timing out on every step.
    note(adb('shell', 'dumpsys', 'window', 'windows').split('mCurrentFocus')[-1][:200])
    shot('02-onboarding', 1)
    sys.exit(1)
check(page.js("document.fonts.check('16px Estedad','سلام')"), 'Persian font loaded')
shot('02-onboarding')
up, visible = type_text(page, '#on', 'User')
check(up, 'keyboard opens')
check(visible, 'name field stays above the keyboard')
shot('03-keyboard', 2)
close_keyboard()

page.tap('#pp + span')
time.sleep(5)
check(PKG not in foreground(), 'photo picker opens')
shot('04-photo-picker', 1)
def try_pick():
    """Choose a real picture in the system picker. Informational: pickers differ between Android builds."""
    import zlib, struct
    def chunk(k, b):
        return struct.pack('>I', len(b)) + k + b + struct.pack('>I', zlib.crc32(k + b) & 0xffffffff)
    rows = b''.join(b'\x00' + bytes([200, 60, 60] * 64) for _ in range(64))
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 64, 64, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b'')
    open('pick.png', 'wb').write(png)
    adb('push', 'pick.png', '/sdcard/Pictures/evolve_pick.png')
    adb('shell', 'am', 'broadcast', '-a', 'android.intent.action.MEDIA_SCANNER_SCAN_FILE', '-d', 'file:///sdcard/Pictures/evolve_pick.png')
    time.sleep(4)
    adb('shell', 'uiautomator', 'dump', '/sdcard/p.xml')
    xml = adb('shell', 'cat', '/sdcard/p.xml')
    hits = re.findall(r'(?:content-desc="(?:Photo|Image)[^"]*"|resource-id="[^"]*(?:thumbnail|icon_thumb)[^"]*")[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', xml)
    if not hits:
        return False
    x1, y1, x2, y2 = map(int, hits[0])
    adb('shell', 'input', 'tap', str((x1 + x2) // 2), str((y1 + y2) // 2))
    time.sleep(5)
    return PKG in foreground() and page.wait("document.querySelector('#crop img')", 20)

try:
    picked = try_pick()
except Exception as e:
    picked = False
    note(f'picker attempt error: {e!r}')
if picked:
    check(True, 'a picture chosen in the system picker reaches the cropper')
    page.tap('#crop [data-x=no]')
    page.wait("!document.querySelector('#crop')")
else:
    note('could not choose a picture in this emulator picker; the cropper itself is tested below')
    adb('shell', 'input', 'keyevent', 'KEYCODE_BACK')
    time.sleep(4)
check(PKG in foreground(), 'back from the photo picker returns to the app')
# The picker itself has no photos on an emulator, so hand the cropper one directly.
page.js("(()=>{const c=document.createElement('canvas');c.width=900;c.height=600;const g=c.getContext('2d');"
        "g.fillStyle='#c33';g.fillRect(0,0,900,600);g.fillStyle='#3c6';g.fillRect(550,100,220,220);"
        "c.toBlob(b=>cropPhoto(b).then(v=>{window.cropped=v}))})()")
check(page.wait("document.querySelector('#crop img')"), 'cropper opens')
shot('05-crop')
before = page.js("document.querySelector('#crop img').style.transform")
adb('shell', 'input', 'swipe', '700', '1100', '350', '1100', '600')
time.sleep(3)
check(page.js("document.querySelector('#crop img').style.transform") != before, 'photo can be dragged with a finger')
page.tap('#crop [data-x=yes]')
check(page.wait("window.cropped&&!document.querySelector('#crop')"), 'cropper confirms')

page.js("document.querySelector('#ag').click()")
page.tap('#of .btn')
check(page.wait("S.name==='User'&&document.querySelector('.hero')"), 'home opens')
check(page.wait("document.querySelector('#tut')"), 'first-run guide opens')
shot('06a-guide', 2)
page.tap('#tut .skip')
check(page.wait('S.tut===1&&!document.querySelector("#tut")'), 'guide can be skipped')
shot('06-home')
page.tap('.hero .plus')
page.tap('.sheet [data-v=sport]')
check(page.wait("document.querySelector('#ap')&&document.querySelector('#ap').value"), 'a place is suggested')
up, visible = type_text(page, '#at', 'walk')
check(up and visible, 'mission name stays above the keyboard')
shot('07-add-keyboard', 2)
close_keyboard()
page.js("document.querySelector('#am').value=1")
t0 = time.time()
page.tap('#af .btn')
check(page.wait('S.missions.length===1'), 'mission saved by touch')
note(f'save took {time.time() - t0:.1f}s on the emulator, including the tap')
shot('08-saved')
adb('shell', 'input', 'keyevent', 'KEYCODE_BACK')
check(page.wait('!layerOpen()'), 'back closes the sheet')
check(PKG in foreground(), 'back keeps the app open')
page.tap('.ms .ck')
check(page.wait("S.active&&document.querySelector('#fin')"), 'mission starts')
check(page.js("document.querySelector('#fin').disabled"), 'finish is locked while time runs')
shot('09-focus')
page.tap('#pz')
check(page.wait('S.active&&!S.active.start'), 'pause works')
left = page.js("document.querySelector('#clock').textContent")
shot('10-paused')
adb('shell', 'am', 'force-stop', PKG)
start(15)
page = Page()
check(page.wait("document.querySelector('#clock')"), 'paused mission is back after closing the app')
check(page.js("document.querySelector('#clock').textContent") == left, f'paused time did not move ({left})')
page.tap('#pz')
check(page.wait("!document.querySelector('#fin').disabled", 120), 'finish unlocks when the time is done')
shot('11-time-done', 2)
page.tap('#fin')
check(page.wait('S.xp>0&&!S.active'), 'mission finished and XP given')
shot('12-passed')
page.tap('[data-a=go]')
for tab in ('missions', 'stats', 'profile', 'home'):
    page.tap(f'nav [data-v={tab}]')
    check(page.wait(f"tab==='{tab}'"), f'{tab} tab opens')
    shot(f'13-{tab}', 3)

# --- phone notifications and the mission-end alarm (app in the background) ---
adb('shell', 'pm', 'grant', PKG, 'android.permission.POST_NOTIFICATIONS')
check(page.js("EvolveNative.canNotify()") is True, 'notification permission granted')
page.js("window.__noplan=true;EvolveNative.reminders(JSON.stringify([{at:Date.now()+6000,title:'Einstein',text:'Come back',icon:''}]))")
adb('shell', 'input', 'keyevent', 'KEYCODE_HOME')
time.sleep(25)
dump = adb('shell', 'dumpsys', 'notification', '--noredact')
check(PKG in dump and 'reminders' in dump, 'reminder shows up as a phone notification')
shot('14-reminder', 1)
adb('shell', 'cmd', 'notification', 'cancel_all') if False else None
start(8)
page = Page()
check(page.wait("document.querySelector('.hero')"), 'app is back after the reminder')
page.js("S.missions.push({id:'al1',cat:'sport',title:'alarm test',min:1,place:'',repeat:true,done:[]});save();render()")
page.tap('.ck[data-v=al1]')
check(page.wait("S.active&&S.active.id==='al1'"), 'alarm mission starts')
adb('shell', 'input', 'keyevent', 'KEYCODE_HOME')
time.sleep(80)
dump = adb('shell', 'dumpsys', 'notification', '--noredact')
check(PKG in dump and 'mission_alarm' in dump, 'mission-end alarm shows up while the app is in the background')
shot('15-alarm', 1)
start(8)

logger.terminate()
logfile.close()
log = open(f'{OUT}/logcat.txt', errors='replace').read()
errors = [l for l in log.splitlines()
          if ('CONSOLE' in l and re.search(r'Error|Uncaught', l)) or f'Process: {PKG}' in l]
check(not errors, 'no app crash and no script error')
for line in errors[:20]:
    note(line)
sys.exit(1 if failed else 0)
