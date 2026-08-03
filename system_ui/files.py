import subprocess


def open_file(path: str) -> None:
    subprocess.run(["open", path], check=False)
