"""Create the development TLS certificates (SY-003).

    python scripts/dev_certs.py /certs            # Docker Compose runs this in the one-shot `certs` service
    python scripts/dev_certs.py /certs --force    # make new ones

Writes a small certificate authority and one server certificate per service:

    ca/ca.crt                                  trusted by the backend, the workers and (optionally) your browser
    postgres/server.crt, server.key            PostgreSQL (ssl=on)
    neo4j/public.crt, private.key              Neo4j Bolt and HTTPS (file names Neo4j expects)
    backend/server.crt, server.key             the API (uvicorn --ssl-*)

Each certificate names the Compose service and localhost (DNS and 127.0.0.1 / ::1), so clients
can verify the host name (sslmode=verify-full). The CA's private key is never written: once the
server certificates are signed it is discarded, so nobody can issue more certificates under
this CA, which keeps it safe to add to your browser's trusted authorities. Run again to replace
everything (also done automatically when the certificates expire within 30 days).

Private keys are readable only by the account each server runs as (when run as root):
postgres 999, neo4j 7474, backend 1000. Development only: production uses certificates from
a real certificate authority.
"""

import argparse
import ipaddress
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

# Browsers refuse server certificates valid for more than 398 days.
VALID_DAYS = 397
RENEW_WITHIN = timedelta(days=30)
LOCAL_NAMES = ["localhost"]
LOCAL_IPS = [ipaddress.ip_address("127.0.0.1"), ipaddress.ip_address("::1")]


def _key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _name(common_name: str) -> x509.Name:
    return x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "ADB Healthcare (development)"),
            x509.NameAttribute(NameOID.COMMON_NAME, common_name),
        ]
    )


def _ca(now: datetime) -> tuple[x509.Certificate, rsa.RSAPrivateKey]:
    key = _key()
    name = _name("ADB Healthcare development CA")
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=VALID_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False, content_commitment=False, key_encipherment=False, data_encipherment=False,
                key_agreement=False, key_cert_sign=True, crl_sign=True, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    return cert, key


def _server(
    service: str, ca_cert: x509.Certificate, ca_key: rsa.RSAPrivateKey, now: datetime
) -> tuple[x509.Certificate, rsa.RSAPrivateKey]:
    key = _key()
    names: list[x509.GeneralName] = [x509.DNSName(n) for n in [service, *LOCAL_NAMES]]
    names += [x509.IPAddress(ip) for ip in LOCAL_IPS]
    cert = (
        x509.CertificateBuilder()
        .subject_name(_name(service))
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=VALID_DAYS))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False, key_encipherment=True, data_encipherment=False,
                key_agreement=False, key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    return cert, key


def _write(path: Path, data: bytes, mode: int, uid: int | None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.chmod(tmp, mode)
    if uid is not None:
        os.chown(tmp, uid, uid)
    tmp.replace(path)


def _pem(cert: x509.Certificate) -> bytes:
    return cert.public_bytes(serialization.Encoding.PEM)


def _key_pem(key: rsa.RSAPrivateKey) -> bytes:
    # PKCS#8, unencrypted: the format both PostgreSQL and Neo4j read.
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def _still_valid(out: Path, layout: dict[str, tuple[str, str, int]], now: datetime) -> bool:
    paths = [out / "ca" / "ca.crt"]
    paths += [out / service / name for service, (cert, key, _) in layout.items() for name in (cert, key)]
    if not all(path.is_file() for path in paths):
        return False
    for service, (cert_name, _, _) in layout.items():
        cert = x509.load_pem_x509_certificate((out / service / cert_name).read_bytes())
        if cert.not_valid_after_utc - now < RENEW_WITHIN:
            return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path, help="output directory (the Compose `certs` volume)")
    parser.add_argument("--force", action="store_true", help="replace existing certificates")
    parser.add_argument("--postgres-uid", type=int, default=999)
    parser.add_argument("--neo4j-uid", type=int, default=7474)
    parser.add_argument("--backend-uid", type=int, default=1000)
    args = parser.parse_args()

    as_root = hasattr(os, "geteuid") and os.geteuid() == 0
    # service directory -> (certificate file, key file, owner of the key)
    layout = {
        "postgres": ("server.crt", "server.key", args.postgres_uid),
        "neo4j": ("public.crt", "private.key", args.neo4j_uid),
        "backend": ("server.crt", "server.key", args.backend_uid),
    }
    now = datetime.now(UTC)
    if not args.force and _still_valid(args.out, layout, now):
        print(f"TLS certificates in {args.out} are valid; nothing to do (--force replaces them).")
        return

    ca_cert, ca_key = _ca(now)
    for service, (cert_name, key_name, uid) in layout.items():
        cert, key = _server(service, ca_cert, ca_key, now)
        owner = uid if as_root else None
        _write(args.out / service / key_name, _key_pem(key), 0o600, owner)
        _write(args.out / service / cert_name, _pem(cert) + _pem(ca_cert), 0o644, owner)  # leaf + CA chain
        if service == "neo4j":  # Neo4j expects these directories even when client certificates are off
            for sub in ("trusted", "revoked"):
                (args.out / service / sub).mkdir(exist_ok=True)
                if owner is not None:
                    os.chown(args.out / service / sub, owner, owner)
    _write(args.out / "ca" / "ca.crt", _pem(ca_cert), 0o644, 0 if as_root else None)
    del ca_key  # never stored: no further certificates can be signed with this CA
    expires = ca_cert.not_valid_after_utc.date().isoformat()
    print(f"Wrote a new development CA and certificates for {', '.join(layout)} to {args.out} (valid until {expires}).")
    if not as_root:
        print("Not running as root: key files keep your user as owner.", file=sys.stderr)


if __name__ == "__main__":
    main()
