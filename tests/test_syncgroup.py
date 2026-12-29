"""
<summary>
Simulate the sync-group state machine against fake Kodi boxes.
</summary>
"""
import json
import sys
import time
import types

import os

ADDON_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'service.jellyfin.dualplay')

xbmc = types.ModuleType('xbmc')
xbmc.LOGINFO = 1; xbmc.LOGWARNING = 2; xbmc.LOGERROR = 3; xbmc.LOGDEBUG = 0
xbmc.log = lambda *a, **k: None
xbmc.getInfoLabel = lambda k: 'KodiBox'
xbmc.executeJSONRPC = lambda s: '{}'


class Monitor(object):
    """
    <summary>
    Stand-in for xbmc.Monitor: never aborts and waits for at most 10 ms.
    </summary>
    """
    def waitForAbort(self, t=0):
        """
        <summary>
        Sleep briefly and report no abort.
        </summary>
        <param name="t">Requested seconds; capped at 0.01.</param>
        <returns>False.</returns>
        """
        time.sleep(min(t, 0.01))
        return False

    def abortRequested(self):
        """
        <summary>
        Never.
        </summary>
        <returns>False.</returns>
        """
        return False


xbmc.Monitor = Monitor
xbmc.Player = object

SETTINGS = {
    'enabled': True, 'role': 2, 'start_timeout': 3, 'lead_ms': 0,
    'drift_check': False, 'drift_interval': 120, 'drift_tolerance': 5,
    'stop_action': 0, 'notify': True, 'peer_port': 8080,
    'peer_user': '', 'peer_pass': '', 'peer_host': '', 'peer_list': '',
    'device_name': 'Lounge',
    'dev1_name': 'Bedroom', 'dev1_host': '123.123.123.60',
    'dev2_name': 'Kitchen', 'dev2_host': '123.123.123.70:8090',
}
for n in range(3, 11):
    SETTINGS['dev%d_name' % n] = ''
    SETTINGS['dev%d_host' % n] = ''

xbmcaddon = types.ModuleType('xbmcaddon')


class Addon(object):
    """
    <summary>
    Stand-in for xbmcaddon.Addon reading from the SETTINGS dict.
    </summary>
    """
    def __init__(self, *a):
        """
        <summary>
        Accept and ignore the add-on id.
        </summary>
        <param name="a">Ignored.</param>
        """
        pass

    def getAddonInfo(self, k):
        """
        <summary>
        The add-on folder, whatever the key.
        </summary>
        <param name="k">Ignored.</param>
        <returns>ADDON_DIR.</returns>
        """
        return ADDON_DIR

    def getSettingBool(self, k):
        """
        <summary>
        The setting as a bool.
        </summary>
        <param name="k">Setting id.</param>
        <returns>bool(SETTINGS[k]).</returns>
        """
        return bool(SETTINGS[k])

    def getSettingInt(self, k):
        """
        <summary>
        The setting as an int.
        </summary>
        <param name="k">Setting id.</param>
        <returns>int(SETTINGS[k]).</returns>
        """
        return int(SETTINGS[k])

    def getSettingString(self, k):
        """
        <summary>
        The setting as a string.
        </summary>
        <param name="k">Setting id.</param>
        <returns>str(SETTINGS[k]).</returns>
        """
        return str(SETTINGS[k])


xbmcaddon.Addon = Addon
xbmcgui = types.ModuleType('xbmcgui')
xbmcgui.NOTIFICATION_INFO = 0
NOTES = []


class Dialog(object):
    """
    <summary>
    Stand-in for xbmcgui.Dialog that collects notification text in NOTES.
    </summary>
    """
    def notification(self, title, msg, *a, **k):
        """
        <summary>
        Record the message.
        </summary>
        <param name="title">Ignored.</param>
        <param name="msg">Appended to NOTES.</param>
        <param name="a">Ignored.</param>
        <param name="k">Ignored.</param>
        """
        NOTES.append(msg)


xbmcgui.Dialog = Dialog
WINDOW_PROPS = {}


