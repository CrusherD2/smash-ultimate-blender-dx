"""Check the selected update channel and install the exact commit offered."""

import re
import requests
import os
import sys
import shutil
import tempfile
import subprocess
import platform
import bpy
from bpy.types import Operator
from bpy.props import StringProperty
import threading
from pathlib import Path
import time

from .install import InstallError, install_archive, remove_leftovers

UPDATE_AVAILABLE: bool = None
LATEST_COMMIT_SHA: str = None
LATEST_COMMIT_MESSAGE: str = None
LATEST_COMMIT_DATE: str = None
CURRENT_COMMIT_SHA: str = None
CURRENT_COMMIT_MESSAGE: str = None
PENDING_UPDATE_COMMITS: list = []
UPDATE_DOWNLOAD_PROGRESS: float = 0.0
UPDATE_STATUS: str = "idle"  # idle, checking, downloading, installing, ready_to_restart
LOCAL_VERSION_AHEAD: bool = False
LOCAL_ADDON_VERSION: tuple = None
REMOTE_ADDON_VERSION: tuple = None
# Minimum Blender version declared by the remote bl_info, and whether this
# Blender satisfies it. Incompatible updates are shown but cannot be installed.
REMOTE_BLENDER_REQUIREMENT: tuple = None
UPDATE_BLENDER_COMPATIBLE: bool = True
# CHANGELOG.md sections between the installed and the available version.
PENDING_CHANGELOG_SECTIONS: list = []
UPDATE_CHANNEL: str = None
UPDATE_CHECK_ERROR: bool = False
RETURNING_TO_STABLE: bool = False

REPO = "joobert/smash-ultimate-blender-dx"
STABLE_CHANNEL = "main"
DEV_CHANNEL = "dev"
_selected_channel = None


def selected_update_channel():
    global _selected_channel
    if _selected_channel is None:
        from ..core.user_state import load_state
        saved = load_state().get("update_channel")
        _selected_channel = DEV_CHANNEL if saved == DEV_CHANNEL else STABLE_CHANNEL
    return _selected_channel


def select_update_channel(channel):
    global _selected_channel
    if channel == selected_update_channel():
        return
    from ..core.user_state import update_state
    _selected_channel = channel
    update_state(update_channel=channel)
    if not bpy.app.background and UPDATE_STATUS not in {"downloading", "installing", "ready_to_restart"}:
        start_background_check()
    redraw_all_areas()


def update_is_available():
    return bool(UPDATE_AVAILABLE) and UPDATE_CHANNEL == selected_update_channel()


def changelog_url(ref):
    return f"https://github.com/{REPO}/blob/{ref}/CHANGELOG.md"

# Matches the bl_info version tuple in an addon __init__.py.
_BL_INFO_VERSION_RE = re.compile(
    r"""['"]version['"]\s*:\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)"""
)
# Matches the bl_info minimum Blender version, e.g. 'blender': (4, 4, 0).
_BL_INFO_BLENDER_RE = re.compile(
    r"""['"]blender['"]\s*:\s*\(\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*(\d+)\s*)?\)"""
)

def get_commit_file_path():
    """Get the path to store the current commit SHA"""
    addon_path = get_addon_path()
    return os.path.join(addon_path, ".current_commit")

def load_current_commit_sha():
    """Load the currently stored commit SHA"""
    try:
        commit_file = get_commit_file_path()
        if os.path.exists(commit_file):
            with open(commit_file, 'r') as f:
                return f.read().strip()
    except Exception as e:
        print(f"Smash_ultimate_blender: Error loading commit SHA: {e}")
    return None

def save_current_commit_sha(sha):
    """Save the current commit SHA"""
    try:
        commit_file = get_commit_file_path()
        with open(commit_file, 'w') as f:
            f.write(sha)
    except Exception as e:
        print(f"Smash_ultimate_blender: Error saving commit SHA: {e}")


def installed_update_channel():
    try:
        channel = Path(get_addon_path(), ".current_update_channel").read_text(encoding="utf-8").strip()
        if channel == DEV_CHANNEL:
            return DEV_CHANNEL
    except OSError:
        pass
    return STABLE_CHANNEL


