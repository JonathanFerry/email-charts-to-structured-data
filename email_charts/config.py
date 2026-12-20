import datetime, os, re, tomllib
from dataclasses import dataclass


class ConfigError(Exception):
    pass


@dataclass
class Config:
    senders: list
    after: str
    workspace: str
    sort_model: str = 'haiku'
    read_model: str = 'opus'
    second_model: str = 'sonnet'
    max_reads: int = 25
    parallel: int = 3

    def path(self, *parts):
        return os.path.join(self.workspace, *parts)

    @property
    def query(self):
        return '{' + ' '.join(f'from:{s}' for s in self.senders) + '} after:' + self.after


def load(path):
    try:
        with open(path, 'rb') as fh:
            d = tomllib.load(fh)
    except FileNotFoundError:
        raise ConfigError(f'{path} not found. Copy config.example.toml to config.toml and edit it.')
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f'{path} is not valid: {e}')
    r = d.pop('reader', {})
    known = {'senders', 'after', 'workspace'}, {'sort_model', 'read_model', 'second_model', 'max_reads', 'parallel'}
    extra = (set(d) - known[0]) | (set(r) - known[1])
    if extra:
        raise ConfigError(f'unknown setting: {", ".join(sorted(extra))}')
    senders = d.get('senders')
    # Strict on purpose: these go into a Gmail search, where a stray word would widen it.
    if not isinstance(senders, list) or not senders or not all(
            isinstance(s, str) and re.fullmatch(r'[\w.+-]*@?[\w-]+(\.[\w-]+)+', s) for s in senders):
        raise ConfigError('senders must be a list of email addresses or domains')
    after = d.get('after', '')
    try:
        datetime.datetime.strptime(after, '%Y/%m/%d')
    except (TypeError, ValueError):
        raise ConfigError('after must look like "2026/01/31"')
    for k, top in (('max_reads', 10000), ('parallel', 8)):
        if k in r and (type(r[k]) is not int or not 1 <= r[k] <= top):
            raise ConfigError(f'{k} must be a whole number from 1 to {top}')
    for k in ('sort_model', 'read_model', 'second_model'):
        if k in r and not (k == 'second_model' and r[k] == '') and not re.fullmatch(r'[A-Za-z0-9][\w.-]*', str(r[k])):
            raise ConfigError(f'{k} is not a model name')
    ws = os.path.join(os.path.dirname(os.path.abspath(path)), os.path.expanduser(d.get('workspace', 'workspace')))
    return Config(senders, after, ws, **r)
