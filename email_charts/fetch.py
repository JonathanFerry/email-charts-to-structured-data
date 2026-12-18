"""Download matching emails from Gmail, read-only. Emails already saved are skipped."""
import base64, codecs, email, email.policy, hashlib, os, re
from . import store

SCOPES = ['https://www.googleapis.com/auth/gmail.readonly']   # cannot send, change or delete
CONF = os.path.expanduser('~/.config/email-charts')


def service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    tok, client = os.path.join(CONF, 'token.json'), os.path.join(CONF, 'client.json')
    creds = Credentials.from_authorized_user_file(tok, SCOPES) if os.path.exists(tok) else None
    if creds and not creds.valid and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception:
            creds = None
    if not creds or not creds.valid:
        if not os.path.exists(client):
            raise FileNotFoundError(f'{client} is missing. See "Set up Gmail" in the README.')
        creds = InstalledAppFlow.from_client_secrets_file(client, SCOPES).run_local_server(port=0)
    fd = os.open(tok, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as fh:
        fh.write(creds.to_json())
    return build('gmail', 'v1', credentials=creds, cache_discovery=False)


def list_ids(svc, query):
    token = None
    while True:
        r = svc.users().messages().list(userId='me', q=query, maxResults=500, pageToken=token).execute(num_retries=5)
        yield from (m['id'] for m in r.get('messages', []))
        token = r.get('nextPageToken')
        if not token:
            return


def _decode(part, data):
    cs = part.get_content_charset() or 'utf-8'
    try:
        codecs.lookup(cs)
    except LookupError:
        cs = 'utf-8'
    return data.decode(cs, 'replace')


def parse(raw, img_dir):
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    images, text, html = [], '', ''
    for part in msg.walk():
        if part.is_multipart():
            continue
        kind, data = part.get_content_type(), part.get_payload(decode=True) or b''
        if kind.startswith('image/') and data:
            sha = hashlib.sha256(data).hexdigest()
            # Named by content, never by the sender's file name.
            name = sha + '.' + (re.sub(r'[^a-z0-9]', '', kind.split('/')[1].lower()) or 'img')
            path = os.path.join(img_dir, name)
            if not os.path.exists(path):
                with open(path + '.part', 'wb') as fh:
                    fh.write(data)
                os.replace(path + '.part', path)
            images.append({'file': name, 'sha256': sha, 'bytes': len(data)})
        elif kind == 'text/plain' and not part.get_filename():
            text += _decode(part, data)
        elif kind == 'text/html' and not part.get_filename():
            html += _decode(part, data)
    return {'from': str(msg.get('From', '')), 'subject': str(msg.get('Subject', '')), 'text': text, 'html': html,
            'images': images, 'linked_images': len(re.findall(r'<img[^>]+src=["\']?https?:', html, re.I))}


def run(svc, cfg, limit=None):
    os.makedirs(cfg.path('images'), mode=0o700, exist_ok=True)
    ledger = cfg.path('emails.jsonl')
    done = {r['id'] for r in store.load(ledger)}
    todo = [i for i in dict.fromkeys(list_ids(svc, cfg.query)) if i not in done][:limit]
    failed = 0
    for i in todo:
        try:
            m = svc.users().messages().get(userId='me', id=i, format='raw').execute(num_retries=5)
            rec = parse(base64.urlsafe_b64decode(m['raw'] + '=='), cfg.path('images'))
        except Exception as e:
            failed += 1
            print(f'  could not download email {i}: {type(e).__name__}')
            continue
        store.append(ledger, {'id': i, 'date_ms': int(m['internalDate']), **rec})
    return len(todo) - failed, failed