def save_installed_update_channel(channel):
    try:
        Path(get_addon_path(), ".current_update_channel").write_text(channel, encoding="utf-8")
    except OSError as error:
        print(f"Smash_ultimate_blender: Could not record installed update channel: {error}")

def get_local_addon_version():
    """This install's bl_info version tuple, or None if it cannot be read."""
    try:
        from ...__init__ import bl_info
        version = tuple(int(part) for part in bl_info["version"])
        if len(version) == 3:
            return version
    except Exception as e:
        print(f"Smash_ultimate_blender: Could not read local addon version: {e}")
    return None


def fetch_remote_text(ref, path, timeout=10):
    """A file's text from the repository at `ref`, or None if it cannot be read."""
    try:
        url = f"https://raw.githubusercontent.com/{REPO}/{ref}/{path}"
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        return response.text
    except Exception as e:
        print(f"Smash_ultimate_blender: Could not read remote {path}: {e}")
    return None


def parse_bl_info_versions(init_text):
    """(addon version, minimum Blender version) from __init__.py text; None where missing."""
    version = blender = None
    match = _BL_INFO_VERSION_RE.search(init_text or "")
    if match:
        version = tuple(int(part) for part in match.groups())
    match = _BL_INFO_BLENDER_RE.search(init_text or "")
    if match:
        blender = tuple(int(part or 0) for part in match.groups())
    return version, blender


def get_remote_addon_version(ref):
    """bl_info version tuple published at `ref`, or None if it cannot be read.

    Also records the remote minimum Blender version in REMOTE_BLENDER_REQUIREMENT.
    """
    global REMOTE_BLENDER_REQUIREMENT
    version, REMOTE_BLENDER_REQUIREMENT = parse_bl_info_versions(fetch_remote_text(ref, "__init__.py"))
    if version is None:
        print("Smash_ultimate_blender: No bl_info version found in the remote __init__.py")
    return version


def blender_meets_requirement(requirement, blender_version=None):
    """True when this Blender is at least `requirement` (an unknown requirement passes)."""
    if requirement is None:
        return True
    current = tuple(blender_version or bpy.app.version)[:3]
    return current >= tuple(requirement)


def get_pending_changelog_sections(ref, installed, remote):
    """CHANGELOG.md sections from `installed` (exclusive) to `remote` at `ref`."""
    from . import changelog
    sections = changelog.parse_changelog(fetch_remote_text(ref, "CHANGELOG.md"))
    return changelog.sections_between(sections, installed, remote)


def get_local_changelog_sections():
    """Every section of the installed CHANGELOG.md, newest first."""
    from . import changelog
    try:
        with open(os.path.join(get_addon_path(), "CHANGELOG.md"), encoding="utf-8") as f:
            return changelog.parse_changelog(f.read())
    except OSError:
        return []


def local_version_is_ahead(ref):
    """True only when this install's version is provably newer than `ref`.

    A local build ahead of the branch is normally unreleased work, and offering
    to "update" it would overwrite that with older code. Anything we cannot
    determine (offline, unparsable bl_info) returns False so the usual commit
    check still applies.
    """
    global LOCAL_ADDON_VERSION, REMOTE_ADDON_VERSION

    LOCAL_ADDON_VERSION = get_local_addon_version()
    REMOTE_ADDON_VERSION = get_remote_addon_version(ref)
    if LOCAL_ADDON_VERSION is None or REMOTE_ADDON_VERSION is None:
        return False
    return LOCAL_ADDON_VERSION > REMOTE_ADDON_VERSION


def get_commit_message_by_sha(sha):
    """Get commit message for a specific SHA"""
    if not sha:
        return None
    try:
        response = requests.get(f"https://api.github.com/repos/{REPO}/commits/{sha}", timeout=10)
        response.raise_for_status()
        commit_data = response.json()
        commit_info = commit_data.get("commit", {})
        return commit_info.get("message", "No message")
    except Exception as e:
        print(f"Smash_ultimate_blender: Error fetching commit message for {sha}: {e}")
        return "Unknown message"


def _parse_commit_entry(commit_data):
    """Normalize a GitHub commit payload into a small dict for UI display."""
    commit_info = commit_data.get("commit", {})
    author_info = commit_info.get("author", {})
    message = commit_info.get("message", "No message")
    first_line = message.splitlines()[0] if message else "No message"
    return {
        "sha": commit_data.get("sha", "")[:8],
        "message": first_line,
        "full_message": message,
        "date": (author_info.get("date") or "")[:10],
        "author": author_info.get("name") or "Unknown",
    }