class Window(object):
    """
    <summary>
    Stand-in for xbmcgui.Window reading and writing properties in WINDOW_PROPS.
    </summary>
    """
    def __init__(self, *a):
        """
        <summary>
        Accept and ignore the window id.
        </summary>
        <param name="a">Ignored.</param>
        """
        pass

    def getProperty(self, k):
        """
        <summary>
        The property, or empty.
        </summary>
        <param name="k">Property name.</param>
        <returns>A string.</returns>
        """
        return WINDOW_PROPS.get(k, '')

    def setProperty(self, k, v):
        """
        <summary>
        Store the property.
        </summary>
        <param name="k">Property name.</param>
        <param name="v">Its value.</param>
        """
        WINDOW_PROPS[k] = v

    def clearProperty(self, k):
        """
        <summary>
        Remove the property.
        </summary>
        <param name="k">Property name.</param>
        """
        WINDOW_PROPS.pop(k, None)


xbmcgui.Window = Window
xbmcvfs = types.ModuleType('xbmcvfs')
xbmcvfs.translatePath = lambda p: p
for name, mod in [('xbmc', xbmc), ('xbmcaddon', xbmcaddon),
                  ('xbmcgui', xbmcgui), ('xbmcvfs', xbmcvfs)]:
    sys.modules[name] = mod

sys.path.insert(0, ADDON_DIR + '/resources/lib')
sys.path.insert(0, ADDON_DIR)
import service                      # noqa: E402
from dualplay import PeerError, normalize_path  # noqa: E402

PASS = []


def ok(msg):
    """
    <summary>
    Record and print one passed check.
    </summary>
    <param name="msg">What passed.</param>
    """
    PASS.append(msg)
    print('  ok  %s' % msg)


class FakeBox(object):
    """
    <summary>
    A remote Kodi box: records what was done to it.
    </summary>
    """

    def __init__(self, host, name=''):
        """
        <summary>
        Start idle and reachable.
        </summary>
        <param name="host">Address used as the label when unnamed.</param>
        <param name="name">Device name.</param>
        """
        self.host, self.port, self.name = host, 8080, name
        self.calls = []
        self.playing = None      # dict(path, time, speed)
        self.down = False
        self.delay = 0.0         # seconds a call to a down box blocks before failing,
                                 # standing in for the connect timeout

    @property
    def configured(self):
        """
        <summary>
        Always configured.
        </summary>
        <returns>True.</returns>
        """
        return True

    @property
    def label(self):
        """
        <summary>
        The name, or the host when unnamed.
        </summary>
        <returns>A string.</returns>
        """
        return self.name or self.host

    def _rec(self, what):
        """
        <summary>
        Record one call.
        </summary>
        <param name="what">The call text.</param>
        <exception cref="PeerError">When the box is marked down, after the delay.</exception>
        """
        if self.down:
            if self.delay:
                time.sleep(self.delay)
            raise PeerError('unreachable')
        self.calls.append(what)

    def ping(self, timeout=None):
        """
        <summary>
        Record a ping; the dead box probe calls this.
        </summary>
        <param name="timeout">Ignored.</param>
        <exception cref="PeerError">When the box is marked down.</exception>
        """
        self._rec('ping')

    def invite_state(self, timeout=3):
        """
        <summary>
        What the box has published about an invitation; set protocol and invite to script an answer.
        </summary>
        <param name="timeout">Ignored.</param>
        <returns>A tuple of the protocol version and the invite property; both blank by default, which is a box from before invitations.</returns>
        <exception cref="PeerError">When the box is marked down.</exception>
        """
        if self.down:
            raise PeerError('unreachable')
        return getattr(self, 'protocol', ''), getattr(self, 'invite', '')

    def session_state(self, timeout=None):
        """
        <summary>
        Which session the box says it is in; set protocol and session to script one.
        </summary>
        <param name="timeout">Ignored.</param>
        <returns>A tuple of the protocol version and the session path; both blank by default, which is a box from before sessions were published.</returns>
        <exception cref="PeerError">When the box is marked down.</exception>
        """
        if self.down:
            raise PeerError('unreachable')
        return getattr(self, 'protocol', ''), getattr(self, 'session', '')

    def notify_cmd(self, action, data=None):
        """
        <summary>
        Record 'announce:<action>', with the JSON data appended when given.
        </summary>
        <param name="action">The announced command.</param>
        <param name="data">Optional dict.</param>
        """
        self._rec('announce:%s%s' % (action, ':' + json.dumps(data) if data else ''))

    def stop(self):
        """
        <summary>
        Record a stop and go idle.
        </summary>
        """
        self._rec('stop')
        self.playing = None

    def open_file(self, path):
        """
        <summary>
        Record an open and start playing the path from zero at speed 1 with a 5400 s length.
        </summary>
        <param name="path">What was opened.</param>
        """
        self._rec('open')
        self.playing = {'path': path, 'time': 0.0, 'total': 5400.0, 'speed': 1}

    def set_playing(self, v):
        """
        <summary>
        Record play or pause and set the speed to match.
        </summary>
        <param name="v">True to play.</param>
        """
        self._rec('play' if v else 'pause')
        if self.playing:
            self.playing['speed'] = 1 if v else 0

    def seek(self, t):
        """
        <summary>
        Record the seek and move the position.
        </summary>
        <param name="t">Seconds.</param>
        """
        self._rec('seek:%.1f' % t)
        if self.playing:
            self.playing['time'] = t

    def position(self):
        """
        <summary>
        A copy of the playing state.
        </summary>
        <returns>The dict, or None when idle.</returns>
        <exception cref="PeerError">When the box is marked down.</exception>
        """
        if self.down:
            raise PeerError('unreachable')
        return dict(self.playing, total=self.playing['total']) if self.playing else None

    def now_playing(self, timeout=3):
        """
        <summary>
        The same as position; the timeout is ignored.
        </summary>
        <param name="timeout">Ignored.</param>
        <returns>The dict, or None when idle.</returns>
        <exception cref="PeerError">When the box is marked down.</exception>
        """
        if self.down:
            raise PeerError('unreachable')
        return dict(self.playing) if self.playing else None

    def acts(self):
        """
        <summary>
        The recorded calls without the announcements.
        </summary>
        <returns>A list of strings.</returns>
        """
        return [c for c in self.calls if not c.startswith('announce')]


