"""Install the published APK, update it with the new one and click through it on an emulator."""
import os, re, subprocess, sys, time
import xml.etree.ElementTree as ET

PKG = 'com.hiradmoj.evolve'
OUT = 'screens'
os.makedirs(OUT, exist_ok=True)
report = []
failed = []


def adb(*args, binary=False):
    r = subprocess.run(['adb', *args], capture_output=True, timeout=120)
    return r.stdout if binary else (r.stdout + r.stderr).decode('utf-8', 'replace')


def check(ok, text):
    report.append(('PASS ' if ok else 'FAIL ') + text)
    print(report[-1], flush=True)
    if not ok:
        failed.append(text)


def shot(name):
    time.sleep(1)
    with open(f'{OUT}/{name}.png', 'wb') as f:
        f.write(adb('exec-out', 'screencap', '-p', binary=True))


def nodes():
    for _ in range(4):
        adb('shell', 'uiautomator', 'dump', '/sdcard/ui.xml')
        xml = adb('shell', 'cat', '/sdcard/ui.xml')
        try:
            found = list(ET.fromstring(xml[xml.index('<?xml'):]).iter('node'))
            if found:
                return found
        except (ValueError, ET.ParseError):
            pass
        time.sleep(2)
    return []


def centre(node):
    x1, y1, x2, y2 = map(int, re.findall(r'\d+', node.get('bounds')))
    return (x1 + x2) // 2, (y1 + y2) // 2


def find(pattern=None, cls=None):
    for n in nodes():
        label = (n.get('text') or '') + ' ' + (n.get('content-desc') or '')
        if (pattern is None or re.search(pattern, label)) and (cls is None or cls in n.get('class', '')):
            return n
    return None


def tap(pattern=None, cls=None, wait=3):
    n = None
    for _ in range(5):
        n = find(pattern, cls)
        if n is not None:
            break
        time.sleep(3)
    if n is None:
        check(False, f'could not find {pattern or cls} on screen')
        return False
    x, y = centre(n)
    adb('shell', 'input', 'tap', str(x), str(y))
    time.sleep(wait)
    return True


def start():
    adb('shell', 'am', 'start', '-n', f'{PKG}/.MainActivity')
    time.sleep(9)


def keyboard_shown():
    return 'mInputShown=true' in adb('shell', 'dumpsys', 'input_method')


adb('shell', 'settings', 'put', 'secure', 'immersive_mode_confirmations', 'confirmed')
check('Success' in adb('install', 'previous.apk'), 'install the published version')
start()
shot('00-old-version')
adb('shell', 'am', 'force-stop', PKG)
update = adb('install', '-r', 'evolve.apk')
if 'INSTALL_FAILED_UPDATE_INCOMPATIBLE' in update:
    # Only reachable for v1.1: the build job fails on any other key mismatch.
    report.append('NOTE published version uses a different key, uninstalling first')
    adb('uninstall', PKG)
    update = adb('install', 'evolve.apk')
check('Success' in update, 'install the new version')
adb('logcat', '-c')
# Stream the log to a file from the start, so it survives even if the emulator stops answering.
logfile = open(f'{OUT}/logcat.txt', 'w')
logger = subprocess.Popen(['adb', 'logcat', '-s', 'chromium', 'AndroidRuntime', 'ActivityManager'], stdout=logfile)
start()
shot('01-language')

size = adb('shell', 'wm', 'size')
window = adb('shell', 'dumpsys', 'window', 'windows')
bars = adb('shell', 'dumpsys', 'window')
report.append(size.strip())
web = find(cls='WebView')
check(web is not None, 'web view is on screen')
if web is not None:
    w, h = map(int, re.findall(r'(\d+)x(\d+)', size)[-1])
    x1, y1, x2, y2 = map(int, re.findall(r'\d+', web.get('bounds')))
    report.append(f'web view bounds {web.get("bounds")} screen {w}x{h}')
    check((x1, y1, x2, y2) == (0, 0, w, h), 'app covers the whole screen')

# The emulator draws in software; with system animations off the app uses its reduced-motion mode.
for scale in ('animator_duration_scale', 'transition_animation_scale', 'window_animation_scale'):
    adb('shell', 'settings', 'put', 'global', scale, '0')
adb('shell', 'am', 'force-stop', PKG)
start()
tap(r'^English')
shot('02-onboarding')
if tap(cls='EditText'):
    check(keyboard_shown(), 'keyboard opens')
    adb('shell', 'input', 'text', 'User')
    time.sleep(1)
    shot('03-keyboard')
    adb('shell', 'input', 'keyevent', 'KEYCODE_BACK')
    time.sleep(2)
tap(r'Start playing', wait=4)
shot('04-home')
if tap(r'New mission'):
    shot('05-pick')
    if tap(r'Workout'):
        shot('06-add')
        if tap(cls='EditText'):
            adb('shell', 'input', 'text', 'walk')
            time.sleep(1)
            shot('07-add-keyboard')
            adb('shell', 'input', 'keyevent', 'KEYCODE_BACK')
            time.sleep(2)
        adb('shell', 'input', 'swipe', '540', '1900', '540', '700', '300')
        time.sleep(2)
        tap(r'^Save')
        shot('08-saved')
        adb('shell', 'input', 'keyevent', 'KEYCODE_BACK')
        time.sleep(2)
        shot('09-after-back')
        check(PKG in adb('shell', 'dumpsys', 'activity', 'activities').split('ResumedActivity')[-1].split('\n')[0],
              'back closes the sheet and stays in the app')
if tap(r'^(○ )?Start mission$', wait=3):
    shot('10-focus')
    finish = find(r'I did it')
    check(finish is not None and finish.get('enabled') == 'false', 'finish is locked while time runs')
    tap(r'Pause')
    shot('11-paused')
    check(find(r'Resume') is not None, 'pause switches to resume')
    adb('shell', 'am', 'force-stop', PKG)
    start()
    shot('12-after-restart')
    check(find(r'Resume') is not None, 'paused mission survives closing the app')

time.sleep(2)
logger.terminate()
logfile.close()
log = open(f'{OUT}/logcat.txt', errors='replace').read()
errors = [l for l in log.splitlines()
          if ('CONSOLE' in l and re.search(r'Error|Uncaught', l)) or ('FATAL EXCEPTION' in l)]
check(not errors, 'no crash and no script error')
report.extend(errors[:30])
with open(f'{OUT}/report.txt', 'w') as f:
    f.write('\n'.join(report) + '\n')
sys.exit(1 if failed else 0)
