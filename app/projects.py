"""Detect project type and local environment folders."""
import fnmatch
import os

# First match wins, in this order.
TYPES = [
    ("node", ["package.json"]),
    ("python", ["pyproject.toml", "requirements.txt", "setup.py"]),
    ("rust", ["Cargo.toml"]),
    ("go", ["go.mod"]),
    ("java", ["pom.xml", "build.gradle*"]),
    ("dotnet", ["*.sln", "*.csproj"]),
]


def detect(path: str) -> dict:
    try:
        names = os.listdir(path)
    except OSError:
        names = []
    project_type = next(
        (t for t, pats in TYPES if any(fnmatch.filter(names, p) for p in pats)), "unknown")
    return {
        "project_type": project_type,
        "has_venv": any(os.path.isdir(os.path.join(path, d)) for d in (".venv", "venv")),
        "has_node_modules": os.path.isdir(os.path.join(path, "node_modules")),
    }
