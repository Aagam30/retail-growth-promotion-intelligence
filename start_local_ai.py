"""Download the pinned local AI runtime and model, then start the browser companion."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
from urllib.request import urlopen
from urllib.error import URLError
import webbrowser
import zipfile

from local_ai import ROOT, DATA, PORT, URL


CACHE = ROOT / 'data' / 'local_ai'
ZIP = 'llama-b13435-bin-win-cpu-x64.zip'
ZIP_URL = f'https://github.com/ggml-org/llama.cpp/releases/download/b13435/{ZIP}'
ZIP_SHA = '370cb8d2d0c1735a5fb83eec6d4a6916f39566b9fbb864baee9f0d409b47189c'
GGUF = 'qwen2.5-1.5b-instruct-q4_k_m.gguf'
GGUF_URL = f'https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/{GGUF}?download=true'
GGUF_SHA = '6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e'
GGUF_SIZE = 1117320736
CHUNK_SIZE = 32 * 1024 * 1024
WEB = f'http://127.0.0.1:{PORT}/'


def sha256(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def status(message):
    print(message, flush=True)
    temporary = CACHE / 'status.tmp'
    temporary.write_text(json.dumps({'message': message}), encoding='utf-8')
    temporary.replace(CACHE / 'status.json')


def download_zip(path):
    if path.is_file() and sha256(path) == ZIP_SHA:
        return
    status('Downloading local AI runtime (28 MB)…')
    subprocess.run(['curl.exe', '--fail', '--location', '--retry', '3', '--output', str(path), ZIP_URL], check=True)
    if sha256(path) != ZIP_SHA:
        raise RuntimeError('Runtime checksum did not match. Please restart the launcher.')


def download_range(start, end):
    part = CACHE / f'model-{start}-{end}.part'
    size = end - start + 1
    if part.is_file() and part.stat().st_size == size:
        return part
    subprocess.run(['curl.exe', '--silent', '--show-error', '--fail', '--location', '--retry', '3',
                    '--range', f'{start}-{end}', '--max-time', '600', '--output', str(part), GGUF_URL], check=True)
    if part.stat().st_size != size:
        raise RuntimeError(f'Incomplete model section {start}-{end}. Restart to resume.')
    return part


def download_model(path):
    if path.is_file() and path.stat().st_size == GGUF_SIZE:
        if sha256(path) == GGUF_SHA:
            return
        raise RuntimeError(f'Model checksum failed. Remove {path.name} from data/local_ai and retry.')
    # Each completed range can be reused if the first launch is interrupted.
    prefix = path.stat().st_size if path.exists() else 0
    if prefix > GGUF_SIZE:
        raise RuntimeError('Unexpected model file size.')
    ranges = [(start, min(start + CHUNK_SIZE, GGUF_SIZE) - 1) for start in range(prefix, GGUF_SIZE, CHUNK_SIZE)]
    completed = prefix
    status(f'Downloading local model ({100 * completed / GGUF_SIZE:.0f}% of 1.1 GB)…')
    with ThreadPoolExecutor(max_workers=12) as pool:
        tasks = {pool.submit(download_range, start, end): (start, end) for start, end in ranges}
        for task in as_completed(tasks):
            part = task.result()
            completed += part.stat().st_size
            status(f'Downloading local model ({100 * completed / GGUF_SIZE:.0f}% of 1.1 GB)…')
    status('Verifying downloaded model…')
    # Assemble in a new file so interruption cannot damage the downloaded prefix.
    assembled = CACHE / f'{GGUF}.assembled'
    with assembled.open('wb') as target:
        if prefix:
            with path.open('rb') as source:
                shutil.copyfileobj(source, target)
        for start, end in ranges:
            with (CACHE / f'model-{start}-{end}.part').open('rb') as source:
                shutil.copyfileobj(source, target)
    if sha256(assembled) != GGUF_SHA:
        raise RuntimeError('Model checksum did not match. Downloaded sections require a fresh download.')
    assembled.replace(path)
    for start, end in ranges:
        (CACHE / f'model-{start}-{end}.part').unlink()


def is_ready(url):
    try:
        with urlopen(url, timeout=2) as result:
            return result.status == 200
    except (URLError, TimeoutError):
        return False


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    if is_ready(WEB):
        if not args.no_browser:
            webbrowser.open(WEB)
        return
    for name in ('promotion_events.csv', 'promotion_weekly.csv'):
        if not (DATA / name).is_file():
            raise SystemExit(f'Missing {name}. Run analyze_promotion_category.py first.')
    CACHE.mkdir(parents=True, exist_ok=True)
    children = []
    token = secrets.token_urlsafe(32)
    web_env = dict(os.environ, PROMOTION_AI_TOKEN=token)
    with (CACHE / 'web.log').open('a', encoding='utf-8') as web_log, (CACHE / 'model.log').open('a', encoding='utf-8') as model_log:
        try:
            status('Preparing local GenAI…')
            children.append(subprocess.Popen([sys.executable, str(ROOT / 'local_ai.py')], stdout=web_log, stderr=web_log,
                                             creationflags=subprocess.CREATE_NO_WINDOW, env=web_env))
            for _ in range(30):
                if is_ready(WEB):
                    break
                time.sleep(0.3)
            if not args.no_browser:
                webbrowser.open(WEB)
            runtime = CACHE / 'runtime' / 'llama-server.exe'
            if not runtime.is_file():
                archive = CACHE / ZIP
                download_zip(archive)
                with zipfile.ZipFile(archive) as source:
                    source.extractall(runtime.parent)
            model = CACHE / GGUF
            download_model(model)
            status('Loading Qwen2.5 into memory…')
            children.append(subprocess.Popen([str(runtime), '--host', '127.0.0.1', '--port', '8766',
                                              '--model', str(model), '--ctx-size', '4096', '--threads', '6',
                                              '--parallel', '1', '--n-gpu-layers', '0', '--api-key', token], stdout=model_log, stderr=model_log,
                                             creationflags=subprocess.CREATE_NO_WINDOW))
            while children[-1].poll() is None:
                if is_ready(URL + '/health'):
                    status('Local model ready')
                    break
                time.sleep(2)
            if children[-1].poll() is not None:
                raise RuntimeError('Local model stopped. See data/local_ai/model.log.')
            while all(child.poll() is None for child in children):
                time.sleep(2)
            raise RuntimeError('A local service stopped. Restart the launcher.')
        except KeyboardInterrupt:
            pass
        except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
            status(str(error))
            raise
        finally:
            for child in reversed(children):
                if child.poll() is None:
                    child.terminate()


if __name__ == '__main__':
    main()
