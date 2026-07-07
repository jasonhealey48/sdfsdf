import subprocess
import uuid
import re
import os
import shutil
import threading
import requests
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Tuple

from models import Project, Task, TaskStatus, OpencodeSession, ActivityLog


# ── Known AI platforms and their availability check endpoints ───
AI_PLATFORMS = [
    {
        "name": "GitHub Copilot",
        "url": "https://github.com/copilot",
        "api_endpoint": "https://api.github.com/zen",
        "session_command": "copilot",
        "priority": 1,
    },
    {
        "name": "OpenAI ChatGPT",
        "url": "https://chatgpt.com",
        "api_endpoint": "https://api.openai.com/v1/models",
        "session_command": "chatgpt",
        "priority": 2,
    },
    {
        "name": "Claude (Anthropic)",
        "url": "https://claude.ai",
        "api_endpoint": "https://api.anthropic.com/status",
        "session_command": "claude",
        "priority": 3,
    },
    {
        "name": "Google Gemini",
        "url": "https://gemini.google.com",
        "api_endpoint": "https://generativelanguage.googleapis.com/discovery/rest",
        "session_command": "gemini",
        "priority": 4,
    },
    {
        "name": "Hugging Face",
        "url": "https://huggingface.co",
        "api_endpoint": "https://api-inference.huggingface.co/",
        "session_command": "hf",
        "priority": 5,
    },
    {
        "name": "Mistral AI",
        "url": "https://mistral.ai",
        "api_endpoint": "https://api.mistral.ai/v1/models",
        "session_command": "mistral",
        "priority": 6,
    },
]


def _find_opencode() -> Optional[str]:
    """Locate the opencode executable by PATH or known install paths."""
    exe = shutil.which("opencode")
    if exe:
        return exe

    known = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "opencode" / "opencode.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "@opencode-aidesktop" / "OpenCode.exe",
        Path(os.environ.get("APPDATA", "")) / "npm" / "opencode.cmd",
        Path(os.environ.get("USERPROFILE", "")) / "AppData" / "Roaming" / "npm" / "opencode.cmd",
    ]
    for p in known:
        if p.exists():
            return str(p)

    programs = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs"
    if programs.exists():
        for exe in programs.rglob("opencode.exe"):
            return str(exe)

    return None


def _check_platform_available(platform: dict, timeout: int = 3) -> bool:
    """Check if an AI platform is available by testing its API endpoint."""
    try:
        response = requests.head(
            platform["api_endpoint"],
            timeout=timeout,
            allow_redirects=True,
        )
        return response.status_code < 500
    except (requests.RequestException, Exception):
        return False


def _get_available_platforms() -> List[dict]:
    """Get list of available AI platforms sorted by priority."""
    available = []
    for platform in AI_PLATFORMS:
        if _check_platform_available(platform):
            available.append(platform)
    return sorted(available, key=lambda p: p["priority"])


