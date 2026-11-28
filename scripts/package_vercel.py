"""Build a source-only Vercel ZIP; never include keys, databases or user data."""
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent.parent
FILES = [
    'index.py', 'run.py', 'pyproject.toml', 'requirements.txt', 'vercel.json', 'README.md', 'LICENSE',
    '.python-version', '.vercelignore', '.gitignore', 'DEPLOY_VERCEL.md',
    'app/.env.example', 'app/__init__.py', 'app/public.py', 'app/config.py',
    'app/audio.py', 'app/coach.py', 'app/questions.py', 'app/question_bank.py',
    'app/assets/questions_q3_2026.json',
]

def package(destination=None):
    destination = Path(destination) if destination else ROOT / 'artifacts/ielts-vercel-ready.zip'
    destination.parent.mkdir(parents=True, exist_ok=True)
    sources = [(ROOT / name, name) for name in FILES]
    sources += [(path, path.relative_to(ROOT).as_posix()) for path in sorted((ROOT/'web').iterdir())
                if path.is_file() and path.suffix in {'.html','.js','.css','.svg'}]
    for path, name in sources:
        if not path.is_file():
            raise FileNotFoundError(name)
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path, name in sources:
            archive.write(path, name)
    return destination

if __name__ == '__main__':
    print(package())
