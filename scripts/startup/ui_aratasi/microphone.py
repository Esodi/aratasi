# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The microphone. It is only ever switched on by a person who presses a button: nothing the assistant can call leads here.

What is heard stays in memory until the person keeps it. Recording works with the sound input of Windows; elsewhere
:func:`problem` says so.
"""

import ctypes
import sys

import numpy as np

RATE = 48000
_BUFFERS, _LONG = 8, 2400  # Eight pieces of a twentieth of a second.
_DONE = 1


class _Format(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("kind", ctypes.c_ushort), ("channels", ctypes.c_ushort), ("rate", ctypes.c_uint32), ("bytes", ctypes.c_uint32),
                ("align", ctypes.c_ushort), ("bits", ctypes.c_ushort), ("more", ctypes.c_ushort)]


class _Piece(ctypes.Structure):
    _fields_ = [("data", ctypes.c_void_p), ("size", ctypes.c_uint32), ("filled", ctypes.c_uint32), ("user", ctypes.c_size_t),
                ("flags", ctypes.c_uint32), ("loops", ctypes.c_uint32), ("next", ctypes.c_void_p), ("reserved", ctypes.c_size_t)]


def _library():
    if sys.platform != "win32":
        return None
    winmm = ctypes.WinDLL("winmm")
    handle, piece, size = ctypes.c_void_p, ctypes.POINTER(_Piece), ctypes.c_uint
    winmm.waveInOpen.argtypes = [ctypes.POINTER(handle), ctypes.c_uint, ctypes.POINTER(_Format), ctypes.c_size_t, ctypes.c_size_t, ctypes.c_uint32]
    for name in ("waveInPrepareHeader", "waveInUnprepareHeader", "waveInAddBuffer"):
        getattr(winmm, name).argtypes = [handle, piece, size]
    for name in ("waveInStart", "waveInReset", "waveInClose"):
        getattr(winmm, name).argtypes = [handle]
    return winmm


def _format():
    return _Format(1, 1, RATE, RATE * 2, 2, 16, 0)


def problem():
    """Why nothing can be recorded here, or an empty string. Asks only; the microphone stays off."""
    winmm = _library()
    if winmm is None:
        return "Recording works on Windows only. Record it with another program and bring the file in"
    if not winmm.waveInGetNumDevs():
        return "No microphone was found. Connect one, or bring in a file"
    query = 1  # WAVE_FORMAT_QUERY: whether it could be opened, without opening it.
    if winmm.waveInOpen(None, 0xFFFFFFFF, ctypes.byref(_format()), 0, 0, query):
        return "The microphone cannot be used now. Another program may be holding it"
    return ""


class Windows:
    """The sound input, from :meth:`start` to :meth:`stop`."""

    def __init__(self):
        self._winmm, self._handle, self._pieces = _library(), ctypes.c_void_p(), []

    def start(self):
        if self._winmm.waveInOpen(ctypes.byref(self._handle), 0xFFFFFFFF, ctypes.byref(_format()), 0, 0, 0):
            self._handle = ctypes.c_void_p()
            raise OSError("The microphone cannot be used now")
        for _i in range(_BUFFERS):
            store = ctypes.create_string_buffer(_LONG * 2)
            piece = _Piece(ctypes.addressof(store), _LONG * 2)
            self._winmm.waveInPrepareHeader(self._handle, ctypes.byref(piece), ctypes.sizeof(piece))
            self._winmm.waveInAddBuffer(self._handle, ctypes.byref(piece), ctypes.sizeof(piece))
            self._pieces.append((piece, store))
        self._winmm.waveInStart(self._handle)

    def read(self):
        """What came in since the last time."""
        found = []
        while self._pieces and self._pieces[0][0].flags & _DONE:
            piece, store = self._pieces.pop(0)
            found.append(np.frombuffer(store.raw[:piece.filled], "<i2").astype(np.float32) / 32768)
            piece.flags &= ~_DONE
            piece.filled = 0
            self._winmm.waveInAddBuffer(self._handle, ctypes.byref(piece), ctypes.sizeof(piece))
            self._pieces.append((piece, store))
        return np.concatenate(found) if found else np.zeros(0, np.float32)

    def stop(self):
        if not self._handle:
            return np.zeros(0, np.float32)
        self._winmm.waveInReset(self._handle)
        found = [np.frombuffer(store.raw[:piece.filled], "<i2").astype(np.float32) / 32768 for piece, store in self._pieces if piece.filled]
        for piece, _store in self._pieces:
            self._winmm.waveInUnprepareHeader(self._handle, ctypes.byref(piece), ctypes.sizeof(piece))
        self._winmm.waveInClose(self._handle)
        self._handle, self._pieces = ctypes.c_void_p(), []
        return np.concatenate(found) if found else np.zeros(0, np.float32)


class Take:
    """One recording: how loud it is now, and whether the person has finished speaking."""
    QUIET, LONGEST = 1.6, 300.0  # Seconds of silence after which it stops by itself; the longest it can be.

    def __init__(self, source=None):
        self.source = source or Windows()
        self.parts, self.level, self.seconds = [], 0.0, 0.0
        self.floor = 0.004  # How loud the room is while nobody speaks.
        self.spoke, self.silent = False, 0.0
        self.running = False

    def start(self):
        self.source.start()
        self.running = True

    def listen(self):
        """Call this often. Returns False once it is over."""
        if not self.running:
            return False
        x = self.source.read()
        if len(x):
            self.parts.append(x)
            for part in np.array_split(x, max(len(x) // _LONG, 1)):
                loud, long_ = float(np.sqrt((part ** 2).mean())), len(part) / RATE
                self.seconds += long_
                self.level = max(loud, self.level * 0.7)
                if not self.spoke and self.seconds < 0.4:
                    self.floor = max(self.floor, min(loud, 0.02))
                if loud > 3.0 * self.floor:
                    self.spoke, self.silent = True, 0.0
                else:
                    self.silent += long_
        if self.spoke and self.silent > self.QUIET or self.seconds > self.LONGEST:
            self.stop()
        return self.running

    def stop(self):
        if self.running:
            self.running = False
            self.parts.append(self.source.stop())

    def samples(self):
        return np.concatenate(self.parts) if self.parts else np.zeros(0, np.float32)