class FakePlayer(object):
    """
    <summary>
    Stand-in for the xbmc.Player handed to the controller, fixed at 900 s in.
    </summary>
    """
    def __init__(self, playing=True):
        """
        <summary>
        Set whether the player is playing.
        </summary>
        <param name="playing">Reported by isPlaying and isPlayingVideo.</param>
        """
        self.playing = playing
        self.t = 900.0

    def isPlaying(self):
        """
        <summary>
        Whether playing.
        </summary>
        <returns>The playing flag.</returns>
        """
        return self.playing

    def isPlayingVideo(self):
        """
        <summary>
        Whether playing; everything here counts as video.
        </summary>
        <returns>The playing flag.</returns>
        """
        return self.playing

    def isPlayingAudio(self):
        """
        <summary>
        Never audio.
        </summary>
        <returns>False.</returns>
        """
        return False

    def getTime(self):
        """
        <summary>
        The fixed position.
        </summary>
        <returns>900.0.</returns>
        """
        return self.t


def fresh(stop_action=0):
    """
    <summary>
    A new Controller with the two fake boxes as its peers, NOTES cleared.
    </summary>
    <param name="stop_action">The stop_action setting to apply first.</param>
    <returns>A tuple of the controller, the Bedroom box and the Kitchen box.</returns>
    """
    del NOTES[:]
    SETTINGS['stop_action'] = stop_action
    ctl = service.Controller()
    bed, kit = FakeBox('123.123.123.60', 'Bedroom'), FakeBox('123.123.123.70', 'Kitchen')
    ctl.peers = [bed, kit]
    return ctl, bed, kit


print('\n== settings: 10 device slots ==')
ctl, bed, kit = fresh()
assert ctl.me == 'Lounge', ctl.me
peers = service.group_from_settings()
assert [(p.label, p.host, p.port) for p in peers] == [
    ('Bedroom', '123.123.123.60', 8080), ('Kitchen', '123.123.123.70', 8090)], peers
ok('named slots parsed, per-slot :port honoured, blanks skipped')
SETTINGS['dev5_host'] = '123.123.123.80'
assert len(service.group_from_settings()) == 3
SETTINGS['dev5_host'] = ''
ok('a gap in the slots does not truncate the list')

print('\n== host starts, others follow ==')
ctl, bed, kit = fresh()
service.resolve_playable_path = lambda: 'plugin://plugin.video.jellyfin/?mode=play&id=abc'
local = []
service.local_set_playing = lambda v: local.append(v)
ctl.on_start(FakePlayer())
for b in (bed, kit):
    assert b.acts() == ['stop', 'open', 'pause', 'seek:900.0', 'play'], b.acts()
