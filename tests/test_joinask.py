"""
<summary>
Checks for the "Ask before joining" feature against fake Kodi boxes.
</summary>
<remarks>
Run with python3 tests/test_joinask.py from the project folder. Every check runs even when
an earlier one fails; the exit code is 1 when any check failed.
</remarks>
"""
import json
import os
import sys
import threading
import time
import traceback
import types

ADDON_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'service.jellyfin.dualplay')

xbmc = types.ModuleType('xbmc')
xbmc.LOGINFO = 1
xbmc.LOGWARNING = 2
xbmc.LOGERROR = 3
xbmc.LOGDEBUG = 0
xbmc.log = lambda *a, **k: None
xbmc.getInfoLabel = lambda k: 'KodiBox'
xbmc.executeJSONRPC = lambda s: '{}'
BUILTINS = []


def executebuiltin(command, wait=False):
    """
    <summary>
    Record a builtin and, as Kodi would, close any open yes/no dialog when asked to.
    </summary>
    <param name="command">Builtin text.</param>
    <param name="wait">Ignored.</param>
    """
    BUILTINS.append(command)
    if command.replace(' ', '').lower().startswith('dialog.close(yesnodialog'):
        for closed in list(Popup.open):
            closed.set()


xbmc.executebuiltin = executebuiltin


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

BASE_SETTINGS = {
    'enabled': True, 'role': 2, 'start_timeout': 3, 'lead_ms': 0,
    'drift_check': False, 'drift_interval': 120, 'drift_tolerance': 5,
    'stop_action': 0, 'notify': True, 'peer_port': 8080,
    'peer_user': '', 'peer_pass': '', 'peer_host': '', 'peer_list': '',
    'device_name': 'Lounge',
    'dev1_name': 'Bedroom', 'dev1_host': '123.123.123.60',
    'dev2_name': 'Kitchen', 'dev2_host': '123.123.123.70:8090',
}
for n in range(3, 11):
    BASE_SETTINGS['dev%d_name' % n] = ''
    BASE_SETTINGS['dev%d_host' % n] = ''
SETTINGS = dict(BASE_SETTINGS)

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
        <exception cref="KeyError">When the setting is missing.</exception>
        """
        return bool(SETTINGS[k])

    def getSettingInt(self, k):
        """
        <summary>
        The setting as an int.
        </summary>
        <param name="k">Setting id.</param>
        <returns>int(SETTINGS[k]).</returns>
        <exception cref="KeyError">When the setting is missing.</exception>
        """
        return int(SETTINGS[k])

    def getSettingString(self, k):
        """
        <summary>
        The setting as a string.
        </summary>
        <param name="k">Setting id.</param>
        <returns>str(SETTINGS[k]).</returns>
        <exception cref="KeyError">When the setting is missing.</exception>
        """
        return str(SETTINGS[k])


xbmcaddon.Addon = Addon
xbmcgui = types.ModuleType('xbmcgui')
xbmcgui.NOTIFICATION_INFO = 0
NOTES = []


class Popup(object):
    """
    <summary>
    Script and record for the fake yes/no dialog.
    </summary>
    <remarks>
    mode is 'join', 'notnow', 'timeout' (answers False after 0.6 s, to be used with a one
    second timeout), 'hold' (stays open until release is set or Dialog.Close is run, at most
    3 s) or 'raise'. A held dialog closed by Dialog.Close answers closed_result.
    </remarks>
    """
    mode = 'notnow'
    calls = []
    release = threading.Event()
    hold_result = True
    closed_result = False
    open = []                 # one Event per held dialog that is still up


class Dialog(object):
    """
    <summary>
    Stand-in for xbmcgui.Dialog: collects notifications and answers yesno from Popup.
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

    def yesno(self, heading, message, *a, **k):
        """
        <summary>
        Record the dialog and answer it as Popup.mode says.
        </summary>
        <param name="heading">Dialog heading.</param>
        <param name="message">Dialog text.</param>
        <param name="a">Further positional arguments, recorded.</param>
        <param name="k">Keyword arguments, recorded.</param>
        <returns>True for Join, False for Not now or the timer.</returns>
        <exception cref="RuntimeError">When the mode is 'raise'.</exception>
        """
        mode = Popup.mode
        closed = threading.Event()
        if mode == 'hold':
            Popup.open.append(closed)
        Popup.calls.append((heading, message, a, k))
        if mode == 'raise':
            raise RuntimeError('no dialog')
        if mode == 'timeout':
            time.sleep(0.6)
            return False
        if mode == 'hold':
            release = Popup.release
            end = time.time() + 3
            while time.time() < end and not closed.is_set() and not release.is_set():
                time.sleep(0.01)
            if closed in Popup.open:
                Popup.open.remove(closed)
            return Popup.closed_result if closed.is_set() else Popup.hold_result
        return mode == 'join'


xbmcgui.Dialog = Dialog
WINDOW_PROPS = {}


class Window(object):
    """
    <summary>
    Stand-in for xbmcgui.Window over the WINDOW_PROPS dict.
    </summary>
    """
    def __init__(self, *a):
        """
        <summary>
        Accept and ignore the window id.
        </summary>
        <param name="a">Ignored.</param>
        """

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
import dualplay                     # noqa: E402
from dualplay import PeerError      # noqa: E402

FILM = 'plugin://x'
OTHER = 'plugin://y'
OPENED = []
LOCAL = []
SEEKS = []

service.resolve_playable_path = lambda: FILM
service.local_open = lambda p: OPENED.append(p)
service.local_set_playing = lambda v: LOCAL.append(v)
service.local_seek = lambda t: SEEKS.append(t)
service.local_position = lambda: {'time': 900.0, 'total': 5400.0, 'speed': 1}


class FakeBox(object):
    """
    <summary>
    A remote Kodi box: records what was done to it and can answer invitations.
    </summary>
    """

    def __init__(self, host, name=''):
        """
        <summary>
        Start idle, reachable and on the older version (no invitation support).
        </summary>
        <param name="host">Address used as the label when unnamed.</param>
        <param name="name">Device name.</param>
        """
        self.host, self.port, self.name = host, 8080, name
        self.calls = []
        self.playing = None
        self.down = False
        self.answer = None        # None = older box; else 'yes', 'no' or 'asking'
        self.asking_polls = 0     # polls that report 'asking' before answer is given
        self.invited = None       # data dict of the last invite announcement
        self.invites = []         # data dicts of every invite announcement
        self.by_path = {}         # answer per invited path, overriding answer
        self.opened = []          # paths opened on this box
        self.listing = None       # invite property template with {id}, overriding answer
        self.session = ('', '')   # reply of session_state; blank protocol is an older box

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

    def _check(self):
        """
        <summary>
        Fail when the box is down.
        </summary>
        <exception cref="PeerError">When the box is marked down.</exception>
        """
        if self.down:
            raise PeerError('unreachable')

    def _rec(self, what):
        """
        <summary>
        Record one call.
        </summary>
        <param name="what">The call text.</param>
        <exception cref="PeerError">When the box is marked down.</exception>
        """
        self._check()
        self.calls.append(what)

    def ping(self, timeout=None):
        """
        <summary>
        Record a ping.
        </summary>
        <param name="timeout">Ignored.</param>
        """
        self._rec('ping')

    def invite_state(self, timeout=3):
        """
        <summary>
        Protocol and invite property, built from the captured invitation id.
        </summary>
        <param name="timeout">Ignored.</param>
        <returns>('', '') for an older box, else ('2', '&lt;id&gt;:&lt;answer&gt;').</returns>
        <exception cref="PeerError">When the box is marked down.</exception>
        """
        self._check()
        if self.listing is not None:
            if self.invited is None:
                return '2', ''
            if self.asking_polls > 0:
                self.asking_polls -= 1
                return '2', 'zzz:yes'
            return '2', self.listing.format(id=self.invited['id'])
        if self.answer is None:
            return '', ''
        if self.invited is None:
            return '2', ''
        answer = self.by_path.get(self.invited.get('path'), self.answer)
        if self.asking_polls > 0:
            self.asking_polls -= 1
            answer = 'asking'
        return '2', '%s:%s' % (self.invited['id'], answer)

    def session_state(self, timeout=None):
        """
        <summary>
        Protocol and session path of this box.
        </summary>
        <param name="timeout">Ignored.</param>
        <returns>The session tuple; ('', '') by default.</returns>
        <exception cref="PeerError">When the box is marked down.</exception>
        """
        self._check()
        return self.session

    def notify_cmd(self, action, data=None):
        """
        <summary>
        Record 'announce:&lt;action&gt;' and keep the data of an invitation.
        </summary>
        <param name="action">The announced command.</param>
        <param name="data">Optional dict.</param>
        """
        self._rec('announce:%s' % action)
        if action == 'invite':
            self.invited = dict(data or {})
            self.invites.append(self.invited)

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
        Record an open and start playing from zero.
        </summary>
        <param name="path">What was opened.</param>
        """
        self._rec('open')
        self.opened.append(path)
        self.playing = {'path': path, 'title': '', 'time': 0.0, 'total': 5400.0, 'speed': 1}

    def set_playing(self, v):
        """
        <summary>
        Record play or pause.
        </summary>
        <param name="v">True to play.</param>
        """
        self._rec('play' if v else 'pause')
        if self.playing:
            self.playing['speed'] = 1 if v else 0

    def seek(self, t):
        """
        <summary>
        Record a seek.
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
        self._check()
        return dict(self.playing) if self.playing else None

    def now_playing(self, timeout=3):
        """
        <summary>
        The same as position.
        </summary>
        <param name="timeout">Ignored.</param>
        <returns>The dict, or None when idle.</returns>
        <exception cref="PeerError">When the box is marked down.</exception>
        """
        return self.position()

    def acts(self):
        """
        <summary>
        The recorded calls without announcements and pings.
        </summary>
        <returns>A list of strings.</returns>
        """
        return [c for c in self.calls if not c.startswith('announce') and c != 'ping']