def _changelog_lines_from_commits(commits):
    """Flatten commit descriptions into clean lines for the update popup."""
    lines = []

    for commit in commits:
        full_message = (commit.get("full_message") or commit.get("message") or "").strip()
        if not full_message:
            continue

        raw_lines = []
        for raw_line in full_message.splitlines():
            line = raw_line.strip()
            if not line or line.lower().startswith("co-authored-by:"):
                continue
            raw_lines.append(line)

        if not raw_lines:
            continue

        # Prefer the commit body; fall back to the subject when there is no body.
        description_lines = raw_lines[1:] if len(raw_lines) > 1 else raw_lines
        for line in description_lines:
            if line.startswith(("- ", "* ", "• ")):
                line = line[2:].strip()
            if line:
                lines.append(line)

    return lines or ["No description available."]


def get_commit_comparison(base_sha, head_sha):
    if not base_sha or base_sha == head_sha:
        return {}
    try:
        response = requests.get(
            f"https://api.github.com/repos/{REPO}/compare/{base_sha}...{head_sha}",
            timeout=10,
        )
        response.raise_for_status()
        return response.json()
    except Exception as error:
        print(f"Smash_ultimate_blender: Could not compare commits: {error}")
        return {}


def check_for_newer_version(channel=None):
    """Check main by version and dev by commit. Background callers pass a channel snapshot."""
    global UPDATE_STATUS, UPDATE_AVAILABLE, UPDATE_CHANNEL, UPDATE_CHECK_ERROR, RETURNING_TO_STABLE
    global LATEST_COMMIT_SHA, LATEST_COMMIT_MESSAGE, LATEST_COMMIT_DATE, CURRENT_COMMIT_SHA
    global CURRENT_COMMIT_MESSAGE, PENDING_UPDATE_COMMITS, PENDING_CHANGELOG_SECTIONS
    global LOCAL_VERSION_AHEAD, UPDATE_BLENDER_COMPATIBLE, REMOTE_ADDON_VERSION, REMOTE_BLENDER_REQUIREMENT

    channel = channel or selected_update_channel()
    UPDATE_STATUS = "checking"
    UPDATE_CHANNEL = channel
    UPDATE_AVAILABLE = UPDATE_CHECK_ERROR = RETURNING_TO_STABLE = LOCAL_VERSION_AHEAD = False
    LATEST_COMMIT_SHA = LATEST_COMMIT_MESSAGE = LATEST_COMMIT_DATE = None
    REMOTE_ADDON_VERSION = REMOTE_BLENDER_REQUIREMENT = None
    UPDATE_BLENDER_COMPATIBLE = True
    PENDING_CHANGELOG_SECTIONS = []
    PENDING_UPDATE_COMMITS = []
    cleanup_old_binaries()

    try:
        response = requests.get(f"https://api.github.com/repos/{REPO}/commits/{channel}", timeout=10)
        response.raise_for_status()
        commit_data = response.json()
        latest_sha = commit_data["sha"]
        if not latest_sha:
            raise ValueError("Missing branch commit SHA")
        head = _parse_commit_entry(commit_data)
        LATEST_COMMIT_SHA, LATEST_COMMIT_MESSAGE, LATEST_COMMIT_DATE = latest_sha, head["full_message"], head["date"]
        CURRENT_COMMIT_SHA = load_current_commit_sha()
        CURRENT_COMMIT_MESSAGE = get_commit_message_by_sha(CURRENT_COMMIT_SHA)

        LOCAL_VERSION_AHEAD = local_version_is_ahead(latest_sha)
        UPDATE_BLENDER_COMPATIBLE = blender_meets_requirement(REMOTE_BLENDER_REQUIREMENT)
        if LOCAL_ADDON_VERSION is None or REMOTE_ADDON_VERSION is None:
            UPDATE_CHECK_ERROR = True
            return

        comparison = {}
        if channel == STABLE_CHANNEL:
            if installed_update_channel() == DEV_CHANNEL:
                if CURRENT_COMMIT_SHA == latest_sha:
                    save_installed_update_channel(STABLE_CHANNEL)
                    return
                RETURNING_TO_STABLE = True
            elif REMOTE_ADDON_VERSION <= LOCAL_ADDON_VERSION:
                return
        else:
            if LOCAL_VERSION_AHEAD or CURRENT_COMMIT_SHA == latest_sha:
                return
            comparison = get_commit_comparison(CURRENT_COMMIT_SHA, latest_sha)
            if comparison.get("status") in {"behind", "identical"}:
                return

        PENDING_CHANGELOG_SECTIONS = get_pending_changelog_sections(
            latest_sha, LOCAL_ADDON_VERSION, REMOTE_ADDON_VERSION
        )
        if not PENDING_CHANGELOG_SECTIONS:
            if channel == STABLE_CHANNEL and not RETURNING_TO_STABLE:
                comparison = get_commit_comparison(CURRENT_COMMIT_SHA, latest_sha)
            PENDING_UPDATE_COMMITS = [
                _parse_commit_entry(commit) for commit in reversed(comparison.get("commits", []))
            ] or [head]
        UPDATE_AVAILABLE = True
    except Exception as error:
        UPDATE_CHECK_ERROR = True
        print(f"Smash_ultimate_blender: Could not check the {channel} channel: {error}")
    finally:
        UPDATE_STATUS = "idle"

