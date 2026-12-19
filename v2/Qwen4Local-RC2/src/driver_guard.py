"""Local, read-only System log checks. Never store event bodies or host/user names."""
import threading
from xml.etree import ElementTree

import psutil
import win32evtlog as evt

from paths import read, write
from resources import Busy

# The OS filters on the provider and numeric level, independent of display locale.
FAULTS = ("*[System[(Provider[@Name='nvlddmkm'] and (Level=1 or Level=2 or EventID=153))"
          " or (Provider[@Name='Display'] and EventID=4101)"
          " or (Provider[@Name='Microsoft-Windows-WHEA-Logger'] and (Level=1 or Level=2))"
          " or (Provider[@Name='Microsoft-Windows-Eventlog'] and EventID=104)]]")


def metadata(xml):
    system = ElementTree.fromstring(xml).find("{*}System")
    return dict(record=int(system.findtext("{*}EventRecordID")),
                utc=system.find("{*}TimeCreated").attrib["SystemTime"],
                provider=system.find("{*}Provider").attrib["Name"],
                event=int(system.findtext("{*}EventID")), level=int(system.findtext("{*}Level")))


def latest(query):
    # A query and all its handles are consumed and closed on the creating thread.
    handle = evt.EvtQuery("System", evt.EvtQueryChannelPath | evt.EvtQueryReverseDirection, query)
    try:
        batch = evt.EvtNext(handle, 1, 250)
        if not batch:
            return None
        try:
            return metadata(evt.EvtRender(batch[0], evt.EvtRenderEventXml))
        finally:
            batch[0].Close()
    finally:
        handle.Close()


class DriverFault(Busy):
    pass


class SystemGuard:
    """Compare log position and latest matching record. One persisted writer per engine lease."""
    def __init__(self, path=None, reader=latest, boot=None):
        self.path = path
        self.reader = reader
        self.boot = psutil.boot_time() if boot is None else boot
        self.lock = threading.Lock()
        self.cursor = self.fault = None

    def _trip(self, reason, event=None):
        self.fault = dict(reason=reason, event=event)
        raise DriverFault(reason)

    def save(self):
        if self.path is not None:
            write(self.path, dict(boot=self.boot, cursor=self.cursor, fault=self.fault))

    def arm(self):
        # Save before launch. A delayed error after job cleanup must be noticed
        # even if the next engine belongs to a different local client.
        try:
            if self.path is not None and self.path.exists():
                old = read(self.path)
                if abs(self.boot - old["boot"]) <= 3:
                    self.cursor, self.fault = old["cursor"], old["fault"]
            self.check()
            self.save()
        except DriverFault:
            raise
        except Exception:
            self._trip("driver monitor state unavailable")

    def check(self):
        with self.lock:
            if self.fault:
                raise DriverFault(self.fault["reason"])
            try:
                head = self.reader("*")
                if not head or head["record"] < 1:
                    self._trip("System log unavailable")
                pos = {"record": head["record"], "utc": head["utc"]}
                if self.cursor == pos:
                    return
                previous = self.cursor or pos
                if self.cursor and pos["record"] <= previous["record"]:
                    self._trip("System log reset")
                # Read the head first so a fault arriving between queries is
                # either seen now or on the next pass. Never advance past it.
                event = self.reader(FAULTS)
                if event and event["record"] > previous["record"]:
                    self._trip("driver protection: %s/%d #%d" %
                               (event["provider"], event["event"], event["record"]), event)
                self.cursor = pos
            except DriverFault:
                raise
            except Exception:
                self._trip("System log query failed")