assert local == [False, True]
assert ctl.session_host and ctl.active_path
ok('host opens+syncs every member, holds itself, then releases')

print('\n== video screensaver clip is not hosted ==')
ctl, bed, kit = fresh()
ctl.on_peer_cmd('open')             # a pending group open must survive
WINDOW_PROPS['VideoScreensaverRunning'] = 'true'
ctl.on_start(FakePlayer())
WINDOW_PROPS.clear()
assert bed.calls == [] and kit.calls == [], (bed.calls, kit.calls)
assert ctl.active_path is None and not ctl.session_host
assert 'open' in ctl.expect, ctl.expect
ok('screensaver flag set -> no stop/open sent, pending open not consumed')
assert normalize_path('/storage/.kodi/addons/screensaver.dreadnought/clips/a.mp4') == ''
assert normalize_path('C:\\Kodi\\addons\\screensaver.dreadnought\\clips\\a.mp4') == ''
assert normalize_path('smb://nas/films/a.mkv') == 'smb://nas/films/a.mkv'
ok('normalize_path drops clips from a screensaver add-on folder, keeps films')

print('\n== a member does NOT start its own session ==')
ctl2, b2, k2 = fresh()
ctl2.on_peer_cmd('open')            # host announced the open
ctl2.on_start(FakePlayer())
assert b2.calls == [] and k2.calls == [], (b2.calls, k2.calls)
assert ctl2.active_path and not ctl2.session_host
ok('announced open -> follows, drives nobody, no loop')

print('\n== pause from the host echoes to all ==')
ctl, bed, kit = fresh()
ctl.active_path = 'plugin://x'
ctl.on_pause(FakePlayer())
assert bed.acts() == ['pause'] and kit.acts() == ['pause']
ok('host pause -> all members pause')

print('\n== pause from a NON-host echoes to all ==')
ctl, bed, kit = fresh()
ctl.active_path, ctl.session_host = 'plugin://x', False
ctl.on_pause(FakePlayer())
assert bed.acts() == ['pause'] and kit.acts() == ['pause']
ok('non-host pause -> all members pause (status irrelevant)')

print('\n== echoed pause is not re-echoed ==')
ctl, bed, kit = fresh()
ctl.active_path = 'plugin://x'
ctl.on_peer_cmd('pause')
ctl.on_pause(FakePlayer())
assert bed.calls == [] and kit.calls == []
ok('mirrored pause suppressed, no infinite echo')

print('\n== resume from any device restarts the group ==')
ctl, bed, kit = fresh()
ctl.active_path, ctl.session_host = 'plugin://x', False
bed.playing = {'path': 'plugin://x', 'time': 100.0, 'total': 5400.0, 'speed': 0}
kit.playing = dict(bed.playing)
ctl.on_resume(FakePlayer())
for b in (bed, kit):
    assert b.acts()[0].startswith('seek:900.2'), b.acts()
    assert b.acts()[1] == 'play', b.acts()
ok('non-host resume -> all seek to that device and play')

print('\n== stop/leave: others pause and are told who left ==')
ctl, bed, kit = fresh()
ctl.active_path = 'plugin://x'
ctl.on_stop()
for b in (bed, kit):
    assert b.acts() == ['pause'], b.acts()
    assert any(c.startswith('announce:left') and 'Lounge' in c for c in b.calls), b.calls
assert ctl.active_path is None
ok('stop -> all pause + "left" announcement carrying this device name')

print('\n== receiving a "left" announcement notifies the user ==')
ctl, bed, kit = fresh()
mon = service.DualMonitor(ctl)
mon.onNotification(service.ADDON_ID, 'Other.left', json.dumps({'name': 'Bedroom'}))
assert any('Bedroom left the sync group' in n for n in NOTES), NOTES
ok('"Bedroom left the sync group" shown')
SETTINGS['notify'] = False
del NOTES[:]
mon.onNotification(service.ADDON_ID, 'Other.left', json.dumps({'name': 'Attic'}))
assert any('Attic left' in n for n in NOTES), NOTES
SETTINGS['notify'] = True
ok('departure notice shown even with popups switched off')

print('\n== natural end is not a departure ==')
ctl, bed, kit = fresh()
ctl.active_path = 'plugin://x'
ctl.on_stop(ended=True)
assert bed.calls == [] and kit.calls == []
ok('end of film -> others left alone to finish')

