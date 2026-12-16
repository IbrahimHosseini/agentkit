"""Inline terminal tables for human output, with stable redirected text."""
import atexit
import os
import sys
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import cycle, zip_longest
from threading import Event, Lock, Thread

from . import platforms


TARGET_COLORS = {'claude': ('33', '38;5;173'), 'codex': ('36', '38;5;73')}
STATUS_COLORS = {'ok': '32', 'fail': '31', 'failed': '31', 'warn': '33',
                 'kept': '33', 'skipped': '33', 'unsupported': '33',
                 'added': '32', 'updated': '32', 'installed': '32', 'removed': '32',
                 'replaced': '32', 'unchanged': '2', 'available': '32',
                 'current': '2', 'previewed': '2', 'manual': '33', 'unknown': '33', 'missing': '33'}
WORDMARK = (
    '  ████      ██████  ████████  ██    ██  ████████  ██    ██  ██████  ████████',
    '██ ░░░██  ██ ░░░░░░ ██░░░░░░░ ████  ██░  ░████░░░ ██░ ██ ░░  ░██░░░  ░████░░░',
    '████████░ ██░ ████  ██████    ██░░████░   ████░   ████ ░░     ██░     ████░',
    '██░░░░██░ ██░  ░██░ ██░░░░░   ██░  ░██░   ████░   ██░░██      ██░     ████░',
    '██░   ██░  ░██████░ ████████  ██░   ██░   ████░   ██░  ░██  ██████    ████░',
    ' ░░    ░░    ░░░░░░  ░░░░░░░░  ░░    ░░    ░░░░    ░░    ░░  ░░░░░░    ░░░░',
)


@dataclass(frozen=True)
class ChoiceRow:
    key: str
    label: str
    mark: str
    detail: str = ''
    target: str = ''
    required: bool = False
    status: str = ''


def _windows_vt(stream):
    try:
        import ctypes
        import msvcrt

        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
        mode = ctypes.c_ulong()
        if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        original = mode.value
        desired = original | 0x0001 | 0x0004  # PROCESSED_OUTPUT | VIRTUAL_TERMINAL_PROCESSING
        if original != desired:
            if not kernel.SetConsoleMode(handle, desired):
                return False
            atexit.register(kernel.SetConsoleMode, handle, original)
        return True
    except (ImportError, AttributeError, OSError, ValueError):
        return False


def _columns(stream):
    try:
        columns = int(os.environ.get('COLUMNS', '0')) or os.get_terminal_size(stream.fileno()).columns
    except (AttributeError, OSError, ValueError):
        columns = 0
    return columns if columns > 0 else 80


def _cell_width(char):
    if unicodedata.category(char) in ('Mn', 'Me', 'Cf'):
        return 0
    return 2 if unicodedata.east_asian_width(char) in ('F', 'W') else 1


def _width(text):
    return sum(_cell_width(char) for char in text)


def _wrap(text, width):
    lines = []
    start = 0
    while start < len(text):
        used = 0
        end = start
        while end < len(text):
            char = text[end]
            used += _cell_width(char)
            if used > width and end > start:
                break
            end += 1
        # Keep words together when possible and hard-wrap long IDs/paths.
        if end < len(text) and text[end] != ' ':
            space = text.rfind(' ', start, end)
            if space > start:
                end = space
        lines.append(text[start:end])
        start = end + int(text[end:end + 1] == ' ')
    return lines or ['']


