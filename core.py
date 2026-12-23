"""Local wrapper for the pinned IPATool engine. No shell or remote telemetry."""
import ctypes
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import zipfile
import plistlib
import re

VERSION = '0.1.0'
ENGINE_VERSION = '2.8.3'
ROOT = Path(os.environ.get('LOCALAPPDATA', Path.home() / '.local' / 'share')) / 'IPA Manager'
LIBRARY = ROOT / 'Library'

def engine_path():
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
    return base / 'ipatool-bridge.exe'

class Blob(ctypes.Structure):
    _fields_ = [('cbData', ctypes.c_uint32), ('pbData', ctypes.POINTER(ctypes.c_ubyte))]

def dpapi(data: bytes, decrypt=False):
    if os.name != 'nt':
        raise RuntimeError('Защищённое хранилище доступно только в Windows.')
    buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    src = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    dst = Blob()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(Blob)]
    fn.restype = ctypes.c_int
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        kernel.LocalFree(dst.pbData)

def passphrase():
    ROOT.mkdir(parents=True, exist_ok=True)
    path = ROOT / 'key.dpapi'
    if not path.exists():
        value = secrets.token_urlsafe(32).encode('ascii')
        encrypted = dpapi(value)
        try:
            with path.open('xb') as f:
                f.write(encrypted)
        except FileExistsError:
            pass
    return dpapi(path.read_bytes(), True).decode('ascii')

def parse_json(text):
    result = []
    for line in text.splitlines():
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                result.append(obj)
        except ValueError:
            pass
    return result

def redact(text, values=()):
    for secret in values:
        if secret:
            text = text.replace(str(secret), '[скрыто]')
    text = re.sub(r'(?i)(bearer\s+)[\w.\-+/=]+', r'\1[скрыто]', text)
    text = re.sub(r'https?://[^\s"\']+', '[URL скрыт]', text)
    return text[:1500]

class EngineError(RuntimeError):
    pass

class Engine:
    def __init__(self):
        self.process = None
        self.cancelled = False
    def cancel(self):
        self.cancelled = True
        if self.process and self.process.poll() is None:
            self.process.kill()
    def run(self, args, sensitive=(), timeout=300):
        exe = engine_path()
        if not exe.is_file():
            raise EngineError('Ядро не найдено. Используйте полную сборку IPA Manager.')
        self.cancelled = False
        key = passphrase()
        private = (*sensitive, key)
        payload = json.dumps([*args, '--format', 'json', '--non-interactive', '--keychain-passphrase', key], ensure_ascii=False).encode('utf-8')
        proc = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), shell=False)
        self.process = proc
        try:
            try:
                out, err = proc.communicate(payload, timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill(); proc.communicate()
                raise EngineError('Истекло время ожидания ответа. Проверьте сеть.')
            if self.cancelled:
                raise EngineError('Операция отменена.')
            rows = parse_json(out.decode('utf-8', 'replace')) + parse_json(err.decode('utf-8', 'replace'))
            messages = [str(r.get('error') or r.get('message') or '') for r in rows]
            if any('2fa code is required' in m.lower() for m in messages):
                return [{'needs_2fa': True}]
            failures = [r for r in rows if r.get('success') is False or r.get('level') == 'error']
            if proc.returncode or failures:
                if args[:2] == ['auth', 'login']:
                    known = ' '.join(messages)
                    if '-29004' in known:
                        raise EngineError('−29004: Apple отклонила инициализацию аутентификации. Проверьте сеть и версию ядра.')
                    if 'invalid' in known.lower() and ('code' in known.lower() or 'credential' in known.lower()):
                        raise EngineError('Apple отклонила учётные данные или код подтверждения.')
                    raise EngineError(f'Авторизация не завершена (код процесса {proc.returncode}). Проверьте учётную запись, сеть и доступность App Store.')
                detail = next((str(r.get('error') or r.get('message') or '') for r in reversed(failures) if r.get('error') or r.get('message')), '')
                raise EngineError(redact(detail, private) or f'Ошибка ядра (код {proc.returncode}).')
            return rows
        finally:
            self.process = None
    def login(self, email, password, code=''):
        args = ['auth','login','--email',email,'--password',password]
        if code:
            args += ['--auth-code',code]
        rows = self.run(args, (email,password,code))
        if any(r.get('needs_2fa') for r in rows):
            return '2fa'
        if not any(r.get('success') is True for r in rows):
            raise EngineError('Ядро не подтвердило успешный вход.')
        return 'ok'
    def apps(self, term=None):
        args = ['list-purchases','--platform','iphone'] if term is None else ['search',term,'--limit','50','--platform','iphone']
        rows = self.run(args)
        if term is None:
            for page in range(2, 101):
                current = next((r for r in reversed(rows) if 'totalCount' in r), {})
                if len(app_records(rows)) >= current.get('totalCount', 0) or not current.get('count'):
                    break
                rows += self.run([*args, '--page', str(page)])
        return app_records(rows)
    def versions(self, app_id):
        if not re.fullmatch(r'[1-9]\d{0,18}', str(app_id)):
            raise EngineError('Введите числовой App Store ID.')
        rows = self.run(['list-versions','--app-id',str(app_id),'--platform','iphone'])
        return [str(v) for r in rows for v in (r.get('externalVersionIdentifiers') or [])]
    def download(self, app_id, output, version=''):
        if not re.fullmatch(r'[1-9]\d{0,18}', str(app_id)):
            raise EngineError('Введите числовой App Store ID.')
        if version and not re.fullmatch(r'\d{1,24}', version):
            raise EngineError('Некорректный идентификатор версии.')
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists():
            raise EngineError('Файл уже существует. Выберите другое имя.')
        args = ['download','--app-id',str(app_id),'--platform','iphone','--output',str(output)]
        if version: args += ['--external-version-id',version]
        self.run(args, timeout=3600)
        if not output.is_file():
            raise EngineError('Ядро не создало ожидаемый IPA-файл.')
        return inspect_ipa(output)

def app_records(rows):
    records=[]
    for row in rows:
        for key in ('apps','purchases','results'):
            if isinstance(row.get(key), list):
                records.extend(x for x in row[key] if isinstance(x,dict))
    seen=set(); result=[]
    for r in records:
        ident = str(r.get('id') or r.get('appId') or r.get('appID') or r.get('trackId') or r.get('adamId') or '')
        if not ident.isdigit() or ident in seen: continue
        seen.add(ident)
        result.append((ident, str(r.get('name') or r.get('title') or r.get('trackName') or ident), str(r.get('bundleId') or r.get('bundleID') or r.get('bundleIdentifier') or ''), str(r.get('version') or '')))
    return result

def inspect_ipa(path):
    path = Path(path)
    try:
        with zipfile.ZipFile(path) as z:
            candidates = [n for n in z.namelist() if re.fullmatch(r'Payload/[^/]+\.app/Info\.plist', n)]
            if not candidates or z.getinfo(candidates[0]).file_size > 4*1024*1024:
                raise ValueError('Info.plist отсутствует или слишком велик')
            info = plistlib.loads(z.read(candidates[0]))
        return (str(info.get('CFBundleDisplayName') or info.get('CFBundleName') or path.stem), str(info.get('CFBundleIdentifier') or ''), str(info.get('CFBundleShortVersionString') or ''), path.stat().st_size, str(path))
    except (OSError, ValueError, zipfile.BadZipFile, plistlib.InvalidFileException) as exc:
        raise EngineError('Не удалось прочитать IPA: ' + str(exc)) from exc
