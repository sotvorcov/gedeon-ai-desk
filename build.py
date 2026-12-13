"""Run on Windows x64 with Python 3.12. Does not publish or install."""
import hashlib
import os
from pathlib import Path
import subprocess
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

root = Path(__file__).resolve().parent
os.chdir(root)
exe = "Gedeon-Ai-Setup.exe"
files = """00-START.txt 01-Setup.cmd 02-Desk.cmd 03-Voice-Setup.cmd CLI.txt
bridge.py desk.py digest.py language.py panel.py voice.py requirements.txt voice-requirements.txt""".split()


def write(z, name, data):
    z.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)


def package():
    import tempfile
    compiler = Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp)/"source.zip"
        with ZipFile(src, "w") as z:
            for name in files:
                path = Path("Windows")/name
                write(z, path.as_posix(), path.read_bytes())
        subprocess.run([str(compiler),"/nologo","/optimize+","/platform:x64","/codepage:65001",
                        "/r:System.IO.Compression.dll","/r:System.IO.Compression.FileSystem.dll",
                        "/resource:"+str(src)+",desk.zip","/out:"+str(Path(tmp)/exe),"Setup.cs"],check=True)
        with ZipFile("dist/04-Windows-Desk.zip","w") as z, ZipFile(src) as source:
            write(z,exe,(Path(tmp)/exe).read_bytes())
            for name in source.namelist():
                write(z,name,source.read(name))
    targets = sorted(Path("docs").glob("0[12]-*.pdf"))+[Path("dist/03-Agents.zip"),Path("dist/04-Windows-Desk.zip")]
    Path("SHA256SUMS.txt").write_bytes("".join(
        hashlib.sha256(f.read_bytes()).hexdigest()+"  "+f.as_posix()+"\n" for f in targets).encode())


if __name__ == "__main__":
    package()
