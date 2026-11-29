"""What a mounted stick is: file system, partition map, partitions, and whether it's removable.

Each platform has its own tool, and each tool's output is parsed by a plain
function, so the parsing can be tested without the platform:

  macOS    diskutil info -plist / diskutil list -plist
  Linux    lsblk -J
  Windows  Get-Volume, Get-Partition and Get-Disk, through PowerShell

Anything the tool doesn't say is left as None, and the checks treat None as
"couldn't tell", never as "fine".
"""
import json, os, plistlib, re, sys
from dataclasses import dataclass

from . import ffmpeg
from .profiles import EXFAT, FAT16, FAT32, HFS, NTFS

MBR, GPT = "MBR", "GPT"


@dataclass
class Volume:
    mount: str
    file_system: str = None     # FAT16, FAT32, exFAT, HFS+, NTFS, or the tool's own name
    scheme: str = None          # MBR, GPT, or None when unknown or unpartitioned
    partitions: int = None      # on the whole disk
    device: str = None          # disk4s1, /dev/sdb1, E:
    disk: str = None            # the whole disk: disk4, /dev/sdb, 2
    name: str = None
    size: int = None            # bytes, whole disk
    removable: bool = None
    internal: bool = None
    bus: str = None             # how it's attached: "USB", "Disk Image", ...
    error: str = None           # why the rest is unknown

    @property
    def is_stick(self):
        """Something you could plug into a player: removable or external, and real
        (a mounted disk image is neither, though macOS calls it removable)."""
        if self.error or (self.bus or "").lower() in ("disk image", "virtual"):
            return False
        return bool(self.removable or self.internal is False)


FAT = "FAT"      # a FAT volume whose version the tool didn't say
_FAT_NAMES = {"vfat", "msdos", "fat", "fat12", "fat16", "fat32", "ms-dos", "ms-dos fat12",
              "ms-dos fat16", "ms-dos fat32", "ms-dos (fat)", "ms-dos (fat12)",
              "ms-dos (fat16)", "ms-dos (fat32)"}
_OTHER = {"exfat": EXFAT, "hfs": HFS, "hfsplus": HFS, "hfs+": HFS, "mac os extended": HFS,
          "mac os extended (journaled)": HFS, "ntfs": NTFS, "ntfs3": NTFS, "ntfs-3g": NTFS}


def normal_fs(raw, version=None):
    """One spelling for each file system, whichever tool named it."""
    s = (raw or "").strip().lower()
    if s in _FAT_NAMES:
        tag = s + " " + (version or "").lower()
        if "32" in tag:
            return FAT32
        if "16" in tag or "12" in tag:
            return FAT16
        return FAT
    return _OTHER.get(s, raw or None)


# ------------------------------------------------------------------- macOS
MAC_SCHEMES = {"FDisk_partition_scheme": MBR, "GUID_partition_scheme": GPT}


def parse_diskutil(volume_info, disk_info, disk_list, mount):
    """From the three plists: diskutil info <mount>, info <disk>, list <disk>."""
    v = Volume(mount)
    name = volume_info.get("FilesystemName") or volume_info.get("FilesystemType")
    v.file_system = normal_fs(name)
    v.device = volume_info.get("DeviceIdentifier")
    v.disk = volume_info.get("ParentWholeDisk")
    v.name = volume_info.get("VolumeName") or None
    v.scheme = MAC_SCHEMES.get(disk_info.get("Content"))
    v.size = disk_info.get("TotalSize") or disk_info.get("Size")
    v.internal = disk_info.get("Internal")
    v.bus = volume_info.get("BusProtocol") or disk_info.get("BusProtocol")
    v.removable = bool(disk_info.get("RemovableMedia") or disk_info.get("Removable")
                       or disk_info.get("Ejectable")) if disk_info else None
    for d in disk_list.get("AllDisksAndPartitions", []):
        if d.get("DeviceIdentifier") == v.disk:
            v.partitions = len(d.get("Partitions", [])) or 1
    return v


def _mac(mount):
    def plist(verb, *args):
        # -plist straight after the verb: anywhere else, diskutil prints its usage.
        r = ffmpeg.run(["diskutil", verb, "-plist", *args])
        return plistlib.loads(r.stdout) if r.returncode == 0 and r.stdout else {}
    info = plist("info", mount)
    disk = info.get("ParentWholeDisk")
    return parse_diskutil(info, plist("info", disk) if disk else {},
                          plist("list", disk) if disk else {}, mount)