print('\n== late join: box comes online mid-film ==')
ctl, bed, kit = fresh()
opened = []
service.local_open = lambda p: opened.append(p)
POS = {'n': 0}


def local_position():
    """
    <summary>
    Stand-in for dualplay.local_position: None on the first poll, then a playing position, so the join loop has to wait once.
    </summary>
    <returns>None, then a dict of time, total and speed.</returns>
    """
    POS['n'] += 1
    return {'time': 0.0, 'total': 5400.0, 'speed': 1} if POS['n'] > 1 else None


service.local_position = local_position
seeks = []
service.local_seek = lambda t: seeks.append(t)
del local[:]
bed.playing = {'path': 'http://srv:8096/Videos/'
                       'a1b2c3d4e5f60718293a4b5c6d7e8f90/stream?static=true',
               'time': 1234.5, 'total': 5400.0, 'speed': 1}
ctl.try_join(FakePlayer(playing=False))
assert opened == ['plugin://plugin.video.jellyfin/?mode=play'
                  '&id=a1b2c3d4e5f60718293a4b5c6d7e8f90'], opened
assert seeks and abs(seeks[0] - 1234.8) < 0.01, seeks
assert local == [True]
assert ctl.active_path and not ctl.session_host
assert any('Joined Bedroom' in n for n in NOTES), NOTES
assert any(c.startswith('announce:joined') for c in bed.calls), bed.calls
ok('joins the running box, converts stream URL to plugin://, resumes in place')

print('\n== a paused group is joined paused at the same point ==')
ctl, bed, kit = fresh()
service.local_open = lambda p: opened.append(p)
del opened[:]
del seeks[:]
del local[:]
bed.playing = {'path': 'plugin://x', 'time': 50.0, 'total': 5400.0, 'speed': 0}
ctl.try_join(FakePlayer(playing=False))
assert opened == ['plugin://x'], opened
assert seeks and abs(seeks[0] - 50.0) < 0.01, seeks
assert local == [False], local
assert ctl.active_path == 'plugin://x' and not ctl.session_host
assert any('Joined Bedroom (paused)' in n for n in NOTES), NOTES
ok('everyone-paused session joined at the paused position and left paused (no auto-unpause)')

print('\n== a paused film this box stopped is not rejoined ==')
ctl, bed, kit = fresh()
del opened[:]
ctl.active_path = 'plugin://x'
ctl.on_stop()                       # the user stopped here: the others pause
assert ctl.left_path == 'plugin://x'
bed.playing = {'path': 'plugin://x', 'time': 50.0, 'total': 5400.0, 'speed': 0}
ctl.try_join(FakePlayer(playing=False))
assert opened == [], opened
bed.playing['speed'] = 1            # someone pressed play there: rejoin
ctl.try_join(FakePlayer(playing=False))
assert opened == ['plugin://x'], opened
ok('walked out of a film: not pulled back while it sits paused, rejoins once it plays')

print('\n== already playing locally: no join ==')
ctl, bed, kit = fresh()
del opened[:]
bed.playing = {'path': 'plugin://x', 'time': 50.0, 'total': 5400.0, 'speed': 1}
ctl.try_join(FakePlayer(playing=True))
assert opened == []
ok('busy box does not hijack itself')

print('\n== override: a member already playing something else is taken over ==')
ctl, bed, kit = fresh()
ABC = 'plugin://plugin.video.jellyfin/?mode=play&id=abc'
service.resolve_playable_path = lambda: ABC
bed.playing = {'path': 'plugin://other', 'time': 700.0, 'total': 5400.0, 'speed': 1}
kit.playing = {'path': 'plugin://other', 'time': 700.0, 'total': 5400.0, 'speed': 0}
del local[:]
ctl.on_start(FakePlayer())
for b in (bed, kit):
    assert b.acts() == ['stop', 'open', 'pause', 'seek:900.0', 'play'], b.acts()
    assert b.playing['path'] == ABC, b.playing
    assert ('announce:open:' + json.dumps({'path': ABC})) in b.calls, b.calls
ok('playing or paused members are stopped and reopened on the new item; the open announcement names it')