def _version_text(version):
    return ".".join(str(part) for part in version) if version else "?"


_check_thread = None


def start_background_check(on_done=None):
    """Run check_for_newer_version off the main thread so startup never waits on the network.

    `on_done` runs on the main thread (from a Blender timer) once the check ends.
    """
    global _check_thread, UPDATE_STATUS
    if _check_thread is not None and _check_thread.is_alive():
        return False

    channel = selected_update_channel()
    UPDATE_STATUS = "checking"

    def worker():
        try:
            check_for_newer_version(channel)
        except Exception as e:
            print(f"Smash_ultimate_blender: Update check failed: {e}")

    def poll():
        global _check_thread
        if thread.is_alive():
            return 0.5
        if _check_thread is not thread:
            return None
        _check_thread = None
        if channel != selected_update_channel():
            start_background_check(on_done)
            return None
        redraw_all_areas()
        if on_done is not None:
            try:
                on_done()
            except Exception as e:
                print(f"Smash_ultimate_blender: Update notification failed: {e}")
        return None

    thread = threading.Thread(target=worker, name="sub_update_check", daemon=True)
    _check_thread = thread
    thread.start()
    bpy.app.timers.register(poll, first_interval=0.5, persistent=True)
    return True


def redraw_all_areas():
    try:
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                area.tag_redraw()
    except Exception:
        pass


def get_addon_path():
    """Get the path to the current addon directory"""
    return os.path.dirname(os.path.dirname(os.path.dirname(__file__)))

def cleanup_old_binaries():
    """Delete files an earlier update set aside (a DLL that was still loaded, for one)."""
    try:
        remove_leftovers(Path(get_addon_path()))
    except Exception as e:
        print(f"Smash_ultimate_blender: Error during update cleanup: {e}")


def update_download_url(sha):
    """The archive of exactly the commit that was checked, not whatever the branch is at by now."""
    return f"https://github.com/{REPO}/archive/{sha}.zip"


def install_update(download_path, *, commit_sha=None, channel=None):
    """Install a downloaded update; returns an error message, or None when it worked.

    Plain file I/O, so the download thread may call it.
    """
    try:
        installed, removed = install_archive(Path(download_path), Path(get_addon_path()))
    except InstallError as e:
        return str(e)
    print(f"Smash_ultimate_blender: Installed {installed} files, removed {removed}")
    if commit_sha and channel:
        save_current_commit_sha(commit_sha)
        save_installed_update_channel(channel)
    try:
        os.remove(download_path)
    except OSError:
        pass
    return None

