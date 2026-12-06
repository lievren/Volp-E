"""Install a key via a hidden LOCAL terminal prompt. Never calls the API.

Run on the Pi over an interactive SSH terminal; never pass a key as an argument.
"""
import argparse
import getpass
import os
import re
import tempfile
from pathlib import Path


def validate_key(value):
    if isinstance(value, str):
        value = value.strip()
        # Some SSH terminals wrap pasted text with bracketed-paste markers.
        # Remove only a complete outer pair, never arbitrary control sequences.
        if value.startswith('\x1b[200~') and value.endswith('\x1b[201~'):
            value = value[6:-6].strip()
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{20,512}', value):
        raise ValueError('invalid API key format; key value omitted')
    return value


def store_key(path, value, replace=False):
    if os.name != 'posix':
        raise RuntimeError('run this installer on the Raspberry Pi')
    value = validate_key(value)
    path = Path(path)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('symlink refused')
    if path.exists() and not replace:
        raise FileExistsError('key file already exists; use --replace for deliberate rotation')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.stat().st_uid != os.getuid() or path.parent.stat().st_mode & 0o077:
        raise PermissionError('key directory must be private and owned by the login user')
    fd, name = tempfile.mkstemp(prefix='.openai-key-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w') as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write('OPENAI_API_KEY=' + value + '\n')
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            os.replace(name, path)
        else:
            # Atomic no-clobber publication: a concurrent installer cannot
            # replace a key after the initial existence check.
            os.link(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path.home() / 'volpe-embedded/config/openai.env')
    parser.add_argument('--replace', action='store_true')
    args = parser.parse_args(argv)
    try:
        for attempt in range(3):
            key = getpass.getpass('Clé API OpenAI (saisie masquée, aucune requête) : ')
            try:
                key = validate_key(key)
            except ValueError:
                print('Texte reçu invalide. Utilise le bouton Copier du champ Mot de passe dans Google, puis colle ici. La clé reste masquée.')
                if attempt == 2:
                    return 2
                continue
            store_key(args.output, key, args.replace)
            print('Clé enregistrée dans le fichier privé. Aucun service activé, aucun appel API.')
            return 0
    except FileExistsError:
        print('Un fichier de clé existe déjà. Il est conservé ; aucune clé affichée.')
        return 2
    except PermissionError:
        print('Droits insuffisants ou dossier non privé. Aucune clé enregistrée ni affichée.')
        return 2
    except (OSError, ValueError, RuntimeError):
        print('Impossible d’écrire le fichier privé. Aucune clé affichée.')
        return 2
    except KeyboardInterrupt:
        print('\nSaisie annulée. Aucun appel API.')
        return 130
    finally:
        key = None
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