class FakePlayer(object):
    """
    <summary>
    Stand-in for the xbmc.Player handed to the controller, fixed at 900 s of 5400 s.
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
        return 900.0

    def getTotalTime(self):
        """
        <summary>
        The fixed length.
        </summary>
        <returns>5400.0.</returns>
        """
        return 5400.0


def fresh(**settings):
    """
    <summary>
    Reset every fake and return a new Controller with two fake boxes as peers.
    </summary>
    <param name="settings">Settings laid over the base dict, which has none of the new keys.</param>
    <returns>A tuple of the controller, the Bedroom box and the Kitchen box.</returns>
    """
    SETTINGS.clear()
    SETTINGS.update(BASE_SETTINGS)
    SETTINGS.update(settings)
    for seq in (NOTES, OPENED, LOCAL, SEEKS):
        del seq[:]
    WINDOW_PROPS.clear()
    Popup.calls = []
    Popup.mode = 'notnow'
    Popup.release = threading.Event()
    Popup.hold_result = True
    Popup.closed_result = False
    Popup.open = []
    del BUILTINS[:]
    ctl = service.Controller()
    bed = FakeBox('123.123.123.60', 'Bedroom')
    kit = FakeBox('123.123.123.70', 'Kitchen')
    ctl.peers = [bed, kit]
    return ctl, bed, kit


def running(time_=2040.0, total=6720.0, speed=1, path=FILM, title='Some Film'):
    """
    <summary>
    A now_playing dict for a fake box.
    </summary>
    <param name="time_">Position in seconds.</param>
    <param name="total">Length in seconds.</param>
    <param name="speed">0 when paused.</param>
    <param name="path">Item path.</param>
    <param name="title">Item title, may be empty.</param>
    <returns>The dict.</returns>
    """
    return {'path': path, 'title': title, 'time': time_, 'total': total, 'speed': speed}


def wait_for(cond, seconds=3.0):
    """
    <summary>
    Poll a condition.
    </summary>
    <param name="cond">Callable returning a truth value.</param>
    <param name="seconds">Longest wait.</param>
    <returns>True when the condition held in time.</returns>
    """
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return bool(cond())


def popup_done(ctl):
    """
    <summary>
    Wait for a popup to have been shown and closed, then let any follow up work finish.
    </summary>
    <param name="ctl">The controller.</param>
    """
    assert wait_for(lambda: Popup.calls), 'no popup was shown'
    assert wait_for(lambda: not ctl.asking), 'ctl.asking never went False'
    time.sleep(0.3)


def invite(ident='abc', path=FILM, at=0.0, total=5400.0, wait=None):
    """
    <summary>
    Invitation data as received from a host.
    </summary>
    <param name="ident">Invitation id.</param>
    <param name="path">Item path.</param>
    <param name="at">Position in seconds.</param>
    <param name="total">Length in seconds.</param>
    <param name="wait">Host start timeout; None leaves the key out.</param>
    <returns>The dict.</returns>
    """
    data = {'id': ident, 'path': path, 'name': 'Bedroom', 'title': 'Some Film',
            'time': at, 'total': total}
    if wait is not None:
        data['wait'] = wait
    return data


def message(lead, progress, seconds, joins, title='Some Film'):
    """
    <summary>
    The popup text the specification describes.
    </summary>
    <param name="lead">Lead line.</param>
    <param name="progress">Progress text.</param>
    <param name="seconds">Timeout in seconds.</param>
    <param name="joins">The unanswered default.</param>
    <param name="title">Title, or empty to leave the line out.</param>
    <returns>The lines joined with [CR].</returns>
    """
    lines = [lead]
    if title:
        lines.append('[B]%s[/B]' % title)
    lines.append('Progress so far: ' + progress)
    lines.append('Play it here too? With no answer in %d seconds this box %s.'
                 % (seconds, 'joins' if joins else 'does not join'))
    return '[CR]'.join(lines)


def prop(name):
    """
    <summary>
    A home window property.
    </summary>
    <param name="name">Property name.</param>
    <returns>The value, or empty.</returns>
    """
    return WINDOW_PROPS.get(name, '')


CHECKS = []


def check(title):
    """
    <summary>
    Register a function as one named check.
    </summary>
    <param name="title">The requirement checked.</param>
    <returns>A decorator.</returns>
    """
    def register(fn):
        """
        <summary>
        Add the function to CHECKS.
        </summary>
        <param name="fn">The check.</param>
        <returns>The function unchanged.</returns>
        """
        CHECKS.append((title, fn))
        return fn
    return register


@check('settings: missing keys fall back to False, 30, 2 and 10')
def t_settings_defaults():
    """
    <summary>
    Defaults of the four new settings.
    </summary>
    """
    ctl = fresh()[0]
    got = (ctl.join_ask, ctl.join_ask_timeout, ctl.join_default, ctl.join_default_percent)
    assert got == (False, 30, 2, 10), got


@check('settings: present keys are read into the controller')
def t_settings_read():
    """
    <summary>
    Values of the four new settings.
    </summary>
    """
    ctl = fresh(join_ask=True, join_ask_timeout=45, join_default=1, join_default_percent=25)[0]
    got = (ctl.join_ask, ctl.join_ask_timeout, ctl.join_default, ctl.join_default_percent)
    assert got == (True, 45, 1, 25), got
    SETTINGS.update(join_ask=False, join_default=0)
    ctl.reload_settings()
    assert (ctl.join_ask, ctl.join_default) == (False, 0), (ctl.join_ask, ctl.join_default)


@check('format_duration: under 1 min, minutes, whole hours, hours and minutes')
def t_format_duration():
    """
    <summary>
    Duration wording and its boundaries.
    </summary>
    """
    for seconds, want in [(0, 'under 1 min'), (59, 'under 1 min'), (60, '1 min'),
                          (2040, '34 min'), (3540, '59 min'), (3600, '1 h'),
                          (7200, '2 h'), (6720, '1 h 52 min')]:
        got = dualplay.format_duration(seconds)
        assert got == want, (seconds, got, want)


@check('progress_percent: whole percent rounded down, held to 0..100, 0 when total is 0')
def t_progress_percent():
    """
    <summary>
    Percentage and its boundaries.
    </summary>
    """
    for pos, total, want in [(0, 100, 0), (999, 1000, 99), (2040, 6720, 30), (100, 100, 100),
                             (150, 100, 100), (-5, 100, 0), (50, 0, 0), (0, 0, 0)]:
        got = dualplay.progress_percent(pos, total)
        assert got == want and isinstance(got, int), (pos, total, got, want)


@check('progress_text: position of total with percent, only the duration when total is 0')
def t_progress_text():
    """
    <summary>
    Progress wording.
    </summary>
    """
    got = dualplay.progress_text(2040, 6720)
    assert got == '34 min of 1 h 52 min (30%)', got
    got = dualplay.progress_text(2040, 0)
    assert got == '34 min', got


def _with_constants(present, fn):
    """
    <summary>
    Run fn with exactly the named yes/no button constants on xbmcgui.
    </summary>
    <param name="present">Dict of constant name to value.</param>
    <param name="fn">Callable without arguments.</param>
    """
    names = ('DLG_YESNO_YES_BTN', 'DLG_YESNO_NO_BTN')
    for key, value in present.items():
        setattr(xbmcgui, key, value)
    try:
        fn()
    finally:
        for key in names:
            if hasattr(xbmcgui, key):
                delattr(xbmcgui, key)


@check('ask_join: heading, labels and autoclose in milliseconds; no defaultbutton without both constants')
def t_ask_args():
    """
    <summary>
    Arguments handed to yesno without the button constants.
    </summary>
    """
    def run():
        """
        <summary>
        One call and its argument checks.
        </summary>
        """
        fresh()
        Popup.mode = 'join'
        assert dualplay.ask_join('hello', 30, False) is True
        heading, text, args, kw = Popup.calls[0]
        assert (heading, text, args) == ('Dual Play', 'hello', ()), (heading, text, args)
        assert kw == {'nolabel': 'Not now', 'yeslabel': 'Join', 'autoclose': 30000}, kw
    _with_constants({}, run)
    _with_constants({'DLG_YESNO_YES_BTN': 11}, run)
    _with_constants({'DLG_YESNO_NO_BTN': 10}, run)


@check('ask_join: defaultbutton follows default_join when both constants exist')
def t_ask_default_button():
    """
    <summary>
    The preselected button.
    </summary>
    """
    def run():
        """
        <summary>
        One call for each default.
        </summary>
        """
        fresh()
        Popup.mode = 'join'
        dualplay.ask_join('m', 30, True)
        dualplay.ask_join('m', 30, False)
        got = [c[3].get('defaultbutton') for c in Popup.calls]
        assert got == [11, 10], got
    _with_constants({'DLG_YESNO_YES_BTN': 11, 'DLG_YESNO_NO_BTN': 10}, run)


@check('ask_join: True from yesno is True whatever the default')
def t_ask_join_pressed():
    """
    <summary>
    Join pressed.
    </summary>
    """
    fresh()
    Popup.mode = 'join'
    assert dualplay.ask_join('m', 30, False) is True
    assert dualplay.ask_join('m', 30, True) is True


@check('ask_join: an early False is Not now, even when the default is to join')
def t_ask_not_now():
    """
    <summary>
    Not now pressed.
    </summary>
    """
    fresh()
    assert dualplay.ask_join('m', 30, True) is False
    assert dualplay.ask_join('m', 30, False) is False


@check('ask_join: False after the timeout returns default_join')
def t_ask_timer():
    """
    <summary>
    Closed by the timer, at seconds - 0.5 or later.
    </summary>
    """
    fresh()
    Popup.mode = 'timeout'
    assert dualplay.ask_join('m', 1, True) is True
    assert dualplay.ask_join('m', 1, False) is False
    Popup.mode = 'notnow'
    assert dualplay.ask_join('m', 0, True) is True


@check('ask_join: a failing dialog returns default_join')
def t_ask_raises():
    """
    <summary>
    yesno raises.
    </summary>
    """
    fresh()
    Popup.mode = 'raise'
    assert dualplay.ask_join('m', 30, True) is True
    assert dualplay.ask_join('m', 30, False) is False


@check('late join, join_ask off: joins at once with no popup')
def t_late_off():
    """
    <summary>
    Behaviour without the feature.
    </summary>
    """
    ctl, bed, _ = fresh()
    bed.playing = running()
    ctl.try_join(FakePlayer(playing=False))
    assert OPENED == [FILM] and ctl.active_path == FILM, (OPENED, ctl.active_path)
    assert Popup.calls == [], Popup.calls


@check('late join: popup is on its own thread and reads "is playing", title, progress, default')
def t_late_text():
    """
    <summary>
    Popup text for a running session.
    </summary>
    """
    ctl, bed, _ = fresh(join_ask=True)
    bed.playing = running()
    Popup.mode = 'hold'
    Popup.hold_result = False
    started = time.time()
    ctl.try_join(FakePlayer(playing=False))
    took = time.time() - started
    try:
        assert took < 1.5, 'try_join blocked for %.1fs' % took
        assert wait_for(lambda: Popup.calls), 'no popup was shown'
        want = message('Bedroom is playing', '34 min of 1 h 52 min (30%)', 30, False)
        assert Popup.calls[0][1] == want, Popup.calls[0][1]
        assert Popup.calls[0][3]['autoclose'] == 30000, Popup.calls[0][3]
        assert OPENED == [], OPENED
    finally:
        Popup.release.set()
        wait_for(lambda: not ctl.asking)


@check('late join: a paused session reads "is paused in"; no title line when unknown')
def t_late_text_paused():
    """
    <summary>
    Popup text for a paused session without a title.
    </summary>
    """
    ctl, bed, _ = fresh(join_ask=True, join_default=0, join_ask_timeout=20)
    bed.playing = running(speed=0, title='')
    ctl.try_join(FakePlayer(playing=False))
    popup_done(ctl)
    want = message('Bedroom is paused in', '34 min of 1 h 52 min (30%)', 20, True, title='')
    assert Popup.calls[0][1] == want, Popup.calls[0][1]


@check('late join: Join joins and the popup is shown only once')
def t_late_join():
    """
    <summary>
    Join pressed.
    </summary>
    """
    ctl, bed, _ = fresh(join_ask=True)
    bed.playing = running()
    Popup.mode = 'join'
    ctl.try_join(FakePlayer(playing=False))
    popup_done(ctl)
    assert wait_for(lambda: ctl.active_path == FILM), ctl.active_path
    time.sleep(0.3)
    assert OPENED == [FILM], OPENED
    assert len(Popup.calls) == 1, len(Popup.calls)


@check('late join: Not now does not join, records the path and does not ask again')
def t_late_not_now():
    """
    <summary>
    Declined session.
    </summary>
    """
    ctl, bed, _ = fresh(join_ask=True)
    bed.playing = running()
    ctl.try_join(FakePlayer(playing=False))
    popup_done(ctl)
    assert OPENED == [] and ctl.active_path is None, (OPENED, ctl.active_path)
    assert ctl.declined == {FILM}, ctl.declined
    ctl.try_join(FakePlayer(playing=False))
    ctl.try_join(FakePlayer(playing=False))
    time.sleep(0.3)
    assert len(Popup.calls) == 1 and OPENED == [], (len(Popup.calls), OPENED)


@check('late join: a different path asks again and joining it clears the declined set')
def t_late_other_path():
    """
    <summary>
    A new item after a refusal.
    </summary>
    """
    ctl, bed, _ = fresh(join_ask=True)
    bed.playing = running()
    ctl.try_join(FakePlayer(playing=False))
    popup_done(ctl)
    bed.playing = running(path=OTHER)
    Popup.mode = 'join'
    ctl.try_join(FakePlayer(playing=False))
    assert wait_for(lambda: len(Popup.calls) == 2), len(Popup.calls)
    assert wait_for(lambda: ctl.active_path == OTHER), ctl.active_path
    assert ctl.declined == set(), ctl.declined


@check('late join: try_join does nothing while a popup is open')
def t_late_busy():
    """
    <summary>
    One popup at a time.
    </summary>
    """
    ctl, bed, _ = fresh(join_ask=True)
    bed.playing = running()
    Popup.mode = 'hold'
    Popup.hold_result = False
    ctl.try_join(FakePlayer(playing=False))
    try:
        assert wait_for(lambda: Popup.calls), 'no popup was shown'
        assert ctl.asking, ctl.asking
        bed.playing = running(path=OTHER)
        ctl.try_join(FakePlayer(playing=False))
        time.sleep(0.2)
        assert len(Popup.calls) == 1 and OPENED == [], (len(Popup.calls), OPENED)
    finally:
        Popup.release.set()
        wait_for(lambda: not ctl.asking)


def _unanswered(default, percent, played):
    """
    <summary>
    Let a late join popup time out and report whether the box joined.
    </summary>
    <param name="default">join_default setting.</param>
    <param name="percent">join_default_percent setting.</param>
    <param name="played">Percentage of the running film.</param>
    <returns>True when the box opened the film.</returns>
    """
    ctl, bed, _ = fresh(join_ask=True, join_ask_timeout=1, join_default=default,
                        join_default_percent=percent)
    bed.playing = running(time_=played * 54.0, total=5400.0)
    Popup.mode = 'timeout'
    ctl.try_join(FakePlayer(playing=False))
    popup_done(ctl)
    text = Popup.calls[0][1]
    joined = wait_for(lambda: ctl.active_path == FILM, 0.5)
    want = 'this box joins.' if joined else 'this box does not join.'
    assert text.endswith(want), (joined, text)
    assert joined == bool(OPENED), (joined, OPENED)
    return joined


@check('unanswered, default 2 and 10 percent: joins at 5%, not at 50%')
def t_default_percent():
    """
    <summary>
    Join only early in the film.
    </summary>
    """
    assert _unanswered(2, 10, 5) is True
    assert _unanswered(2, 10, 50) is False


@check('unanswered, default 2: exactly the percentage is not "less than", so no join')
def t_default_boundary():
    """
    <summary>
    The boundary of the percentage rule.
    </summary>
    """
    assert _unanswered(2, 10, 10) is False
    assert _unanswered(2, 60, 50) is True


@check('unanswered, default 0 always joins and default 1 never joins')
def t_default_fixed():
    """
    <summary>
    The two fixed defaults.
    </summary>
    """
    assert _unanswered(0, 10, 90) is True
    assert _unanswered(1, 10, 1) is False


@check('invitation, join_ask off: yes straight away and no popup')
def t_invite_off():
    """
    <summary>
    Automatic acceptance.
    </summary>
    """
    ctl = fresh()[0]
    ctl.on_invite(invite())
    assert prop('DualPlay.Invite') == 'abc:yes', WINDOW_PROPS
    time.sleep(0.2)
    assert Popup.calls == [], Popup.calls


@check('invitation: asking at once, nothing set while open, popup text "is starting"; Join gives yes')
def t_invite_join():
    """
    <summary>
    Invitation accepted.
    </summary>
    """
    ctl = fresh(join_ask=True)[0]
    Popup.mode = 'hold'
    ctl.on_invite(invite())
    try:
        assert prop('DualPlay.Invite') == 'abc:asking', WINDOW_PROPS
        assert wait_for(lambda: Popup.calls), 'no popup was shown'
        assert ctl.declined == set() and ctl.active_path is None, (ctl.declined, ctl.active_path)
        assert not ctl.accepted_path, ctl.accepted_path
        want = message('Bedroom is starting',
                       dualplay.progress_text(0.0, 5400.0), 30, True)
        assert Popup.calls[0][1] == want, Popup.calls[0][1]
    finally:
        Popup.release.set()
    assert wait_for(lambda: prop('DualPlay.Invite') == 'abc:yes'), WINDOW_PROPS
    assert wait_for(lambda: not ctl.asking), ctl.asking


@check('invitation: Not now gives no, adds the path to declined, keeps the current session')
def t_invite_not_now():
    """
    <summary>
    Invitation refused while in another session.
    </summary>
    """
    for host in (True, False):
        ctl = fresh(join_ask=True)[0]
        ctl.active_path, ctl.session_host = OTHER, host
        ctl.on_invite(invite())
        popup_done(ctl)
        assert prop('DualPlay.Invite') == 'abc:no', WINDOW_PROPS
        assert ctl.declined == {FILM}, ctl.declined
        assert ctl.active_path == OTHER and ctl.session_host is host, \
            (ctl.active_path, ctl.session_host)


@check('invitation: unanswered follows the percentage default')
def t_invite_timeout():
    """
    <summary>
    Invitation left to the timer at 0% and at 50%.
    </summary>
    """
    for at, want in [(0.0, 'abc:yes'), (2700.0, 'abc:no')]:
        ctl = fresh(join_ask=True, join_ask_timeout=1)[0]
        Popup.mode = 'timeout'
        ctl.on_invite(invite(at=at))
        popup_done(ctl)
        assert prop('DualPlay.Invite') == want, (at, WINDOW_PROPS)


@check('invitation: None, empty or without an id does nothing')
def t_invite_bad():
    """
    <summary>
    Unusable invitation data.
    </summary>
    """
    ctl = fresh(join_ask=True)[0]
    data = invite()
    del data['id']
    for bad in (None, {}, data):
        ctl.on_invite(bad)
    time.sleep(0.2)
    assert Popup.calls == [] and not ctl.asking, (Popup.calls, ctl.asking)
    assert prop('DualPlay.Invite') == '' and prop('DualPlay.Session') == '', WINDOW_PROPS


@check('invitation: a second one replaces the open popup and the replaced answer is ignored')
def t_invite_replace():
    """
    <summary>
    Overlapping invitations; the closed popup even reports Join.
    </summary>
    """
    for stale, answer in [(True, True), (False, True), (True, False), (False, False)]:
        ctl = fresh(join_ask=True)[0]
        Popup.mode = 'hold'
        Popup.closed_result = stale
        Popup.hold_result = answer
        ctl.on_invite(invite())
        try:
            assert wait_for(lambda: Popup.calls), 'no popup was shown'
            second = invite(ident='def', path=OTHER)
            second['title'] = 'Second Film'
            ctl.on_invite(second)
            assert prop('DualPlay.Invite') == 'abc:no,def:asking', (stale, WINDOW_PROPS)
            assert 'Dialog.Close(yesnodialog,true)' in BUILTINS, BUILTINS
            assert wait_for(lambda: len(Popup.calls) == 2), (stale, len(Popup.calls))
            assert '[B]Second Film[/B]' in Popup.calls[1][1], Popup.calls[1][1]
            time.sleep(0.2)
            assert prop('DualPlay.Invite') == 'abc:no,def:asking', (stale, WINDOW_PROPS)
            assert ctl.declined == set() and ctl.accepted_path != FILM, \
                (stale, ctl.declined, ctl.accepted_path)
            assert ctl.asking, 'asking went False with the second popup open'
        finally:
            Popup.release.set()
        state = 'yes' if answer else 'no'
        assert wait_for(lambda: prop('DualPlay.Invite') == 'abc:no,def:' + state), \
            (stale, answer, WINDOW_PROPS)
        assert wait_for(lambda: not ctl.asking), ctl.asking
        if answer:
            assert ctl.accepted_path == OTHER and ctl.declined == set(), \
                (ctl.accepted_path, ctl.declined)
        else:
            assert ctl.declined == {OTHER} and not ctl.accepted_path, \
                (ctl.declined, ctl.accepted_path)


@check('invitation: it replaces an open late join popup, whose answer records nothing')
def t_invite_replaces_late():
    """
    <summary>
    An invitation arriving over a late join question.
    </summary>
    """
    for stale in (True, False):
        ctl, bed, _ = fresh(join_ask=True)
        bed.playing = running()
        Popup.mode = 'hold'
        Popup.closed_result = stale
        Popup.hold_result = False
        ctl.try_join(FakePlayer(playing=False))
        try:
            assert wait_for(lambda: Popup.calls), 'no popup was shown'
            ctl.on_invite(invite(ident='def', path=OTHER))
            assert prop('DualPlay.Invite') == 'def:asking', (stale, WINDOW_PROPS)
            assert 'Dialog.Close(yesnodialog,true)' in BUILTINS, BUILTINS
            assert wait_for(lambda: len(Popup.calls) == 2), (stale, len(Popup.calls))
            time.sleep(0.3)
            assert OPENED == [] and ctl.active_path is None, (stale, OPENED, ctl.active_path)
            assert ctl.declined == set() and ctl.accepted_path != FILM, \
                (stale, ctl.declined, ctl.accepted_path)
        finally:
            Popup.release.set()
        assert wait_for(lambda: prop('DualPlay.Invite') == 'def:no'), WINDOW_PROPS
        assert wait_for(lambda: not ctl.asking), ctl.asking
        assert ctl.declined == {OTHER} and OPENED == [], (ctl.declined, OPENED)


@check('late join: it never replaces an open invitation popup')
def t_late_never_replaces():
    """
    <summary>
    try_join while an invitation is being asked.
    </summary>
    """
    ctl, bed, _ = fresh(join_ask=True)
    bed.playing = running(path=OTHER)
    Popup.mode = 'hold'
    Popup.hold_result = False
    ctl.on_invite(invite())
    try:
        assert wait_for(lambda: Popup.calls), 'no popup was shown'
        ctl.try_join(FakePlayer(playing=False))
        time.sleep(0.2)
        assert len(Popup.calls) == 1 and BUILTINS == [] and OPENED == [], \
            (len(Popup.calls), BUILTINS, OPENED)
        assert prop('DualPlay.Invite') == 'abc:asking', WINDOW_PROPS
    finally:
        Popup.release.set()
        wait_for(lambda: not ctl.asking)


@check('invitation history: last four answers, oldest first; answering again moves to the end')
def t_invite_history():
    """
    <summary>
    The DualPlay.Invite list.
    </summary>
    """
    ctl = fresh()[0]
    for ident, want in [('abc', 'abc:yes'),
                        ('def', 'abc:yes,def:yes'),
                        ('abc', 'def:yes,abc:yes'),
                        ('ghi', 'def:yes,abc:yes,ghi:yes'),
                        ('jkl', 'def:yes,abc:yes,ghi:yes,jkl:yes'),
                        ('mno', 'abc:yes,ghi:yes,jkl:yes,mno:yes')]:
        ctl.on_invite(invite(ident=ident))
        assert prop('DualPlay.Invite') == want, (ident, prop('DualPlay.Invite'))


@check('invitation: a box that is not an armed group member answers yes with no popup')
def t_invite_unarmed():
    """
    <summary>
    No slots, no peers, role not 2, disabled or asking off.
    </summary>
    """
    for label, settings, empty_peers in [
            ('no peers', {'join_ask': True}, True),
            ('no slots', {'join_ask': True, 'dev1_host': '', 'dev2_host': ''}, True),
            ('role 0', {'join_ask': True, 'role': 0}, False),
            ('role 1', {'join_ask': True, 'role': 1}, False),
            ('disabled', {'join_ask': True, 'enabled': False}, False),
            ('asking off', {'join_ask': False}, False)]:
        ctl = fresh(**settings)[0]
        if empty_peers:
            ctl.peers = []
        ctl.on_invite(invite())
        assert prop('DualPlay.Invite') == 'abc:yes', (label, WINDOW_PROPS)
        time.sleep(0.1)
        assert Popup.calls == [], (label, Popup.calls)


@check('host: picks its own id out of the invite list; a list without it is still asking')
def t_host_list():
    """
    <summary>
    Peer replies holding several answers.
    </summary>
    """
    for listing, polls, settings, joins in [
            ('zzz:no,{id}:yes', 0, {}, True),
            ('{id}:no,zzz:yes', 0, {}, False),
            ('zzz:yes,yyy:no', 0, {'start_timeout': 1}, False),
            ('zzz:no,{id}:yes', 3, {}, True)]:
        ctl, bed, kit = fresh(**settings)
        bed.listing, bed.asking_polls, kit.answer = listing, polls, 'yes'
        ctl.on_start(FakePlayer())
        if joins:
            assert bed.acts()[:2] == ['stop', 'open'], (listing, bed.acts())
        else:
            assert 'stop' not in bed.acts() and 'open' not in bed.acts(), (listing, bed.acts())


@check('invitation: the Other.invite notification routes to on_invite')
def t_invite_notification():
    """
    <summary>
    Delivery through the monitor.
    </summary>
    """
    ctl = fresh()[0]
    service.DualMonitor(ctl).onNotification(
        'service.jellyfin.dualplay', 'Other.invite', json.dumps(invite()))
    assert wait_for(lambda: prop('DualPlay.Invite') == 'abc:yes'), WINDOW_PROPS


def _host(bed_answer, kit_answer, **settings):
    """
    <summary>
    Start a film on this box with both peers answering as given.
    </summary>
    <param name="bed_answer">Bedroom answer, or None for an older box.</param>
    <param name="kit_answer">Kitchen answer, or None for an older box.</param>
    <param name="settings">Extra settings.</param>
    <returns>A tuple of the controller, the Bedroom box and the Kitchen box.</returns>
    """
    ctl, bed, kit = fresh(**settings)
    bed.answer, kit.answer = bed_answer, kit_answer
    ctl.on_start(FakePlayer())
    return ctl, bed, kit


@check('host: invite with id, path, name, title, time, total, wait is announced before any stop or open')
def t_host_invite():
    """
    <summary>
    Content and order of the invitation.
    </summary>
    """
    _, bed, kit = _host('yes', 'yes')
    for box in (bed, kit):
        assert box.invited is not None, box.calls
        missing = {'id', 'path', 'name', 'title', 'time', 'total', 'wait'} - set(box.invited)
        assert not missing, (missing, box.invited)
        got = box.invited
        assert got['id'] and got['path'] == FILM and got['name'] == 'Lounge', got
        assert abs(got['time'] - 900.0) < 1 and abs(got['total'] - 5400.0) < 1, got
        assert got['wait'] == 3, got
        at = box.calls.index('announce:invite')
        for act in ('stop', 'open'):
            assert act in box.calls and at < box.calls.index(act), box.calls


@check('host: an older peer is stopped and opened as before')
def t_host_old():
    """
    <summary>
    No invitation support on either box.
    </summary>
    """
    _, bed, kit = _host(None, None)
    for box in (bed, kit):
        assert box.acts()[:2] == ['stop', 'open'], box.acts()


@check('host: yes is stopped and opened, no gets neither')
def t_host_mixed():
    """
    <summary>
    One box accepts and one refuses.
    </summary>
    """
    _, bed, kit = _host('no', 'yes')
    assert 'stop' not in bed.acts() and 'open' not in bed.acts(), bed.acts()
    assert kit.acts()[:2] == ['stop', 'open'], kit.acts()
    assert not any('No other device joined' in n for n in NOTES), NOTES


@check('host: a peer that answers yes during the wait is stopped and opened')
def t_host_slow_yes():
    """
    <summary>
    The answer arrives after some polls.
    </summary>
    """
    ctl, bed, kit = fresh()
    bed.answer, kit.answer = 'yes', 'yes'
    bed.asking_polls = 3
    ctl.on_start(FakePlayer())
    assert bed.acts()[:2] == ['stop', 'open'], bed.acts()


@check('host: a peer still asking when start_timeout ends gets neither stop nor open')
def t_host_asking():
    """
    <summary>
    Nobody answers in time.
    </summary>
    """
    _, bed, kit = _host('asking', 'yes', start_timeout=1)
    assert 'stop' not in bed.acts() and 'open' not in bed.acts(), bed.acts()
    assert kit.acts()[:2] == ['stop', 'open'], kit.acts()


@check('host: when every peer says no it notifies, resumes itself and stays session host')
def t_host_all_no():
    """
    <summary>
    Both boxes refuse.
    </summary>
    """
    ctl, bed, kit = _host('no', 'no')
    for box in (bed, kit):
        assert 'stop' not in box.acts() and 'open' not in box.acts(), box.acts()
    assert any('No other device joined' in n for n in NOTES), NOTES
    assert LOCAL and LOCAL[-1] is True, LOCAL
    assert ctl.active_path == FILM and ctl.session_host, (ctl.active_path, ctl.session_host)


@check('host: "every reachable peer says no" ignores an unreachable one')
def t_host_down_and_no():
    """
    <summary>
    One box down and one refusing.
    </summary>
    """
    ctl, bed, kit = fresh()
    bed.down = True
    kit.answer = 'no'
    ctl.on_start(FakePlayer())
    assert 'stop' not in kit.acts() and 'open' not in kit.acts(), kit.acts()
    assert any('No other device joined' in n for n in NOTES), NOTES
    assert ctl.active_path == FILM and ctl.session_host, (ctl.active_path, ctl.session_host)


@check('host: Leader role announces no invite')
def t_host_leader():
    """
    <summary>
    Role 0.
    </summary>
    """
    ctl, bed, _ = fresh(role=0, peer_host='123.123.123.50')
    ctl.peers = [bed]
    bed.answer = 'yes'
    ctl.on_start(FakePlayer())
    assert 'announce:invite' not in bed.calls, bed.calls


def _session(bed_state):
    """
    <summary>
    A hosted session of FILM: Kitchen is in it and Bedroom reports the given state.
    </summary>
    <param name="bed_state">Reply of Bedroom's session_state.</param>
    <returns>A tuple of the controller, the Bedroom box and the Kitchen box.</returns>
    """
    ctl, bed, kit = fresh()
    ctl.active_path, ctl.session_host = FILM, True
    bed.session, kit.session = bed_state, ('2', FILM)
    bed.playing = running(time_=100.0, total=5400.0)
    kit.playing = running(time_=100.0, total=5400.0)
    return ctl, bed, kit


def _do_pause(ctl):
    """
    <summary>
    Pause on this box.
    </summary>
    <param name="ctl">The controller.</param>
    """
    ctl.on_pause(FakePlayer())


def _do_seek(ctl):
    """
    <summary>
    Seek on this box, delivered through DualPlayer.
    </summary>
    <param name="ctl">The controller.</param>
    """
    service.DualPlayer(ctl).onPlayBackSeek(600000, 0)
    ctl.queue.join()


def _do_resume(ctl):
    """
    <summary>
    Resume on this box.
    </summary>
    <param name="ctl">The controller.</param>
    """
    ctl.on_resume(FakePlayer())


def _do_stop(ctl):
    """
    <summary>
    A user stop on this box.
    </summary>
    <param name="ctl">The controller.</param>
    """
    ctl.on_stop()


def _do_drift(ctl):
    """
    <summary>
    One drift check with both peers far behind.
    </summary>
    <param name="ctl">The controller.</param>
    """
    ctl.drift_check, ctl.last_drift = True, 0
    ctl.check_drift(FakePlayer())


def _membership(action, expected):
    """
    <summary>
    Run one session command against every kind of Bedroom state.
    </summary>
    <param name="action">Callable taking the controller.</param>
    <param name="expected">Prefixes of the calls a box in the session must receive.</param>
    """
    for state, member in [(('2', OTHER), False), (('2', ''), False), (('2', FILM), True),
                          (('', ''), True), (('', OTHER), True)]:
        ctl, bed, kit = _session(state)
        action(ctl)
        for box, inside in ((kit, True), (bed, member)):
            got = [c for c in box.calls if c != 'ping']
            if inside:
                for want in expected:
                    assert any(c.startswith(want) for c in got), (state, box.name, want, got)
            else:
                assert got == [], (state, box.name, got)


@check('session: pause goes only to boxes in the session or on an older version')
def t_member_pause():
    """
    <summary>
    on_pause.
    </summary>
    """
    _membership(_do_pause, ['pause'])


@check('session: seek goes only to boxes in the session or on an older version')
def t_member_seek():
    """
    <summary>
    on_seek.
    </summary>
    """
    _membership(_do_seek, ['seek:'])


@check('session: resume goes only to boxes in the session or on an older version')
def t_member_resume():
    """
    <summary>
    on_resume.
    </summary>
    """
    _membership(_do_resume, ['play'])


@check('session: a user stop pauses and tells "left" only to boxes in the session')
def t_member_stop():
    """
    <summary>
    on_stop.
    </summary>
    """
    _membership(_do_stop, ['pause', 'announce:left'])


@check('session: the drift check re-seeks only boxes in the session')
def t_member_drift():
    """
    <summary>
    check_drift.
    </summary>
    """
    _membership(_do_drift, ['seek:'])


@check('session: "joined" goes only to boxes in the session')
def t_member_joined():
    """
    <summary>
    Announcement after a late join.
    </summary>
    """
    ctl, bed, kit = fresh()
    bed.playing = running()
    bed.session, kit.session = ('2', FILM), ('2', OTHER)
    ctl.try_join(FakePlayer(playing=False))
    assert wait_for(lambda: 'announce:joined' in bed.calls), bed.calls
    time.sleep(0.2)
    assert kit.calls == [], kit.calls


@check('session: assigning active_path publishes DualPlay.Session and None clears it')
def t_session_property():
    """
    <summary>
    The published session.
    </summary>
    """
    ctl = fresh()[0]
    ctl.active_path = FILM
    assert prop('DualPlay.Session') == FILM, WINDOW_PROPS
    ctl.active_path = OTHER
    assert prop('DualPlay.Session') == OTHER, WINDOW_PROPS
    ctl.active_path = None
    assert 'DualPlay.Session' not in WINDOW_PROPS, WINDOW_PROPS


@check('protocol: 2 when enabled, Sync Group and a slot is configured; cleared otherwise')
def t_protocol():
    """
    <summary>
    DualPlay.Protocol across settings.
    </summary>
    """
    ctl = fresh()[0]
    assert prop('DualPlay.Protocol') == '2', WINDOW_PROPS
    for change in ({'role': 0}, {'role': 1}, {'enabled': False},
                   {'dev1_host': '', 'dev2_host': ''}):
        SETTINGS.clear()
        SETTINGS.update(BASE_SETTINGS)
        ctl.reload_settings()
        assert prop('DualPlay.Protocol') == '2', (change, WINDOW_PROPS)
        SETTINGS.update(change)
        ctl.reload_settings()
        assert prop('DualPlay.Protocol') == '', (change, WINDOW_PROPS)
    ctl = fresh(role=0)[0]
    assert prop('DualPlay.Protocol') == '', WINDOW_PROPS


@check('declined: kept as normalised paths')
def t_declined_normalised():
    """
    <summary>
    A stream address is stored as the library path.
    </summary>
    """
    hexid = 'a1b2c3d4e5f60718293a4b5c6d7e8f90'
    ctl, bed, _ = fresh(join_ask=True)
    bed.playing = running(path='http://srv:8096/Videos/%s/stream?static=true' % hexid)
    ctl.try_join(FakePlayer(playing=False))
    popup_done(ctl)
    want = {'plugin://plugin.video.jellyfin/?mode=play&id=' + hexid}
    assert ctl.declined == want, ctl.declined


@check('declined: a Join for a path removes it')
def t_declined_removed():
    """
    <summary>
    Accepting an invitation for a path refused earlier.
    </summary>
    """
    ctl = fresh(join_ask=True)[0]
    ctl.declined.update([FILM, OTHER])
    Popup.mode = 'join'
    ctl.on_invite(invite())
    popup_done(ctl)
    assert FILM not in ctl.declined, ctl.declined


@check('declined: following clears the set')
def t_declined_follow():
    """
    <summary>
    An announced open.
    </summary>
    """
    ctl = fresh(join_ask=True)[0]
    ctl.declined.add(OTHER)
    ctl.on_peer_cmd('open', {'path': FILM})
    ctl.on_start(FakePlayer())
    assert ctl.active_path == FILM and ctl.declined == set(), (ctl.active_path, ctl.declined)


@check('declined: hosting clears the set')
def t_declined_host():
    """
    <summary>
    A film started here.
    </summary>
    """
    ctl = fresh(join_ask=True)[0]
    ctl.declined.add(OTHER)
    ctl.on_start(FakePlayer())
    assert ctl.active_path == FILM and ctl.declined == set(), (ctl.active_path, ctl.declined)


@check('declined: reloading with join_ask off clears the set')
def t_declined_reload():
    """
    <summary>
    Feature switched off.
    </summary>
    """
    ctl = fresh(join_ask=True)[0]
    ctl.declined.add(FILM)
    SETTINGS['join_ask'] = False
    ctl.reload_settings()
    assert ctl.declined == set(), ctl.declined


@check('invitation wait: popup lasts min(timeout, max(5, wait - 3)) and the text names it')
def t_invite_wait():
    """
    <summary>
    Popup duration for an invitation.
    </summary>
    """
    for timeout, host_wait, want in [(30, 25, 22), (30, 6, 5), (30, 0, 30), (30, None, 30),
                                     (30, 60, 30), (3, 25, 3)]:
        ctl = fresh(join_ask=True, join_ask_timeout=timeout)[0]
        ctl.on_invite(invite(wait=host_wait))
        popup_done(ctl)
        _, text, _, kw = Popup.calls[0]
        assert kw['autoclose'] == want * 1000, (timeout, host_wait, kw)
        assert 'With no answer in %d seconds' % want in text, (timeout, host_wait, text)


@check('invitation wait: the late join popup always uses join_ask_timeout')
def t_late_timeout():
    """
    <summary>
    No shortening for a late join.
    </summary>
    """
    ctl, bed, _ = fresh(join_ask=True, join_ask_timeout=45, start_timeout=6)
    bed.playing = running()
    ctl.try_join(FakePlayer(playing=False))
    popup_done(ctl)
    assert Popup.calls[0][3]['autoclose'] == 45000, Popup.calls[0][3]


def _accepted(host_wait=25):
    """
    <summary>
    A controller that has just answered Join to an invitation, with Bedroom playing FILM.
    </summary>
    <param name="host_wait">The wait value of the invitation.</param>
    <returns>A tuple of the controller, the two boxes and the times around the arrival.</returns>
    """
    ctl, bed, kit = fresh(join_ask=True)
    Popup.mode = 'join'
    before = time.time()
    ctl.on_invite(invite(wait=host_wait))
    after = time.time()
    popup_done(ctl)
    bed.playing = running()
    return ctl, bed, kit, before, after


@check('accepted: Join opens nothing yet; accepted_path and accepted_not_before are set')
def t_accepted_set():
    """
    <summary>
    State after Join.
    </summary>
    """
    ctl, _, _, before, after = _accepted(25)
    assert OPENED == [] and ctl.accepted_path == FILM, (OPENED, ctl.accepted_path)
    assert before + 28 - 0.1 <= ctl.accepted_not_before <= after + 28 + 0.1, \
        ctl.accepted_not_before - before


@check('accepted: try_join does nothing before accepted_not_before')
def t_accepted_early():
    """
    <summary>
    The host still has time to open it.
    </summary>
    """
    ctl = _accepted()[0]
    ctl.try_join(FakePlayer(playing=False))
    time.sleep(0.2)
    assert OPENED == [] and ctl.accepted_path == FILM and len(Popup.calls) == 1, \
        (OPENED, ctl.accepted_path, len(Popup.calls))


@check('accepted: when the host already opened it, try_join only clears accepted_path')
def t_accepted_opened():
    """
    <summary>
    Nothing left to do.
    </summary>
    """
    ctl = _accepted()[0]
    ctl.active_path = FILM
    ctl.accepted_not_before = 0
    ctl.try_join(FakePlayer(playing=False))
    time.sleep(0.2)
    assert not ctl.accepted_path and OPENED == [] and len(Popup.calls) == 1, \
        (ctl.accepted_path, OPENED, len(Popup.calls))


@check('accepted: once the time has passed try_join joins without a second popup')
def t_accepted_join():
    """
    <summary>
    The host never opened it.
    </summary>
    """
    ctl = _accepted()[0]
    ctl.accepted_not_before = 0
    ctl.try_join(FakePlayer(playing=False))
    assert wait_for(lambda: ctl.active_path == FILM), ctl.active_path
    assert OPENED == [FILM] and len(Popup.calls) == 1, (OPENED, len(Popup.calls))


@check('accepted: a busy box stops its own playback, waits, then opens the accepted path')
def t_accepted_busy():
    """
    <summary>
    Takeover of local playback after a Join.
    </summary>
    """
    ctl = _accepted()[0]
    ctl.accepted_not_before = 0
    log = []

    class Stopping(FakePlayer):
        """
        <summary>
        A player that stays playing for a few polls after Player.Stop.
        </summary>
        """
        left = None

        def isPlaying(self):
            """
            <summary>
            True until the stop has taken effect.
            </summary>
            <returns>The playing state.</returns>
            """
            if self.left is not None:
                if self.left > 0:
                    self.left -= 1
                else:
                    self.playing = False
            return self.playing

        isPlayingVideo = isPlaying

    player = Stopping()

    def rpc(request):
        """
        <summary>
        Record the method and begin the stop on Player.Stop.
        </summary>
        <param name="request">JSON-RPC request text.</param>
        <returns>A reply with one active video player or OK.</returns>
        """
        method = json.loads(request)['method']
        log.append(method)
        if method == 'Player.GetActivePlayers':
            return json.dumps({'result': [{'playerid': 1, 'type': 'video'}]})
        if method == 'Player.Stop':
            player.left = 3
        return json.dumps({'result': 'OK'})

    old_rpc, old_open = xbmc.executeJSONRPC, service.local_open
    xbmc.executeJSONRPC = rpc
    service.local_open = lambda p: (log.append(('open', p, player.playing)), OPENED.append(p))
    try:
        ctl.try_join(player)
        assert wait_for(lambda: ctl.active_path == FILM), (ctl.active_path, log)
        opens = [e for e in log if isinstance(e, tuple)]
        assert opens == [('open', FILM, False)], log
        assert log.index('Player.GetActivePlayers') < log.index('Player.Stop') \
            < log.index(opens[0]), log
        assert len(Popup.calls) == 1, len(Popup.calls)
    finally:
        xbmc.executeJSONRPC, service.local_open = old_rpc, old_open


@check('accepted: another path is ignored while another peer plays the accepted one')
def t_accepted_other():
    """
    <summary>
    Only the accepted item is wanted.
    </summary>
    """
    ctl, bed, kit = _accepted()[:3]
    ctl.accepted_not_before = 0
    bed.playing = running(path=OTHER)
    kit.playing = running()
    ctl.try_join(FakePlayer(playing=False))
    assert wait_for(lambda: ctl.active_path == FILM), ctl.active_path
    assert OPENED == [FILM] and len(Popup.calls) == 1, (OPENED, len(Popup.calls))


@check('accepted: dropped when no reachable peer plays it; the next try_join asks as usual')
def t_accepted_dropped():
    """
    <summary>
    Nothing left to join: idle, unreachable or playing something else.
    </summary>
    """
    for case in ('idle', 'down', 'other'):
        ctl, bed, kit = _accepted()[:3]
        ctl.accepted_not_before = 0
        bed.playing = running(path=OTHER) if case == 'other' else None
        bed.down = case == 'down'
        Popup.mode = 'notnow'
        ctl.try_join(FakePlayer(playing=False))
        assert wait_for(lambda: ctl.accepted_path is None, 1), (case, ctl.accepted_path)
        time.sleep(0.2)
        assert OPENED == [] and len(Popup.calls) == 1, (case, OPENED, len(Popup.calls))
        kit.playing = running(path=OTHER)
        ctl.dead.clear()
        ctl.try_join(FakePlayer(playing=False))
        assert wait_for(lambda: len(Popup.calls) == 2), (case, len(Popup.calls))
        wait_for(lambda: not ctl.asking)


@check('accepted: before accepted_not_before an idle group leaves it pending')
def t_accepted_kept():
    """
    <summary>
    Nothing changes early.
    </summary>
    """
    ctl, bed, _ = _accepted()[:3]
    bed.playing = None
    ctl.try_join(FakePlayer(playing=False))
    time.sleep(0.2)
    assert ctl.accepted_path == FILM, ctl.accepted_path


@check('accepted: a paused film this box stopped is joined, paused')
def t_accepted_left_paused():
    """
    <summary>
    The left_path rule does not apply to an accepted path.
    </summary>
    """
    ctl, bed, _ = _accepted()[:3]
    ctl.accepted_not_before = 0
    ctl.left_path = FILM
    bed.playing = running(speed=0)
    ctl.try_join(FakePlayer(playing=False))
    assert wait_for(lambda: ctl.active_path == FILM), ctl.active_path
    assert OPENED == [FILM], OPENED
    assert wait_for(lambda: LOCAL and LOCAL[-1] is False), LOCAL


@check('late join: without an accepted path a paused film this box stopped is not rejoined')
def t_left_paused():
    """
    <summary>
    The existing left_path rule.
    </summary>
    """
    ctl, bed, _ = fresh()
    ctl.left_path = FILM
    bed.playing = running(speed=0)
    ctl.try_join(FakePlayer(playing=False))
    time.sleep(0.2)
    assert OPENED == [], OPENED


@check('host: starting something new leaves the old session while peers are still asking')
def t_host_leaves_old():
    """
    <summary>
    No stale session during the invitation wait.
    </summary>
    """
    ctl, bed, kit = fresh(start_timeout=1)
    ctl.active_path, ctl.session_host = OTHER, True
    bed.answer = kit.answer = 'asking'
    seen = []
    state = bed.invite_state

    def spy(timeout=3):
        """
        <summary>
        Record the session at each poll after the invitation.
        </summary>
        <param name="timeout">Passed on.</param>
        <returns>The box's invite state.</returns>
        """
        if bed.invited is not None:
            seen.append((ctl.active_path, prop('DualPlay.Session')))
        return state(timeout)

    bed.invite_state = spy
    ctl.on_start(FakePlayer())
    assert seen, 'the peer was never polled'
    assert all(a != OTHER and b != OTHER for a, b in seen), seen[:3]


def _run_main(playing, **settings):
    """
    <summary>
    Run service.main() with a fake player, a monitor that aborts at once and fake peers.
    </summary>
    <param name="playing">What the player's isPlaying reports.</param>
    <param name="settings">Settings for the run.</param>
    <returns>A dict: the Invite, Session and active_path at exit, Protocol during the loop and at on_exit.</returns>
    """
    fresh(**settings)
    WINDOW_PROPS.clear()
    WINDOW_PROPS.update({'DualPlay.Invite': 'old:yes', 'DualPlay.Session': OTHER})
    seen = {}

    class Aborting(Monitor):
        """
        <summary>
        A monitor that asks to abort immediately.
        </summary>
        """
        def abortRequested(self):
            """
            <summary>
            Note the Protocol property and abort.
            </summary>
            <returns>True.</returns>
            """
            seen.setdefault('running', prop('DualPlay.Protocol'))
            return True

        def waitForAbort(self, t=0):
            """
            <summary>
            Abort.
            </summary>
            <param name="t">Ignored.</param>
            <returns>True.</returns>
            """
            self.abortRequested()
            return True

    def on_exit(ctl):
        """
        <summary>
        Record the state at the moment of exit.
        </summary>
        <param name="ctl">The controller.</param>
        """
        seen['exit'] = prop('DualPlay.Protocol')
        seen['invite'] = prop('DualPlay.Invite')
        seen['session'] = prop('DualPlay.Session')
        seen['active'] = ctl.active_path

    names = ('DualPlayer', 'DualMonitor', 'group_from_settings', 'resolve_playable_path')
    old = {name: getattr(service, name) for name in names}
    old_exit = service.Controller.on_exit
    hexid = 'a1b2c3d4e5f60718293a4b5c6d7e8f90'
    service.DualPlayer = lambda ctl: FakePlayer(playing=playing)
    service.DualMonitor = lambda ctl: Aborting()
    service.group_from_settings = lambda: [FakeBox('123.123.123.60', 'Bedroom')] \
        if SETTINGS['dev1_host'] else []
    service.resolve_playable_path = \
        lambda: 'http://srv:8096/Videos/%s/stream?static=true' % hexid
    service.Controller.on_exit = on_exit
    try:
        service.main()
    finally:
        service.Controller.on_exit = old_exit
        for name, value in old.items():
            setattr(service, name, value)
    assert 'exit' in seen, 'on_exit was not called'
    return seen


@check('main: clears stale Invite and Session, and clears Protocol before on_exit')
def t_main_clear():
    """
    <summary>
    Start and exit of the service when nothing is playing.
    </summary>
    """
    seen = _run_main(False, join_ask=True)
    assert seen['invite'] == '' and seen['session'] == '' and seen['active'] is None, seen
    assert seen.get('running', '2') == '2' and seen['exit'] == '', seen


@check('main: an armed member already playing publishes the normalised path as its session')
def t_main_playing():
    """
    <summary>
    Service restarted mid film.
    </summary>
    """
    want = 'plugin://plugin.video.jellyfin/?mode=play&id=a1b2c3d4e5f60718293a4b5c6d7e8f90'
    seen = _run_main(True, join_ask=True)
    assert seen['active'] == want and seen['session'] == want, seen
    for settings in ({'join_ask': True, 'role': 0}, {'join_ask': True, 'enabled': False},
                     {'join_ask': True, 'dev1_host': '', 'dev2_host': ''}):
        seen = _run_main(True, **settings)
        assert seen['active'] is None and seen['session'] == '', (settings, seen)


@check('host: no peer reachable notifies, resumes itself and stays session host')
def t_host_nobody():
    """
    <summary>
    Every box is down.
    </summary>
    """
    ctl, bed, kit = fresh()
    bed.down = kit.down = True
    ctl.on_start(FakePlayer())
    assert any('No devices reachable' in n for n in NOTES), NOTES
    assert LOCAL and LOCAL[-1] is True, LOCAL
    assert ctl.active_path == FILM and ctl.session_host, (ctl.active_path, ctl.session_host)


@check('host: a new item while peers are asking drops the first handshake and invites again')
def t_host_changes_mind():
    """
    <summary>
    The host switches film during the wait.
    </summary>
    """
    ctl, bed, kit = fresh()
    for box in (bed, kit):
        box.answer = 'yes'
        box.by_path = {FILM: 'asking'}
    old = service.resolve_playable_path
    service.resolve_playable_path = lambda: OTHER if bed.invites or kit.invites else FILM
    try:
        ctl.on_start(FakePlayer())
    finally:
        service.resolve_playable_path = old
    for box in (bed, kit):
        assert [i['path'] for i in box.invites] == [FILM, OTHER], box.invites
        assert box.opened == [OTHER], box.opened
        assert box.acts().count('stop') == 1, box.acts()
    assert ctl.active_path == OTHER and ctl.session_host, (ctl.active_path, ctl.session_host)


@check('ask_join: after the timeout, idle under 2 is Not now and idle 2 or more returns the default')
def t_ask_idle():
    """
    <summary>
    A recent key press means the user closed the popup.
    </summary>
    """
    fresh()
    Popup.mode = 'timeout'
    try:
        for idle, default, want in [(0, True, False), (1, True, False), (2, True, True),
                                    (100, True, True), (100, False, False)]:
            xbmc.getGlobalIdleTime = lambda value=idle: value
            got = dualplay.ask_join('m', 1, default)
            assert got is want, (idle, default, got)
        Popup.mode = 'notnow'
        xbmc.getGlobalIdleTime = lambda: 100
        assert dualplay.ask_join('m', 30, True) is False
    finally:
        del xbmc.getGlobalIdleTime


def main():
    """
    <summary>
    Run every check and print the totals.
    </summary>
    <returns>0 when all passed, else 1.</returns>
    """
    passed, failed = 0, []
    for title, fn in CHECKS:
        try:
            fn()
        except Exception:
            failed.append(title)
            print('FAIL  %s' % title)
            traceback.print_exc(file=sys.stdout)
        else:
            passed += 1
            print('  ok  %s' % title)
        Popup.release.set()
    print('\n%d checks passed' % passed)
    if failed:
        print('%d checks FAILED' % len(failed))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