def restart_blender_after_update():
    """Standalone function to restart Blender after update"""
    try:
        # Get current blend file path
        current_file = bpy.data.filepath
        
        # Get Blender executable path
        blender_exe = bpy.app.binary_path
        
        # Build command
        if current_file:
            cmd = [blender_exe, current_file]
        else:
            cmd = [blender_exe]
        
        # Start new Blender instance
        if platform.system() == "Windows":
            subprocess.Popen(cmd, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        else:
            subprocess.Popen(cmd, start_new_session=True)
        
        # Quit current instance
        bpy.ops.wm.quit_blender()
        
    except Exception as e:
        print(f"Error restarting Blender: {e}")
    
    return None  # Don't reschedule the timer

def download_update_with_progress(url, destination, progress_callback=None):
    """Download file with progress tracking"""
    try:
        response = requests.get(url, stream=True, timeout=30)
        response.raise_for_status()
        
        total_size = int(response.headers.get('content-length', 0))
        downloaded = 0
        
        with open(destination, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)
                    if progress_callback:
                        if total_size > 0:
                            progress = downloaded / total_size
                        else:
                            # If we don't know total size, show progress based on chunks downloaded
                            progress = min(0.95, downloaded / (8192 * 100))  # Estimate based on chunks
                        progress_callback(progress)
        
        # Ensure we show 100% when complete
        if progress_callback:
            progress_callback(1.0)
        
        return True
    except Exception as e:
        print(f"Error downloading update: {e}")
        return False

class SUB_OP_download_update(Operator):
    """Download and install the latest update (non-blocking)"""
    bl_idname = "sub.download_update"
    bl_label = "Download & Install Update"
    bl_description = "Download and install the latest version of the plugin, then restart Blender"

    _thread = None
    _error = None
    _success = False
    _progress = 0.0
    _stage = "idle"  # idle, downloading, installing, done, error
    _download_path = None
    _context = None
    _timer = None
    offered_commit: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    offered_channel: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        # Blender restarts after installing, and that restart quits without
        # prompting, so offer a save before any unsaved work is lost.
        if update_is_available():
            self.offered_commit = LATEST_COMMIT_SHA
            self.offered_channel = UPDATE_CHANNEL
        if bpy.data.is_dirty or (update_is_available() and RETURNING_TO_STABLE):
            return context.window_manager.invoke_props_dialog(
                self,
                title="Install Stable Build" if RETURNING_TO_STABLE else "Unsaved Changes",
                confirm_text="Update Without Saving" if bpy.data.is_dirty else "Install Stable",
            )
        return self.execute(context)

    def draw(self, context):
        layout = self.layout
        layout.label(text="Blender restarts after the update.", icon='ERROR')
        if RETURNING_TO_STABLE:
            layout.label(text="The stable build replaces the installed Dev build.")
        if bpy.data.is_dirty:
            layout.label(text="Unsaved changes in this file will be lost.")
            layout.operator("wm.save_mainfile", text="Save File First", icon='FILE_TICK')

    def execute(self, context):
        global UPDATE_STATUS, UPDATE_DOWNLOAD_PROGRESS

        if not update_is_available() or not LATEST_COMMIT_SHA:
            self.report({'ERROR'}, "No update available")
            return {'CANCELLED'}
        if self.offered_commit and (self.offered_commit, self.offered_channel) != (LATEST_COMMIT_SHA, UPDATE_CHANNEL):
            self.report({'ERROR'}, "The offered update changed. Review the current update and try again.")
            return {'CANCELLED'}
        if not UPDATE_BLENDER_COMPATIBLE:
            self.report({'ERROR'}, f"This update requires Blender {_version_text(REMOTE_BLENDER_REQUIREMENT)} or newer")
            return {'CANCELLED'}
        if UPDATE_STATUS in {"checking", "downloading", "installing", "ready_to_restart"}:
            self.report({'WARNING'}, "An update is already in progress")
            return {'CANCELLED'}

        UPDATE_STATUS = "downloading"
        UPDATE_DOWNLOAD_PROGRESS = 0.0
        self._stage = "downloading"
        self._progress = 0.0
        self._error = None
        self._success = False
        self._context = context
        self._download_path = None

        # Create temporary directory for download
        temp_dir = tempfile.mkdtemp()
        download_path = os.path.join(temp_dir, "update.zip")
        self._download_path = download_path

        def progress_callback(progress):
            try:
                # Update progress from background thread
                self._progress = progress
                global UPDATE_DOWNLOAD_PROGRESS
                UPDATE_DOWNLOAD_PROGRESS = progress
                # Note: UI updates will be handled by the modal timer on the main thread
            except Exception as e:
                print(f"Error in progress callback: {e}")

        # Only plain file and network I/O on this thread: the modal timer below
        # reads _stage and does everything that touches Blender.
        commit_sha, channel = LATEST_COMMIT_SHA, UPDATE_CHANNEL
        url = update_download_url(commit_sha)
        def thread_func():
            try:
                if not download_update_with_progress(url, download_path, progress_callback):
                    self._error = "Failed to download update"
                    self._stage = "error"
                    return
                self._stage = "installing"
                error = install_update(download_path, commit_sha=commit_sha, channel=channel)
                if error is None:
                    self._success = True
                    self._stage = "done"
                else:
                    self._error = error
                    self._stage = "error"
            except Exception as e:
                self._error = str(e)
                self._stage = "error"

        # Start background thread
        self._thread = threading.Thread(target=thread_func)
        self._thread.start()
        # Add a timer to poll for progress - increased frequency for smoother updates
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.1, window=context.window)
        wm.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        wm = context.window_manager
        if event.type == 'TIMER':
            # Update progress
            global UPDATE_DOWNLOAD_PROGRESS, UPDATE_STATUS
            UPDATE_DOWNLOAD_PROGRESS = self._progress
            if self._stage == "downloading":
                UPDATE_STATUS = "downloading"
            elif self._stage == "installing":
                UPDATE_STATUS = "installing"
            elif self._stage == "done":
                UPDATE_STATUS = "ready_to_restart"
                wm.event_timer_remove(self._timer)
                self.report({'INFO'}, "Update installed successfully. Restarting Blender...")
                shutil.rmtree(os.path.dirname(self._download_path), ignore_errors=True)
                bpy.app.timers.register(restart_blender_after_update, first_interval=1.0)
                return {'FINISHED'}
            elif self._stage == "error":
                UPDATE_STATUS = "idle"
                wm.event_timer_remove(self._timer)
                self.report({'ERROR'}, f"Update failed: {self._error}")
                # Clean up temp dir if needed
                try:
                    if self._download_path:
                        temp_dir = os.path.dirname(self._download_path)
                        if os.path.exists(temp_dir):
                            shutil.rmtree(temp_dir)
                except Exception:
                    pass
                return {'CANCELLED'}
            
            # Force UI redraw to update progress bar
            for area in context.screen.areas:
                area.tag_redraw()
        return {'PASS_THROUGH'}