class Terminal:
    def __init__(self, stream=None, *, quiet=False):
        stream = sys.stdout if stream is None else stream
        term = os.environ.get('TERM', '')
        self.rich = stream.isatty() and term != 'dumb'
        self.columns = _columns(stream) if self.rich else 80
        self.stream = stream
        self.encoding = getattr(stream, 'encoding', None) or 'utf-8'
        self.color = self.rich and not quiet and 'NO_COLOR' not in os.environ
        windows = platforms.is_windows()
        if self.color and windows:
            self.color = _windows_vt(stream)
        self.extended = (windows or '256color' in term
                         or os.environ.get('COLORTERM') in ('truecolor', '24bit'))
        self.box = self._encodable('─│┌┬┐├┼┤└┴┘') == '─│┌┬┐├┼┤└┴┘'

    def _encodable(self, value):
        return value.encode(self.encoding, errors='backslashreplace').decode(self.encoding)

    def _text(self, value):
        # An external display name or a filesystem path can contain controls.
        return self._encodable(''.join(repr(char)[1:-1] if unicodedata.category(char) in ('Cc', 'Cs')
                                       else char for char in value))

    def paint(self, value, code):
        return f'\x1b[{code}m{value}\x1b[0m' if self.color and code else value

    def target_label(self, label, target=None):
        colors = TARGET_COLORS.get((target or label).lower())
        return self.paint(label, colors[self.extended]) if colors else label

    def status(self, text, status):
        return self.paint(text, STATUS_COLORS.get(status))

    def install_banner(self, version, say):
        if self.color:
            if self.columns > max(map(_width, WORDMARK)) and self._encodable('█░') == '█░':
                colors = (('38;5;250', '38;5;247', '38;5;245', '38;5;242', '38;5;240', '38;5;238')
                          if self.extended else ('37', '37', '37', '90', '90', '90'))
                for row, color in zip(WORDMARK, colors):
                    say(self.paint(row, color))
            else:
                say(self.paint('AGENTKIT', '1;37'))
        say('agentkit ' + version)

    def install_stage(self, label, status, say, *, suffix=None):
        marker, ascii_marker, color, default_suffix = {
            'active': ('◆', '>', '36', ''),
            'done': ('◇', '+', '32', ' complete'),
            'preview': ('◇', '-', '2', ' previewed'),
            'failed': ('×', '!', '31', ' failed'),
        }[status]
        if status == 'active':
            say(self.paint('│' if self.box else '|', '2'))
        if self._encodable(marker) != marker:
            marker = ascii_marker
        lines = _wrap(self._text(label + (default_suffix if suffix is None else suffix)),
                      max(1, self.columns - 4))
        say(self.paint(marker, color) + '  ' + self.paint(lines[0], '1'))
        for line in lines[1:]:
            say(self.paint('│' if self.box else '|', '2') + '  ' + line)

    @contextmanager
    def spinner(self, label):
        """Animate while work runs and yield a callback for persistent output."""
        if not self.color:
            yield lambda message: print(self._text(message), file=self.stream, flush=True)
            return

        frames = '⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
        if self._encodable(frames) != frames:
            frames = '|/-\\'
        ellipsis = '…' if self._encodable('…') == '…' else '...'
        label = self._text(label)
        clear = '\r\x1b[K'
        stopped = Event()
        lock = Lock()
        frames = cycle(frames)

        def draw():
            space = _columns(self.stream) - 3  # frame, separator and wrap margin
            text = ''
            if space > _width(ellipsis):
                first = _wrap(label, space - _width(ellipsis))[0]
                if _width(first + ellipsis) <= space:
                    text = ' ' + self.paint(first + ellipsis, '1')
            self.stream.write(clear + self.paint(next(frames), '36') + text)
            self.stream.flush()

        def animate():
            while not stopped.wait(0.1):
                with lock:
                    draw()

        def say(message):
            with lock:
                self.stream.write(clear + self._text(message) + '\n')
                draw()

        worker = Thread(target=animate, daemon=True)
        try:
            draw()
            worker.start()
            yield say
        finally:
            stopped.set()
            if worker.ident is not None:
                worker.join()
            self.stream.write(clear)
            self.stream.flush()

    def checklist(self, title, read_key, rows, toggle, validate=lambda: '', *, toggle_all=None,
                  choice_group='Optional agents', confirm='Confirm', selection_summary=None):
        """Show a live view of choices. Return False when the user cancels."""
        active = None
        height = 0
        search = ''
        try:
            height_available = os.get_terminal_size(self.stream.fileno()).lines or 21
        except (OSError, AttributeError, ValueError):
            height_available = 21
        graphical = self.color and self._encodable('│◆›●○◐─↑↓') == '│◆›●○◐─↑↓'
        rail = self.paint('│  ', '2') if graphical else ''
        controls = ['↑/↓ Move' if graphical else 'Up/Down Move', 'Space Toggle']
        if toggle_all is not None:
            controls.append('Ctrl+A Toggle All')
        controls.extend(('Enter ' + confirm, 'Esc Cancel'))
        controls = (' · ' if graphical else ' | ').join(controls)
        width = max(1, self.columns - (4 if graphical else 1))

        def display_row(choice, selected):
            pointer = self.paint('›' if graphical else '>', '36') if selected else ' '
            if graphical:
                mark, color = {'x': ('●', '32'), '-': ('◐', '33'), ' ': ('○', '2')}[choice.mark]
                mark = self.paint(mark, color)
                label_width = width - 4
            else:
                mark = f'[{choice.mark}]'
                label_width = width - 6
            label = self._text(choice.label)
            detail = self._text(choice.detail)
            label = _wrap(label, max(1, label_width))[0]
            available = label_width - _width(label) - 2
            if detail and available > 0:
                detail = _wrap(detail, available)[0]
                detail = '  ' + (self.status(detail, choice.status) if choice.status else self.paint(detail, '2'))
            else:
                detail = ''
            styled = self.paint(label, '1') if selected else self.target_label(label, choice.target) if choice.target else label
            return rail + f'{pointer} {mark} ' + styled + detail

        notice = ''
        while True:
            all_choices = rows()
            required = [row for row in all_choices if row.required]
            choices = [row for row in all_choices if not row.required and search in row.label.lower()]
            keys = [row.key for row in choices]
            if active not in keys:
                active = keys[0] if keys else None
            index = keys.index(active) if keys else 0
            heading = self.paint('◆  ', '36') if graphical else ''
            lines = [heading + self.paint(_wrap(self._text(title), width)[0], '1')]
            if toggle_all is not None:
                divider = self.paint('── ', '2') if graphical else ''
                if required:
                    lines.append(rail + divider + self.paint('Required agents', '1'))
                    lines.extend(display_row(row, False) for row in required)
                lines.append(rail + divider + self.paint(choice_group, '1'))
                query = self._text(search)[-max(1, width - 9):]
                lines.append(rail + 'Search: ' + self.paint(query + ('▌' if graphical and self._encodable('▌') == '▌' else '_'), '36'))
            if selection_summary is not None:
                lines.extend(rail + self.paint(line, '2') for line in _wrap(selection_summary(keys), width))
            lines.extend(rail + self.paint(line, '2') for line in _wrap(controls, width))
            page = min(len(choices), max(1, height_available - len(lines) - 3))
            start = max(0, min(index - page // 2, len(choices) - page))
            lines.extend(display_row(row, row.key == active) for row in choices[start:start + page])
            if not choices:
                lines.append(rail + self.paint('No matching ' + choice_group.lower(), '2'))
            elif page < len(choices):
                lines.append(rail + self.paint(f'{start + 1}-{start + page} of {len(choices)}', '2'))
            if notice:
                lines.extend(rail + self.status(line, 'warn') for line in _wrap(self._text(notice), width))
            if self.color and height:
                self.stream.write(f'\x1b[{height}F\x1b[J')
            for line in lines:
                self.stream.write(line + '\n')
            self.stream.flush()
            height = len(lines)
            while True:
                key = read_key()
                if key in ('cancel', 'eof'):
                    return False
                if key == 'enter':
                    notice = validate()
                    if not notice:
                        return True
                    break
                notice = ''
                if key in ('up', 'down') and keys:
                    active = keys[(index + (-1 if key == 'up' else 1)) % len(keys)]
                elif key == 'toggle' and active is not None:
                    notice = toggle(active) or ''
                elif key == 'select-all' and toggle_all is not None and keys:
                    toggle_all(keys)
                elif key == 'backspace' and toggle_all is not None:
                    search = search[:-1]
                elif toggle_all is not None and len(key) == 1:
                    search += key.lower()
                else:
                    continue
                break

    def table(self, headers, rows, say=print, *, target_column=None, status_column=None, group_by=None):
        if not self.rich:
            say('  '.join(headers))
            for row in rows:
                say('  '.join(row))
            return

        rows = [tuple(self._text(cell) for cell in row) for row in rows]
        widths = [max(map(_width, column)) for column in zip(headers, *rows)]
        minimum = [min(width, max(_width(header), 10)) for header, width in zip(headers, widths)]
        available = self.columns - (3 * len(headers) + 1)
        vertical, horizontal = ('│', '─') if self.box else ('|', '-')

        def style(index, value, text):
            if index == target_column:
                return self.target_label(text, value)
            if index == status_column:
                return self.paint(text, STATUS_COLORS.get(value.lower()))
            return text

        if available < sum(minimum):
            if not rows:
                for line in _wrap(' / '.join(headers), self.columns):
                    say(self.paint(line, '1'))
            for count, row in enumerate(rows):
                if count:
                    say(horizontal * self.columns)
                for index, (header, value) in enumerate(zip(headers, row)):
                    for line in _wrap(header + ': ' + value, self.columns):
                        say(style(index, value, line))
            return

        while sum(widths) > available:
            index = max(range(len(widths)), key=lambda i: widths[i] - minimum[i])
            widths[index] -= 1

        def border(chars):
            left, joint, right = chars if self.box else '+++'
            say(left + joint.join(horizontal * (width + 2) for width in widths) + right)

        def row_line(row, header=False):
            cells = [_wrap(value, width) for value, width in zip(row, widths)]
            for parts in zip_longest(*cells, fillvalue=''):
                padded = []
                for index, (value, width) in enumerate(zip(parts, widths)):
                    label = self.paint(value, '1') if header else style(index, row[index], value)
                    padded.append(label + ' ' * (width - _width(value)))
                say(vertical + ' ' + (' ' + vertical + ' ').join(padded) + ' ' + vertical)

        border('┌┬┐')
        row_line(headers, header=True)
        if rows:
            border('├┼┤')
        for index, row in enumerate(rows):
            if index and group_by is not None and rows[index - 1][group_by] != row[group_by]:
                border('├┼┤')
            row_line(row)
        border('└┴┘')