# ------------------------------------------------------------------- Linux
LINUX_SCHEMES = {"dos": MBR, "gpt": GPT}


def _flat(devices, parent=None):
    for d in devices or []:
        yield d, parent
        yield from _flat(d.get("children"), d)


def parse_lsblk(data, mount):
    """From lsblk -J -b -o NAME,PATH,FSTYPE,FSVER,PTTYPE,MOUNTPOINTS,RM,HOTPLUG,SIZE,TYPE,..."""
    v = Volume(mount)
    target = os.path.normpath(mount)
    for dev, parent in _flat(data.get("blockdevices")):
        points = dev.get("mountpoints") or [dev.get("mountpoint")]
        if target not in [os.path.normpath(p) for p in points if p]:
            continue
        whole = parent or dev
        v.file_system = normal_fs(dev.get("fstype"), dev.get("fsver"))
        v.device = dev.get("path") or dev.get("name")
        v.disk = whole.get("path") or whole.get("name")
        v.name = dev.get("label")
        v.scheme = LINUX_SCHEMES.get(dev.get("pttype") or whole.get("pttype"))
        v.partitions = (sum(1 for c in whole.get("children", []) if c.get("type") == "part")
                        if parent else 1)
        v.size = whole.get("size")
        v.removable = bool(whole.get("rm") or whole.get("hotplug")
                           or whole.get("tran") == "usb")
        v.internal = not v.removable
        return v
    v.error = "lsblk doesn't list anything mounted there"
    return v


def _linux(mount):
    r = ffmpeg.run(["lsblk", "-J", "-b", "-o", "NAME,PATH,FSTYPE,FSVER,PTTYPE,MOUNTPOINTS,"
                    "RM,HOTPLUG,SIZE,TYPE,LABEL,TRAN"])
    if r.returncode != 0:     # lsblk older than 2.37 has MOUNTPOINT, not MOUNTPOINTS
        r = ffmpeg.run(["lsblk", "-J", "-b", "-o", "NAME,PATH,FSTYPE,FSVER,PTTYPE,MOUNTPOINT,"
                        "RM,HOTPLUG,SIZE,TYPE,LABEL,TRAN"])
    if r.returncode != 0 or not r.stdout:
        return Volume(mount, error="lsblk isn't available")
    return parse_lsblk(json.loads(r.stdout), mount)


# ----------------------------------------------------------------- Windows
WIN_SCRIPT = (
    "$p = Get-Partition -DriveLetter {letter}; $v = Get-Volume -DriveLetter {letter}; "
    "$d = Get-Disk -Number $p.DiskNumber; "
    "[pscustomobject]@{{FileSystem=$v.FileSystem; Label=$v.FileSystemLabel; "
    "PartitionStyle=[string]$d.PartitionStyle; Partitions=$d.NumberOfPartitions; "
    "BusType=[string]$d.BusType; Name=$d.FriendlyName; Size=$d.Size; "
    "IsSystem=$d.IsSystem; IsBoot=$d.IsBoot; Disk=$p.DiskNumber}} | ConvertTo-Json")


def parse_windows(data, mount):
    v = Volume(mount)
    # Windows calls FAT16 plain "FAT", and FAT32 "FAT32".
    fs = data.get("FileSystem")
    v.file_system = FAT16 if fs == "FAT" else normal_fs(fs)
    v.name = data.get("Label") or None
    style = (data.get("PartitionStyle") or "").upper()
    v.scheme = style if style in (MBR, GPT) else None
    v.partitions = data.get("Partitions")
    v.device = os.path.splitdrive(mount)[0] or mount
    v.disk = str(data.get("Disk")) if data.get("Disk") is not None else None
    v.size = data.get("Size")
    v.removable = data.get("BusType") in ("USB", "SD", "MMC")
    v.internal = bool(data.get("IsSystem") or data.get("IsBoot")) or not v.removable
    return v


def _windows(mount):
    letter = os.path.splitdrive(os.path.abspath(mount))[0].rstrip(":")
    if not letter:
        return Volume(mount, error="it isn't a drive letter")
    r = ffmpeg.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                    WIN_SCRIPT.format(letter=letter)])
    if r.returncode != 0 or not r.stdout:
        return Volume(mount, error="Windows didn't describe the drive")
    return parse_windows(json.loads(r.stdout), mount)


