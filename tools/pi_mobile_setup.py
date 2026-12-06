"""Create local TLS files in a NEW private directory; never installs a trust root.

Repeat --add-ip with a verified new address to reissue the leaf certificate only.
No OS, DNS, Wi-Fi, router, firmware or autostart changes. No API key is read.
"""
import argparse
import hashlib
import ipaddress
import json
import os
import subprocess
from pathlib import Path


def setup(directory, addresses, *, add=False):
    directory = Path(directory).resolve()
    ips = sorted({str(ipaddress.IPv4Address(value)) for value in addresses} | {'127.0.0.1'})
    if any(not ipaddress.ip_address(value).is_private for value in ips):
        raise ValueError('private addresses only')
    if not add and directory.exists():
        raise FileExistsError('use a new directory or explicit --add-ip')
    directory.mkdir(mode=0o700, parents=True, exist_ok=add)
    tls = directory / 'tls'
    tls.mkdir(mode=0o700, exist_ok=add)
    state = directory / 'gateway.json'
    if add:
        old = json.loads(state.read_text())
        ips = sorted(set(ips) | {h.split(':')[0] for h in old['allowed_hosts'] if h.split(':')[0][0].isdigit()})
    def run(*args):
        subprocess.run(['openssl', *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=30)
    if not add:
        run('genrsa', '-out', str(tls/'ca.key'), '2048')
        (tls/'ca.key').chmod(0o600)
        # Use an explicit configuration: OpenSSL 1.1 can otherwise duplicate
        # Basic Constraints when distro x509_extensions and -addext both set it.
        ca_config = tls/'ca.cnf'
        ca_config.write_text('[req]\nprompt=no\ndistinguished_name=dn\nx509_extensions=ca\n'
                             '[dn]\nCN=Volp-E private local CA\n[ca]\n'
                             'basicConstraints=critical,CA:TRUE,pathlen:0\n'
                             'keyUsage=critical,keyCertSign,cRLSign\n'
                             'subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid:always\n')
        run('req', '-x509', '-new', '-sha256', '-days', '1825', '-key', str(tls/'ca.key'),
            '-out', str(tls/'ca.crt'), '-config', str(ca_config))
    serial = os.urandom(16).hex()
    names = ['volpe.local', 'volpe.home', 'volpe', 'localhost']
    ext = tls/'leaf.ext'
    ext.write_text('basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\nsubjectAltName='+','.join(['DNS:'+name for name in names]+['IP:'+ip for ip in ips])+'\n')
    run('genrsa', '-out', str(tls/'server-new.key'), '2048')
    (tls/'server-new.key').chmod(0o600)
    run('req', '-new', '-key', str(tls/'server-new.key'), '-out', str(tls/'server.csr'), '-subj', '/CN=volpe.local')
    run('x509', '-req', '-sha256', '-days', '365', '-in', str(tls/'server.csr'), '-CA', str(tls/'ca.crt'),
        '-CAkey', str(tls/'ca.key'), '-set_serial', '0x'+serial, '-out', str(tls/'server-new.crt'), '-extfile', str(ext))
    run('verify', '-CAfile', str(tls/'ca.crt'), str(tls/'server-new.crt'))
    # Reissuing never overwrites the old key/certificate without preserving them.
    for kind in ('key', 'crt'):
        dest = tls/('server.'+kind)
        if dest.exists():
            dest.rename(tls/('server-'+serial+'-previous.'+kind))
        (tls/('server-new.'+kind)).rename(dest)
    config = {'host':'0.0.0.0', 'port':9443, 'certificate':str(tls/'server.crt'),
              'key':str(tls/'server.key'), 'auth_directory':str(directory/'auth'),
              'allowed_hosts':[name+':9443' for name in names+ips]}
    state.write_text(json.dumps(config, indent=2))
    state.chmod(0o600)
    # The public root may be shared; private CA/server keys never leave the Pi.
    der = subprocess.check_output(['openssl', 'x509', '-in', str(tls/'ca.crt'), '-outform', 'DER'])
    return {'config':str(state), 'public_certificate':str(tls/'ca.crt'),
            'ca_sha256':hashlib.sha256(der).hexdigest(), 'addresses':ips, 'system_trust_modified':False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', required=True, type=Path)
    parser.add_argument('--ip', action='append', required=True)
    parser.add_argument('--add-ip', action='store_true')
    args = parser.parse_args()
    print(json.dumps(setup(args.directory, args.ip, add=args.add_ip)))


if __name__ == '__main__':
    main()