class SUB_OP_install_update(Operator):
    """Install an update that has already been downloaded."""
    bl_idname = "sub.install_update"
    bl_label = "Install Downloaded Update"
    bl_description = "Install an already downloaded update. Download & Install Update does this for you"
    
    def execute(self, context):
        global UPDATE_STATUS

        download_path = getattr(context.scene, 'sub_updater_download_path', None)
        if not download_path or not os.path.exists(download_path):
            self.report({'ERROR'}, "No downloaded update found")
            return {'CANCELLED'}

        UPDATE_STATUS = "installing"
        error = install_update(download_path)
        UPDATE_STATUS = "idle"
        if error is not None:
            self.report({'ERROR'}, f"Failed to install update: {error}")
            return {'CANCELLED'}
        self.report({'INFO'}, "Update installed successfully. Restarting Blender...")
        bpy.app.timers.register(restart_blender_after_update, first_interval=1.0)
        return {'FINISHED'}

class SUB_OP_restart_blender(Operator):
    """Restart Blender to complete the update"""
    bl_idname = "sub.restart_blender"
    bl_label = "Restart Blender"
    bl_description = "Restart Blender to complete the update process"
    
    def execute(self, context):
        # Get current blend file path
        current_file = bpy.data.filepath
        
        # Restart Blender with a more robust approach
        try:
            # Get Blender executable path
            blender_exe = bpy.app.binary_path
            
            # Build command
            if current_file:
                cmd = [blender_exe, current_file]
            else:
                cmd = [blender_exe]
            
            # Start new Blender instance
            if platform.system() == "Windows":
                # On Windows, use CREATE_NEW_PROCESS_GROUP to prevent inheriting signals
                subprocess.Popen(cmd, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
            else:
                # On Unix-like systems
                subprocess.Popen(cmd, start_new_session=True)
            
            # Quit current instance
            bpy.ops.wm.quit_blender()
            
        except Exception as e:
            print(f"Error restarting Blender: {e}")
            self.report({'ERROR'}, f"Failed to restart Blender: {str(e)}")
            return {'CANCELLED'}
        
        return {'FINISHED'}
    
    def invoke(self, context, event):
        if bpy.data.is_dirty:
            return context.window_manager.invoke_props_dialog(self)
        return self.execute(context)
    
    def draw(self, context):
        layout = self.layout
        layout.label(text="Current file has unsaved changes!")
        layout.label(text="Save before restarting?")
        layout.operator("wm.save_mainfile", text="Save and Continue")

def pending_update_notes():
    """The pending update's notes as [(heading, [lines])], newest version first.

    CHANGELOG.md sections when available, otherwise the commit-message fallback.
    """
    from .changelog import format_version
    if PENDING_CHANGELOG_SECTIONS:
        return [
            (f"v{format_version(section.version)}" + (f"  ({section.date})" if section.date else ""),
             section.notes or ["No notes for this version."])
            for section in PENDING_CHANGELOG_SECTIONS
        ]
    commits = PENDING_UPDATE_COMMITS
    if not commits and LATEST_COMMIT_MESSAGE:
        commits = [{"message": LATEST_COMMIT_MESSAGE.splitlines()[0], "full_message": LATEST_COMMIT_MESSAGE}]
    if not commits:
        return []
    return [("Recent changes", _changelog_lines_from_commits(commits))]


class SUB_OP_view_update_changelog(Operator):
    """Show the patch notes included in the pending update"""
    bl_idname = "sub.view_update_changelog"
    bl_label = "Update Changelog"
    bl_description = "Show the patch notes for every version included in this update"

    def execute(self, context):
        return {'FINISHED'}

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(
            self, width=520, title=f"What's new in v{_version_text(REMOTE_ADDON_VERSION)}")

    def draw(self, context):
        from .ui import draw_notes
        layout = self.layout
        draw_notes(layout, pending_update_notes(), max_lines=40)
        row = layout.row()
        ref = LATEST_COMMIT_SHA if update_is_available() else selected_update_channel()
        row.operator("wm.url_open", text="Full Changelog Online", icon='URL').url = changelog_url(ref)
        row.template_popup_confirm("", cancel_text="Close")


class SUB_OP_check_for_updates(Operator):
    """Manually check for updates"""
    bl_idname = "sub.check_for_updates"
    bl_label = "Check for Updates"
    bl_description = "Check GitHub for a newer version of the plugin"

    def execute(self, context):
        if UPDATE_STATUS in {"checking", "downloading", "installing", "ready_to_restart"}:
            self.report({'INFO'}, "An update check or install is already in progress")
            return {'CANCELLED'}
        check_for_newer_version()
        redraw_all_areas()

        if update_is_available():
            action = "Stable build available" if RETURNING_TO_STABLE else "Update available"
            message = f"{action}: v{_version_text(REMOTE_ADDON_VERSION)} ({UPDATE_CHANNEL})"
            if not UPDATE_BLENDER_COMPATIBLE:
                message += f" (requires Blender {_version_text(REMOTE_BLENDER_REQUIREMENT)}+)"
            self.report({'INFO'}, message)
        elif UPDATE_CHECK_ERROR:
            self.report({'WARNING'}, f"Could not check the {selected_update_channel()} channel")
        elif LOCAL_VERSION_AHEAD and LOCAL_ADDON_VERSION and REMOTE_ADDON_VERSION:
            self.report(
                {'INFO'},
                f"This install (v{_version_text(LOCAL_ADDON_VERSION)}) is newer than "
                f"the published v{_version_text(REMOTE_ADDON_VERSION)}",
            )
        else:
            self.report({'INFO'}, "No updates available")

        return {'FINISHED'}

# Register properties for the scene
def register_properties():
    bpy.types.Scene.sub_updater_download_path = StringProperty(
        name="Download Path",
        description="Path to downloaded update file",
        default=""
    )

def unregister_properties():
    if hasattr(bpy.types.Scene, 'sub_updater_download_path'):
        del bpy.types.Scene.sub_updater_download_path