print('\n== a repeat start event does not restart the session ==')
del bed.calls[:]
del kit.calls[:]
del local[:]
ctl.on_start(FakePlayer())          # Kodi raises onAVStarted again (audio track switch)
assert bed.calls == [] and kit.calls == [] and local == [], (bed.calls, kit.calls, local)
assert ctl.session_host and ctl.active_path == ABC
ok('host: second onAVStarted for the same item ignored, no stop and reopen storm')
ctl, bed, kit = fresh()
ctl.on_peer_cmd('open', {'path': ABC})
ctl.on_start(FakePlayer())
assert not ctl.session_host and ctl.active_path == ABC
ctl.on_start(FakePlayer())
assert bed.calls == [] and kit.calls == [], (bed.calls, kit.calls)
assert not ctl.session_host
ok('member: second onAVStarted for the same item ignored, does not turn host')

print('\n== an announced open for a different item does not capture the user\'s start ==')
ctl, bed, kit = fresh()
ctl.on_peer_cmd('open', {'path': 'plugin://plugin.video.jellyfin/?mode=play&id=zzz'})
ctl.on_start(FakePlayer())          # the user started ...id=abc here
for b in (bed, kit):
    assert b.acts() == ['stop', 'open', 'pause', 'seek:900.0', 'play'], b.acts()
assert ctl.session_host and 'open' not in ctl.expect and ctl.expect_path is None
ok('stale or mismatched open announcement: this box hosts what the user started')
ctl, bed, kit = fresh()
HEX = 'a1b2c3d4e5f60718293a4b5c6d7e8f90'
ctl.on_peer_cmd('open', {'path': 'http://srv:8096/Videos/%s/stream?static=true' % HEX.upper()})
service.resolve_playable_path = lambda: 'plugin://plugin.video.jellyfin/?mode=play&id=%s&dbid=7' % HEX
ctl.on_start(FakePlayer())
assert bed.calls == [] and kit.calls == [] and not ctl.session_host, (bed.calls, kit.calls)
assert ctl.active_path == 'plugin://plugin.video.jellyfin/?mode=play&id=%s' % HEX
ok('announced stream URL and the local library path for the same item match: follows')
service.resolve_playable_path = lambda: ABC

print('\n== Jellyfin plugin paths are rebuilt from the item id ==')
assert normalize_path('plugin://plugin.video.jellyfin/?mode=play'
                      '&id=A1B2C3D4-E5F6-0718-293A-4B5C6D7E8F90&dbid=12&server=s1') == \
    'plugin://plugin.video.jellyfin/?mode=play&id=' + HEX
assert normalize_path('plugin://plugin.video.jellyfin/?mode=playlist&id=' + HEX) == \
    'plugin://plugin.video.jellyfin/?mode=playlist&id=' + HEX
assert normalize_path(ABC) == ABC
ok('dbid and server dropped and the id canonicalised; playlist URLs and unknown ids left alone')

print('\n== dead box: skipped, others still served ==')
ctl, bed, kit = fresh()
ctl.active_path = 'plugin://x'
bed.down = True
ctl.on_pause(FakePlayer())
assert kit.acts() == ['pause']
assert ctl.dead.get(service.peer_key(bed), 0) > time.time()
assert any('Bedroom unreachable' in n for n in NOTES), NOTES
bed.down = False
del kit.calls[:]
ctl.on_pause(FakePlayer())
assert bed.calls == [] and kit.acts() == ['pause']
ok('one dead device does not stall or break the rest')

print('\n== leader/follower mode untouched ==')
SETTINGS['role'] = 0
SETTINGS['peer_host'] = '123.123.123.50'
ctl, bed, kit = fresh(stop_action=1)
assert not ctl.is_group
ctl.peers = [bed]
ctl.active_path = 'plugin://x'
ctl.on_stop()
assert bed.acts() == ['pause'], bed.acts()
assert not any(c.startswith('announce') for c in bed.calls), bed.calls
ok('leader mode still honours stop-action and sends no announcements')
SETTINGS['role'] = 2