def volume(mount):
    """Describe the stick mounted at this path."""
    try:
        if sys.platform == "darwin":
            return _mac(mount)
        if os.name == "nt":
            return _windows(mount)
        return _linux(mount)
    except Exception as e:
        return Volume(mount, error=str(e))


def mounted(listdir=os.listdir, ismount=os.path.ismount):
    """Where each mounted volume that might be a stick is, cheaply (no tools run):
    /Volumes on a Mac, /media and /run/media on Linux, drive letters on Windows.
    Gig prep looks at this every second or so to see a stick being plugged in."""
    if os.name == "nt":
        import string
        return [f"{d}:\\" for d in string.ascii_uppercase[3:] if os.path.exists(f"{d}:\\")]
    if sys.platform == "darwin":
        tops = ["/Volumes"]
    else:
        user = os.environ.get("USER") or ""
        tops = [os.path.join("/media", user), os.path.join("/run/media", user), "/media"]
    out = []
    for top in tops:
        try:
            names = sorted(listdir(top))
        except OSError:
            continue
        for n in names:
            path = os.path.join(top, n)
            if not n.startswith(".") and path not in out and ismount(path) \
                    and os.path.realpath(path) != os.path.realpath(os.sep):
                out.append(path)
    return out


WIN_EJECT = ("(New-Object -ComObject Shell.Application).Namespace(17).ParseName('{letter}:')"
             ".InvokeVerb('Eject')")


DISSENTER = re.compile(r"dissented by PID \d+ \((?:[^)]*/)?([^/)]+?)(?:\.app/[^)]*)?\)")


def in_use_by(text):
    """Why macOS wouldn't unmount, in words: diskutil names the app holding it open
    ("Unmount was dissented by PID 15703 (/Applications/rekordbox 7/rekordbox.app/
    Contents/MacOS/rekordbox)"). rekordbox holds a stick it shows under Devices."""
    m = DISSENTER.search(text or "")
    if not m:
        return ""
    app = m.group(1)
    if app.lower().startswith("rekordbox"):
        return ("rekordbox has it open. Eject it in rekordbox (the ⏏ next to it under "
                "Devices) or quit rekordbox, then try again.")
    return f"{app} has it open. Quit {app}, then try again."


def mount_point(path, ismount=os.path.ismount):
    """The volume a folder is on: where it's mounted (a stick chosen by any folder on it)."""
    path = os.path.abspath(path)
    while not ismount(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return path


def ejectable(mount, keep, ismount=os.path.ismount):
    """Why the volume at `mount` shouldn't be ejected from Gig prep, or "" if it can be:
    not the system's, nor the one holding any of `keep` (the music, Sortero's data)."""
    mount = os.path.abspath(mount)
    if mount == os.path.abspath(os.sep) or mount == os.path.abspath(os.path.expanduser("~")):
        return "that's this computer's own disk"
    for p in keep:
        if p and mount_point(p, ismount) == mount:
            return "your music or Sortero's own files are on it"
    return ""


def eject(mount):
    """Eject the stick mounted here, as the file manager would. Returns "" when it's
    gone, otherwise why it isn't (usually: something still has a file open on it)."""
    if sys.platform == "darwin":
        cmd = ["diskutil", "eject", mount]
    elif os.name == "nt":
        letter = os.path.splitdrive(mount)[0].rstrip(":")
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
               WIN_EJECT.format(letter=letter)]
    else:
        cmd = ["gio", "mount", "-e", mount]
    try:
        r = ffmpeg.run(cmd)
    except OSError as e:
        return str(e)
    if os.name == "nt":
        import time
        for _ in range(20):             # the shell ejects in the background
            if not os.path.exists(mount):
                return ""
            time.sleep(0.25)
        return "Windows didn't eject it. Close anything using it and try again."
    if r.returncode != 0 or os.path.ismount(mount):
        out = (r.stderr or b"").decode("utf-8", "replace") + \
            (r.stdout or b"").decode("utf-8", "replace")
        if in_use_by(out):
            return in_use_by(out)
        if out.strip():
            return out.strip().splitlines()[0]
        return "it's still in use. Close anything using it and try again."
    return ""
