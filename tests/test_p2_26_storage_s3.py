"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : P2-26 — couverture du backend S3Store (api/core/storage.py).
        Le SDK boto3/botocore est remplacé par des doubles en mémoire
        injectés dans sys.modules : aucun appel réseau, aucune dépendance
        à un serveur MinIO/S3. Couvre put/get/exists/delete, écriture
        conditionnelle If-None-Match (412 + repli SDK ancien), pagination
        du listing, URL présignée et la fabrique get_storage.
================================================================================
"""

from __future__ import annotations

import io
import sys
import types
from pathlib import Path

import pytest
from api.core.storage import (
    LocalStore,
    S3Store,
    StorageError,
    StorageNotFoundError,
    get_storage,
)


class _NoSuchKeyError(Exception):
    """Double de client.exceptions.NoSuchKey."""


class ClientError(Exception):
    """Double minimal de botocore.exceptions.ClientError."""

    def __init__(self, code: str = "", message: str = ""):
        super().__init__(message or code)
        self.response = {"Error": {"Code": code}}


class ParamValidationError(Exception):
    """Double de botocore.exceptions.ParamValidationError (SDK ancien)."""


class FauxClientS3:
    """Client S3 en mémoire, comportement pilotable par attributs."""

    def __init__(self) -> None:
        self.donnees: dict[str, bytes] = {}
        self.appels: list[tuple[str, dict]] = []
        self.exceptions = types.SimpleNamespace(NoSuchKey=_NoSuchKeyError)
        self.erreur_put: Exception | None = None
        self.erreur_condition: Exception | None = None
        self.erreur_get: Exception | None = None
        self.erreur_head: Exception | None = None
        self.erreur_delete: Exception | None = None
        self.erreur_list: Exception | None = None
        self.erreur_url: Exception | None = None

    # --- écriture ---------------------------------------------------------
    def put_object(self, **kw):
        self.appels.append(("put_object", dict(kw)))
        if kw.get("IfNoneMatch"):
            if self.erreur_condition is not None:
                raise self.erreur_condition
            if kw["Key"] in self.donnees:
                raise ClientError("PreconditionFailed")
        if self.erreur_put is not None:
            raise self.erreur_put
        body = kw["Body"]
        self.donnees[kw["Key"]] = body.read() if hasattr(body, "read") else bytes(body)
        return {}

    # --- lecture ----------------------------------------------------------
    def get_object(self, **kw):
        key = kw["Key"]
        if self.erreur_get is not None:
            raise self.erreur_get
        if key not in self.donnees:
            raise _NoSuchKeyError(key)
        return {"Body": io.BytesIO(self.donnees[key])}

    def head_object(self, **kw):
        if self.erreur_head is not None:
            raise self.erreur_head
        if kw["Key"] not in self.donnees:
            raise _NoSuchKeyError(kw["Key"])
        return {}

    # --- suppression ------------------------------------------------------
    def delete_object(self, **kw):
        if self.erreur_delete is not None:
            raise self.erreur_delete
        self.donnees.pop(kw["Key"], None)
        return {}

    def delete_objects(self, **kw):
        for item in kw["Delete"]["Objects"]:
            self.donnees.pop(item["Key"], None)
        return {}

    def get_paginator(self, nom: str):
        if self.erreur_list is not None:
            raise self.erreur_list
        assert nom == "list_objects_v2"
        return self

    def paginate(self, **kw):
        prefixe = kw.get("Prefix", "")
        items = [
            {"Key": cle} for cle in sorted(self.donnees) if cle.startswith(prefixe)
        ]
        # Deux pages pour exercer la boucle de pagination
        moitie = max(1, len(items) // 2)
        if items:
            yield {"Contents": items[:moitie]}
            yield {"Contents": items[moitie:]}
        else:
            yield {"Contents": []}

    # --- URL --------------------------------------------------------------
    def generate_presigned_url(self, operation, Params=None, ExpiresIn=3600):
        if self.erreur_url is not None:
            raise self.erreur_url
        assert operation == "get_object"
        return f"https://s3.local/{Params['Bucket']}/{Params['Key']}?exp={ExpiresIn}"


def _installer_faux_sdk(monkeypatch, client: FauxClientS3) -> None:
    """Injecte boto3 + botocore factices pour la durée du test."""
    boto3_mod = types.ModuleType("boto3")
    boto3_mod.client = lambda *a, **k: client

    config_mod = types.ModuleType("botocore.config")
    config_mod.Config = lambda *a, **k: object()

    exceptions_mod = types.ModuleType("botocore.exceptions")
    exceptions_mod.ClientError = ClientError
    exceptions_mod.ParamValidationError = ParamValidationError

    botocore_mod = types.ModuleType("botocore")
    botocore_mod.config = config_mod
    botocore_mod.exceptions = exceptions_mod

    monkeypatch.setitem(sys.modules, "boto3", boto3_mod)
    monkeypatch.setitem(sys.modules, "botocore", botocore_mod)
    monkeypatch.setitem(sys.modules, "botocore.config", config_mod)
    monkeypatch.setitem(sys.modules, "botocore.exceptions", exceptions_mod)


@pytest.fixture
def s3(monkeypatch):
    client = FauxClientS3()
    _installer_faux_sdk(monkeypatch, client)
    store = S3Store(bucket_name="bucket-test", endpoint_url="http://minio.local")
    return store, client


def test_s3_cycle_complet(s3, tmp_path: Path):
    store, client = s3

    cle = store.put_bytes("org/proj/a.txt", b"contenu", content_type="text/plain")
    assert cle == "org/proj/a.txt"
    assert store.get_bytes(cle) == b"contenu"
    assert store.exists(cle) is True
    assert store.exists("org/proj/absent.txt") is False

    dest = store.get_file(cle, tmp_path / "sous" / "a.txt")
    assert dest.read_bytes() == b"contenu"

    assert store.delete(cle) is True
    assert store.exists(cle) is False

    # put_bytes sans content_type -> mimetypes sur l'extension
    store.put_bytes("org/proj/b.json", b"{}")
    assert client.donnees["org/proj/b.json"] == b"{}"


def test_s3_put_file_et_conditions(s3, tmp_path: Path):
    store, client = s3

    src = tmp_path / "data.csv"
    src.write_bytes(b"a,b\n1,2\n")
    assert store.put_file("org/proj/data.csv", src) == "org/proj/data.csv"
    assert store.get_bytes("org/proj/data.csv") == b"a,b\n1,2\n"

    with pytest.raises(FileNotFoundError):
        store.put_file("org/proj/absent.csv", tmp_path / "absent.csv")

    # if_absent : True la première fois, False ensuite (412 natif)
    assert store.put_bytes_if_absent("org/proj/once.bin", b"x") is True
    assert store.put_bytes_if_absent("org/proj/once.bin", b"x") is False

    fichier = tmp_path / "photo.png"
    fichier.write_bytes(b"\x89PNG")
    assert store.put_file_if_absent("org/proj/photo.png", fichier) is True
    assert store.put_file_if_absent("org/proj/photo.png", fichier) is False


def test_s3_repli_conditionnel_sdk_ancien(s3):
    store, client = s3
    client.erreur_condition = ParamValidationError("IfNoneMatch non supporté")

    # Le repli existe()+put doit créer l'objet une seule fois
    assert store.put_bytes_if_absent("org/proj/vieux.bin", b"1") is True
    assert client.donnees["org/proj/vieux.bin"] == b"1"

    client.erreur_condition = ParamValidationError("encore")
    assert store.put_bytes_if_absent("org/proj/vieux.bin", b"2") is False


def test_s3_erreur_conditionnelle_non_412(s3):
    store, client = s3
    client.erreur_condition = ClientError("AccessDenied")
    with pytest.raises(StorageError):
        store.put_bytes_if_absent("org/proj/refuse.bin", b"x")

    client.erreur_condition = RuntimeError("inconnu")
    with pytest.raises(StorageError):
        store.put_bytes_if_absent("org/proj/refuse2.bin", b"x")


def test_s3_listing_pagination_et_prefixe(s3):
    store, client = s3
    for nom in ("a.bin", "b.bin", "c.bin", "d.bin"):
        store.put_bytes(f"org/proj/{nom}", nom.encode())

    assert store.list_keys("org/proj") == [
        "org/proj/a.bin",
        "org/proj/b.bin",
        "org/proj/c.bin",
        "org/proj/d.bin",
    ]

    assert store.delete_prefix("org/proj") == 4
    assert store.list_keys("org/proj") == []


def test_s3_url_presignee(s3):
    store, _ = s3
    url = store.generate_presigned_url("org/proj/a.pdf", expires_in=120)
    assert url.startswith("https://s3.local/bucket-test/org/proj/a.pdf")
    assert url.endswith("exp=120")


def test_s3_erreurs_transformees(s3, tmp_path: Path):
    store, client = s3

    client.erreur_get = _NoSuchKeyError("absente")
    with pytest.raises(StorageNotFoundError):
        store.get_bytes("org/proj/absente.bin")

    client.erreur_get = RuntimeError("panne")
    with pytest.raises(StorageError):
        store.get_bytes("org/proj/absente.bin")

    client.erreur_put = RuntimeError("panne")
    with pytest.raises(StorageError):
        store.put_bytes("org/proj/c.bin", b"x")
    with pytest.raises(StorageError):
        fichier = tmp_path / "f.bin"
        fichier.write_bytes(b"x")
        store.put_file("org/proj/f.bin", fichier)

    client.erreur_delete = RuntimeError("panne")
    assert store.delete("org/proj/c.bin") is False

    client.erreur_list = RuntimeError("panne")
    with pytest.raises(StorageError):
        store.list_keys("org/proj")
    with pytest.raises(StorageError):
        store.delete_prefix("org/proj")

    client.erreur_url = RuntimeError("panne")
    with pytest.raises(StorageError):
        store.generate_presigned_url("org/proj/z.pdf")


def test_get_storage_fabrique_s3_et_local(monkeypatch, s3, tmp_path: Path):
    _, client = s3  # SDK factice actif
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.setenv("S3_BUCKET_NAME", "bucket-env")
    monkeypatch.setenv("S3_ENDPOINT_URL", "http://minio.local")
    monkeypatch.setenv("S3_REGION_NAME", "eu-west-3")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "ak")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "sk")

    fabrique = get_storage()
    assert isinstance(fabrique, S3Store)
    assert fabrique.bucket_name == "bucket-env"

    local = get_storage(backend="local", root_dir=str(tmp_path / "artefacts"))
    assert isinstance(local, LocalStore)