print('\n== a dead box never sits on the command path ==')
ctl, bed, kit = fresh()
ctl.active_path = 'plugin://x'
attic = FakeBox('123.123.123.90', 'Attic')
attic.down, attic.delay = True, 0.3
ctl.peers = [attic, bed, kit]
attic_key = service.peer_key(attic)
stamps = []
bed_rec = bed._rec
bed._rec = lambda what: (stamps.append(time.time()), bed_rec(what))
t0 = time.time()
ctl.on_pause(FakePlayer())
assert bed.acts() == ['pause'] and kit.acts() == ['pause'], (bed.acts(), kit.acts())
assert stamps[0] - t0 < 0.15, 'Bedroom waited %.2fs behind the dead Attic' % (stamps[0] - t0)
assert attic_key in ctl.dead and any('Attic unreachable' in n for n in NOTES), NOTES
ok('commands go out in parallel: the live boxes are served while the dead one times out')
ctl.dead[attic_key] = time.time() - 1          # the back off has lapsed
del stamps[:]
del bed.calls[:]
t0 = time.time()
ctl.on_pause(FakePlayer())
assert bed.acts() == ['pause'] and stamps[0] - t0 < 0.15, stamps
assert attic.calls == [] and attic_key in ctl.dead
ok('a lapsed back off does not put the dead box back on the command path')
ctl.probe_dead(block=True)
assert attic_key in ctl.dead and ctl.dead[attic_key] > time.time()
ok('probe: a box that fails the ping stays dead for another back off')
attic.down = False
ctl.dead[attic_key] = time.time() - 1
ctl.probe_dead(block=True)
assert attic_key not in ctl.dead and attic.calls == ['ping'], (ctl.dead, attic.calls)
del attic.calls[:]
del bed.calls[:]
ctl.on_pause(FakePlayer())
assert attic.acts() == ['pause'] and bed.acts() == ['pause']
ok('probe: a box that answers is re-admitted and served again')
ctl.dead[attic_key] = time.time() + 30
ctl.probe_dead(block=True)
assert attic_key in ctl.dead
ok('probe: a box inside its back off is left alone')
ctl, bed, kit = fresh()
attic = FakeBox('123.123.123.90', 'Attic')
attic.down, attic.delay = True, 0.3
ctl.peers = [attic, bed, kit]
del local[:]
ctl.on_start(FakePlayer())
for b in (bed, kit):
    assert b.acts() == ['stop', 'open', 'pause', 'seek:900.0', 'play'], b.acts()
assert attic.calls == [] and local == [False, True]
assert any('Playing on 3 screens' in n for n in NOTES), NOTES
ok('handshake with a dead slot: the live boxes start, the dead one is skipped, no "N of M" for it')

print('\n== the join\'s own open announcement is cleared afterwards ==')
ctl, bed, kit = fresh()
del opened[:]
del bed.calls[:]


def open_and_fire(path):
    """
    <summary>
    Stand-in for dualplay.local_open that also raises this box's own onAVStarted the way Kodi would, while try_join still holds suspend.
    </summary>
    <param name="path">What was opened; recorded in opened.</param>
    """
    opened.append(path)
    ctl.on_start(FakePlayer(playing=True))


service.local_open = open_and_fire
bed.playing = {'path': 'plugin://x', 'time': 50.0, 'total': 5400.0, 'speed': 1}
ctl.try_join(FakePlayer(playing=False))
assert ctl.active_path == 'plugin://x' and not ctl.session_host
assert 'open' not in ctl.expect and ctl.expect_path is None, ctl.expect
ok('after a join: no stale open announcement is left behind')
ctl.on_stop()                       # the user stops here ...
del bed.calls[:]
del kit.calls[:]
service.resolve_playable_path = lambda: 'plugin://x'
ctl.on_start(FakePlayer())          # ... and restarts the same film within 90 s
assert ctl.session_host and ctl.active_path == 'plugin://x'
for b in (bed, kit):
    assert b.acts() == ['stop', 'open', 'pause', 'seek:900.0', 'play'], b.acts()
ok('restarting the same film after a join hosts it instead of playing alone')
service.resolve_playable_path = lambda: ABC
service.local_open = lambda p: opened.append(p)

print('\n== an announcement covers one event only ==')
ctl, bed, kit = fresh()
ctl.active_path = 'plugin://x'
ctl.on_peer_cmd('pause')
ctl.on_pause(FakePlayer())          # the mirrored pause lands
assert bed.calls == [] and 'pause' not in ctl.expect
ctl.on_resume(FakePlayer())         # the user presses play here ...
del bed.calls[:]
del kit.calls[:]
ctl.on_pause(FakePlayer())          # ... and pause again within 3 s
assert bed.acts() == ['pause'] and kit.acts() == ['pause'], (bed.acts(), kit.acts())
ok('a user pause right after a mirrored one is propagated, the announcement was used up')
ctl.expect['play'] = time.time() - 1
assert not ctl._expected('play') and 'play' not in ctl.expect
ok('an expired announcement is discarded, not left to match later')