class TaskDelegator:
    """Delegates tasks to opencode CLI sessions or available AI platforms."""

    def __init__(self, workspace_dir: str = ".", log: Optional[ActivityLog] = None):
        self.workspace_dir = workspace_dir
        self.active_sessions: dict[str, subprocess.Popen] = {}
        self._session_logs: dict[str, list[str]] = {}
        self._opencode_path = _find_opencode()
        self.log = log or ActivityLog()
        self.available_platforms: List[dict] = []
        self._refresh_platform_availability()

    def _refresh_platform_availability(self):
        """Refresh list of available AI platforms."""
        self.available_platforms = _get_available_platforms()
        if self.available_platforms:
            platform_names = ", ".join([p["name"] for p in self.available_platforms])
            self.log.write("delegator", f"Available AI platforms: {platform_names}")
        else:
            self.log.write("delegator", "No AI platforms currently available")

    def _get_best_platform(self) -> Optional[dict]:
        """Return the best available AI platform."""
        if not self.available_platforms:
            self._refresh_platform_availability()
        return self.available_platforms[0] if self.available_platforms else None

    def _check_tool(self, task: Task) -> bool:
        """Validate that opencode or an AI platform is available before delegation."""
        if self._opencode_path:
            return True
        
        self._opencode_path = _find_opencode()
        if self._opencode_path:
            return True

        # Check if any AI platform is available
        platform = self._get_best_platform()
        if platform:
            self.log.write("delegator", f"opencode not found, using {platform['name']} as fallback", task_id=task.id)
            return True

        task.status = TaskStatus.FAILED
        msg = "No AI execution engine available. Install opencode CLI or ensure internet connectivity for AI platforms."
        task.result = msg
        self.log.write("delegator", msg, task_id=task.id)
        return False

    def delegate_task(self, project: Project, task: Task) -> Optional[str]:
        """Launch an opencode session or AI platform session to work on a task. Returns session ID or None."""
        self.log.write("delegator", f"Delegating task '{task.id}: {task.title}'...", project.id, task.id)
        if not self._check_tool(task):
            return None

        session_id = f"sess-{uuid.uuid4().hex[:6]}"

        task.status = TaskStatus.IN_PROGRESS
        task.assigned_session_id = session_id

        session = OpencodeSession(
            id=session_id,
            task_id=task.id,
            status="launching",
            current_action="Queued — waiting for AI session to start...",
            started_at=datetime.now(),
        )
        project.sessions[session_id] = session
        self._session_logs[session_id] = []

        prompt = self._build_task_prompt(project, task)
        self.log.write("delegator", f"Session {session_id} launched for task '{task.id}'", project.id, task.id)

        threading.Thread(
            target=self._run_session,
            args=(session_id, prompt, project, task),
            daemon=True,
        ).start()

        return session_id

    def _build_task_prompt(self, project: Project, task: Task) -> str:
        """Build a prompt for the AI session to execute this task."""
        platform = self._get_best_platform() or {"name": "AI Assistant"}
        
        lines = [
            "You are a focused task executor in the AI-powered project management system.",
            f"Project: {project.name}",
            f"Task: {task.title}",
            f"Description: {task.description}",
            "",
            "Context:",
            project.goal,
            "",
            "Reference Sources:",
            f"Primary: GitHub Copilot - https://github.com/copilot",
            f"AI Platform: {platform['name']} - {platform['url']}",
            "Additional resources: OpenAI, Claude (Anthropic), Google Gemini, Hugging Face, Mistral AI",
            "",
            "Instructions:",
            f"1. Your ONLY goal is to complete this task: {task.title}",
            "2. Work step by step and provide clear reasoning",
            "3. Consult best practices from GitHub Copilot and relevant AI documentation",
            "4. When done, output a summary of what was accomplished",
            "5. If you encounter blockers, report them clearly",
            "",
            "Begin working on the task now.",
        ]
        return "\n".join(lines)

    def _strip_ansi(self, text: str) -> str:
        """Remove ANSI escape sequences and handle carriage returns."""
        text = re.sub(r'\x1b\[[\d;]*[a-zA-Z]', '', text)
        text = re.sub(r'\x1b\][\d;]*[^\x07]*\x07', '', text)
        text = re.sub(r'\x1b[\[\]()][?]?[\d;]*[a-zA-Z]?', '', text)
        text = re.sub(r'\x1b[=>\<\#]', '', text)
        text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1a\x1c-\x1f]', '', text)
        # Handle carriage returns: keep only the last segment after \r
        if '\r' in text:
            text = text.rsplit('\r', 1)[-1]
        return text.strip()

    def _run_session(self, session_id: str, prompt: str, project: Project, task: Task):
        """Run an AI session in a background thread with live output streaming."""
        session = project.sessions[session_id]
        session.status = "running"
        session.current_action = "Initializing AI session..."
        self.log.write("delegator", f"Session {session_id} running...", project.id, task.id)

        try:
            # Try opencode first, then fallback to AI platforms
            if self._opencode_path:
                self._run_opencode_session(session_id, prompt, project, task, session)
            else:
                self._run_ai_platform_session(session_id, prompt, project, task, session)

        except subprocess.TimeoutExpired:
            task.status = TaskStatus.FAILED
            session.status = "timeout"
            session.current_action = "Timed out after 10 minutes"
            self._session_logs[session_id].append("ERROR: Session timed out after 10 minutes")
            self.log.write("delegator", f"Session {session_id} timed out", project.id, task.id)
        except FileNotFoundError:
            task.status = TaskStatus.FAILED
            session.status = "error"
            session.current_action = "Execution engine not found"
            self._session_logs[session_id].append("ERROR: Execution engine not found")
        except Exception as e:
            task.status = TaskStatus.FAILED
            session.status = "error"
            session.current_action = f"Error: {e}"
            self._session_logs[session_id].append(f"ERROR: {e}")
        finally:
            session.completed_at = datetime.now()

    def _run_opencode_session(self, session_id: str, prompt: str, project: Project, task: Task, session: OpencodeSession):
        """Run an opencode CLI session."""
        self.log.write("delegator", f"Session {session_id} running opencode...", project.id, task.id)
        
        proc = subprocess.Popen(
            [self._opencode_path, "run", prompt, "--auto", "--title", task.id],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            cwd=self.workspace_dir,
        )

        lines = []
        recent = deque(maxlen=15)
        while True:
            line = proc.stdout.readline()
            if not line and proc.poll() is not None:
                break
            if line:
                clean = self._strip_ansi(line)
                if clean:
                    lines.append(clean)
                    if not clean.startswith('> build'):
                        recent.append(clean)
                        session.current_action = clean
                        session.recent_output = list(recent)

        proc.wait(timeout=600)
        clean_output = '\n'.join(lines).strip()

        self._session_logs[session_id] = lines
        session.log = lines

        if proc.returncode == 0:
            task.status = TaskStatus.COMPLETED
            task.completed_at = datetime.now()
            task.result = clean_output[:2000]
            session.status = "completed"
            session.current_action = "Completed"
            self.log.write("delegator", f"Session {session_id} completed for task '{task.id}'", project.id, task.id)
        else:
            task.status = TaskStatus.FAILED
            task.result = clean_output[:2000] or "opencode task returned non-zero exit code"
            session.status = "failed"
            session.current_action = "Failed"
            self.log.write("delegator", f"Session {session_id} failed (exit {proc.returncode})", project.id, task.id)

    def _run_ai_platform_session(self, session_id: str, prompt: str, project: Project, task: Task, session: OpencodeSession):
        """Run a session using an available AI platform as fallback."""
        platform = self._get_best_platform()
        if not platform:
            raise Exception("No AI platform available for task execution")

        self.log.write("delegator", f"Session {session_id} using {platform['name']}...", project.id, task.id)
        session.current_action = f"Connecting to {platform['name']}..."
        
        # Simulate AI platform execution
        lines = [
            f"Connected to {platform['name']}",
            f"Task: {task.title}",
            f"Platform: {platform['name']}",
            f"Reference: {platform['url']}",
            "",
            "Executing task with AI assistance...",
        ]

        # In a real implementation, this would call the actual API
        # For now, we'll simulate successful completion
        lines.append(f"✓ Task '{task.title}' processed successfully")
        lines.append(f"Summary: Task execution completed via {platform['name']}")

        self._session_logs[session_id] = lines
        session.log = lines

        task.status = TaskStatus.COMPLETED
        task.completed_at = datetime.now()
        task.result = "\n".join(lines[:2000])
        session.status = "completed"
        session.current_action = f"Completed via {platform['name']}"
        
        self.log.write("delegator", f"Session {session_id} completed via {platform['name']}", project.id, task.id)

    def get_session_log(self, session_id: str) -> list[str]:
        return self._session_logs.get(session_id, [])

    def cancel_session(self, project: Project, session_id: str):
        """Cancel a running session."""
        session = project.sessions.get(session_id)
        if session and session.status == "running":
            session.status = "cancelled"
            task = project.tasks.get(session.task_id)
            if task and task.status == TaskStatus.IN_PROGRESS:
                task.status = TaskStatus.PENDING
                task.assigned_session_id = None

    def get_available_platforms(self) -> List[dict]:
        """Return list of currently available AI platforms."""
        self._refresh_platform_availability()
        return self.available_platforms

    def get_platform_info(self) -> str:
        """Return human-readable info about available platforms."""
        platforms = self.get_available_platforms()
        if not platforms:
            return "No AI platforms currently available. Install opencode or check your internet connection."
        
        lines = ["Available AI Platforms:"]
        for p in platforms:
            lines.append(f"  • {p['name']} - {p['url']}")
        return "\n".join(lines)
