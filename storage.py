"""Where the website reads and saves its files: local disk, a GitHub repo, or memory (demo)."""
import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional


class StorageError(Exception):
    pass


class LocalStore:
    """Files in this checkout. Used when running the app on your own computer."""
    description = "fitxers locals"

    def __init__(self, root: str):
        self.root = Path(root)

    def read(self, path: str) -> Optional[str]:
        file = self.root / path
        return file.read_text(encoding="utf-8") if file.exists() else None

    def write(self, path: str, text: str, message: str) -> None:
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")


class MemoryStore:
    """Demo mode: starts from given files, keeps edits only while the page is open."""
    description = "mode demo (no es desa res)"

    def __init__(self, files: dict):
        self.files = dict(files)

    def read(self, path: str) -> Optional[str]:
        return self.files.get(path)

    def write(self, path: str, text: str, message: str) -> None:
        self.files[path] = text


class GitHubStore:
    """Files in a (private) GitHub repo, read and committed through the GitHub API."""
    description = "GitHub"

    def __init__(self, token: str, repo: str, branch: str = "main"):
        self.token = token
        self.repo = repo
        self.branch = branch
        self.description = f"GitHub ({repo}, branca {branch})"

    def _request(self, method: str, path: str, body: Optional[dict] = None):
        url = f"https://api.github.com/repos/{self.repo}/contents/{urllib.parse.quote(path)}"
        if method == "GET":
            url += "?" + urllib.parse.urlencode({"ref": self.branch})
        req = urllib.request.Request(
            url,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "amic-invisible-app",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 404 and method == "GET":
                return None
            raise StorageError(f"GitHub ha respost {e.code} per a {path}: {e.reason}") from e
        except urllib.error.URLError as e:
            raise StorageError(f"No s'ha pogut connectar amb GitHub: {e.reason}") from e

    def _get(self, path: str):
        return self._request("GET", path)

    def read(self, path: str) -> Optional[str]:
        data = self._get(path)
        if data is None:
            return None
        return base64.b64decode(data["content"]).decode("utf-8")

    def write(self, path: str, text: str, message: str) -> None:
        current = self._get(path)  # fresh sha, so we never overwrite a newer commit blindly
        body = {
            "message": message,
            "content": base64.b64encode(text.encode("utf-8")).decode(),
            "branch": self.branch,
        }
        if current is not None:
            body["sha"] = current["sha"]
        self._request("PUT", path, body)