print('\n== player events are queued and drained in order, off the callback ==')
ctl, bed, kit = fresh()
ctl.active_path = 'plugin://x'
bed_rec = bed._rec
bed._rec = lambda what: (time.sleep(0.05), bed_rec(what))
dp = service.DualPlayer(ctl)
t0 = time.time()
dp.onPlayBackPaused()
dp.onPlayBackResumed()
dp.onPlayBackSeek(0, 0)
dp.onPlayBackStopped()
returned = time.time() - t0
ctl.queue.join()
assert returned < 0.05, 'callbacks blocked for %.2fs' % returned
assert bed.acts() == ['pause', 'seek:0.2', 'play', 'seek:0.0', 'pause'], bed.acts()
assert any(c.startswith('announce:left') for c in bed.calls)
ok('four callbacks returned at once; the worker ran them in order')
ctl, bed, kit = fresh()
ctl.active_path = 'plugin://x'
ctl.ignore_until = time.time() - 0.5
ctl.on_pause(FakePlayer(), at=time.time() - 1.0)   # delivered inside the echo window, handled late
assert bed.calls == []
ctl.on_pause(FakePlayer())
assert bed.acts() == ['pause']
ok('an event is judged by when Kodi delivered it, not when the worker got to it')

print('\n== exiting with a session open sends the departure ==')
ctl, bed, kit = fresh()
ctl.active_path = 'plugin://x'
ctl.on_exit()
for b in (bed, kit):
    assert b.acts() == ['pause'], b.acts()
    assert any(c.startswith('announce:left') and 'Lounge' in c for c in b.calls), b.calls
    assert b.timeout == service.EXIT_TIMEOUT
assert ctl.active_path is None
ok('group: exit pauses the others and says who left, with the short timeout')
ctl, bed, kit = fresh()
ctl.active_path = 'plugin://x'
ctl.post(ctl.on_stop, False)        # Kodi's own OnStop still queued at the abort
ctl.on_exit()
assert bed.acts() == ['pause'], bed.acts()
assert sum(1 for c in bed.calls if c.startswith('announce:left')) == 1, bed.calls
ok('exit: a queued stop event runs once and the departure is not doubled')
SETTINGS['role'] = 0
SETTINGS['peer_host'] = '123.123.123.50'
ctl, bed, kit = fresh(stop_action=0)
ctl.peers = [bed]
ctl.active_path = 'plugin://x'
ctl.on_exit()
assert bed.acts() == ['stop'], bed.acts()
ctl, bed, kit = fresh(stop_action=1)
ctl.peers = [bed]
ctl.active_path = 'plugin://x'
ctl.on_exit()
assert bed.acts() == ['pause'], bed.acts()
SETTINGS['role'] = 2
ok('leader: exit applies the stop action')
ctl, bed, kit = fresh()
ctl.on_exit()
assert bed.calls == [] and kit.calls == []
ok('exit with nothing open sends nothing')

print('\n== the main loop survives a failing drift check or join ==')
ctl, bed, kit = fresh()
ctl.drift_check, ctl.drift_interval, ctl.last_drift = True, 0, 0


def boom(player):
    """
    <summary>
    Stand-in for check_drift or try_join that always raises.
    </summary>
    <param name="player">Ignored.</param>
    <exception cref="RuntimeError">Always.</exception>
    """
    raise RuntimeError('boom')


ctl.check_drift = boom
ctl.tick(FakePlayer())
ok('tick carries on after a drift check exception')
ctl.try_join, ctl.last_join = boom, 0
ctl.tick(FakePlayer())
ok('tick carries on after a join exception')

print('\n== the dead map is keyed by address and survives a slot edit ==')
ctl, bed, kit = fresh()
bed_key = service.peer_key(bed)
assert bed_key == '123.123.123.60:8080', bed_key
ctl.dead[bed_key] = time.time() + 30
ctl.dead['123.123.123.99:8080'] = time.time() + 30     # a slot that is being removed
ctl.reload_settings()
assert bed_key in ctl.dead and '123.123.123.99:8080' not in ctl.dead, ctl.dead
assert [service.peer_key(p) for p in ctl._snapshot_peers()] == \
    ['123.123.123.60:8080', '123.123.123.70:8090']
ok('settings reload keeps the back off of a box still configured, drops a removed slot')

print('\n%d checks passed' % len(PASS))
