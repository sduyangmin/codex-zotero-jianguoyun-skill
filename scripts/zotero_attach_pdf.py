#!/usr/bin/env python3
"""Attach arXiv PDF to Zotero with Jianguoyun WebDAV-backed imported files by default."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Optional

import requests

try:
    from pyzotero import zotero  # type: ignore
except Exception:
    zotero = None


ARXIV_ABS_RE = re.compile(r"(\d{4}\.\d{5})(v\d+)?")
NS = {"a": "http://www.w3.org/2005/Atom"}
DEFAULT_ENV_FILE = Path.home() / ".zotero_env"


def fail(msg: str, code: int = 1) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    raise SystemExit(code)


def load_env_file(env_file: Path = DEFAULT_ENV_FILE) -> None:
    if not env_file.exists():
        return
    for raw_line in env_file.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :]
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Download arXiv PDF and attach to Zotero with Jianguoyun WebDAV by default")
    p.add_argument("--arxiv", required=True, help="arXiv URL or ID, e.g. 2507.02259v1")
    p.add_argument("--parent-item", help="Parent Zotero item key (preferred)")
    p.add_argument("--collection", help="Collection key or exact name (required if --parent-item omitted)")
    p.add_argument("--library-type", default="user", choices=["user", "group"])
    p.add_argument("--group-id", help="Required when --library-type group")

    p.add_argument(
        "--target",
        default="auto",
        choices=["auto", "zotero", "linked_url", "webdav", "webdav_imported", "both"],
        help="Attachment target: auto (default Jianguoyun imported_file), zotero, linked_url, webdav_imported",
    )
    p.add_argument("--webdav-url", help="WebDAV base URL, e.g. https://dav.jianguoyun.com/dav/")
    p.add_argument("--webdav-user", help="WebDAV username")
    p.add_argument("--webdav-pass", help="WebDAV password or app password")
    p.add_argument("--webdav-dir", default="zotero-pdfs", help="Remote folder under WebDAV base path")

    p.add_argument("--force", action="store_true", help="Force upload even if similar attachment exists")
    p.add_argument("--dry-run", action="store_true", help="Resolve actions only")
    return p.parse_args()


def get_library_context(args: argparse.Namespace) -> tuple[str, str]:
    if args.library_type == "user":
        user_id = os.getenv("ZOTERO_USER_ID", "").strip()
        if not user_id:
            fail("ZOTERO_USER_ID is required for user library")
        return "users", user_id

    group_id = (args.group_id or "").strip()
    if not group_id:
        fail("--group-id is required when --library-type group")
    return "groups", group_id


def get_api_key() -> str:
    api_key = os.getenv("ZOTERO_API_KEY", "").strip()
    if not api_key:
        fail("ZOTERO_API_KEY is not set")
    return api_key


def normalize_arxiv_id(raw: str) -> tuple[str, str]:
    m = ARXIV_ABS_RE.search(raw)
    if not m:
        fail(f"Could not parse arXiv id from: {raw}")
    base = m.group(1)
    version = m.group(2) or ""
    return base, f"{base}{version}"


def fetch_arxiv_metadata(base_id: str) -> dict:
    query = urllib.parse.urlencode({"search_query": f"id:{base_id}", "max_results": 1})
    url = f"https://export.arxiv.org/api/query?{query}"
    xml_bytes = urllib.request.urlopen(url, timeout=30).read()
    root = ET.fromstring(xml_bytes)
    entry = root.find("a:entry", NS)
    if entry is None:
        fail(f"arXiv entry not found for {base_id}")

    title = " ".join((entry.find("a:title", NS).text or "").split())
    summary = " ".join((entry.find("a:summary", NS).text or "").split())
    published = (entry.find("a:published", NS).text or "")[:10]

    creators = []
    for author in entry.findall("a:author", NS):
        name = (author.find("a:name", NS).text or "").strip()
        if not name:
            continue
        parts = name.split()
        if len(parts) == 1:
            creators.append({"creatorType": "author", "firstName": "", "lastName": parts[0]})
        else:
            creators.append(
                {
                    "creatorType": "author",
                    "firstName": " ".join(parts[:-1]),
                    "lastName": parts[-1],
                }
            )

    return {
        "title": title,
        "abstract": summary,
        "published": published,
        "creators": creators,
    }


def is_collection_key(text: str) -> bool:
    return bool(re.fullmatch(r"[A-Z0-9]{8}", text or ""))


def resolve_collection_key(base_url: str, headers: dict, collection: str) -> str:
    collection = collection.strip()
    if is_collection_key(collection):
        return collection

    url = f"{base_url}/collections"
    r = requests.get(url, headers=headers, params={"limit": 200}, timeout=30)
    r.raise_for_status()
    rows = r.json()
    for row in rows:
        if row.get("data", {}).get("name", "") == collection:
            return row.get("key", "")
    fail(f"Collection not found by exact name: {collection}")


def find_existing_item_in_collection(
    base_url: str,
    headers: dict,
    collection_key: str,
    base_id: str,
    canonical_id: str,
    doi: str,
    title: str,
) -> Optional[str]:
    url = f"{base_url}/collections/{collection_key}/items/top"
    queries = [
        {"q": base_id, "qmode": "everything", "limit": 50},
        {"q": title, "qmode": "titleCreatorYear", "limit": 50},
        {"limit": 200},
    ]

    for params in queries:
        r = requests.get(url, headers=headers, params=params, timeout=30)
        r.raise_for_status()
        for row in r.json():
            d = row.get("data", {})
            archive_id = (d.get("archiveID") or "").lower()
            item_doi = (d.get("DOI") or "").lower()
            item_url = (d.get("url") or "").lower()
            item_title = (d.get("title") or "").strip()
            if item_doi == doi.lower():
                return row.get("key")
            if base_id in archive_id or canonical_id.lower() in archive_id:
                return row.get("key")
            if base_id in item_url:
                return row.get("key")
            if item_title == title:
                return row.get("key")
    return None


def create_parent_item(
    base_url: str,
    headers: dict,
    collection_key: str,
    canonical_id: str,
    base_id: str,
    meta: dict,
) -> str:
    payload = [
        {
            "itemType": "preprint",
            "title": meta["title"],
            "creators": meta["creators"],
            "abstractNote": meta["abstract"],
            "date": meta["published"],
            "archive": "arXiv",
            "archiveID": canonical_id,
            "DOI": f"10.48550/arXiv.{base_id}",
            "url": f"https://arxiv.org/abs/{base_id}",
            "language": "en",
            "collections": [collection_key],
        }
    ]
    r = requests.post(
        f"{base_url}/items",
        headers={**headers, "Content-Type": "application/json"},
        json=payload,
        timeout=30,
    )
    r.raise_for_status()
    data = r.json()
    ok = (data.get("successful") or {}).get("0")
    if not ok:
        fail(f"Create item failed: {json.dumps(data)[:500]}")
    return ok.get("key")


def list_child_attachments(base_url: str, headers: dict, parent_key: str) -> list[dict]:
    url = f"{base_url}/items/{parent_key}/children"
    r = requests.get(url, headers=headers, params={"limit": 100}, timeout=30)
    r.raise_for_status()
    return r.json()


def has_similar_imported_pdf(base_url: str, headers: dict, parent_key: str, base_id: str) -> Optional[str]:
    for row in list_child_attachments(base_url, headers, parent_key):
        d = row.get("data", {})
        if d.get("itemType") != "attachment":
            continue
        content_type = (d.get("contentType") or "").lower()
        if "pdf" not in content_type:
            continue
        if d.get("linkMode") != "imported_file":
            continue
        name = (d.get("filename") or d.get("title") or "").lower()
        if base_id in name:
            return row.get("key")
    return None


def has_similar_linked_url(base_url: str, headers: dict, parent_key: str, base_id: str) -> Optional[str]:
    for row in list_child_attachments(base_url, headers, parent_key):
        d = row.get("data", {})
        if d.get("itemType") != "attachment":
            continue
        if d.get("linkMode") != "linked_url":
            continue
        u = (d.get("url") or "").lower()
        title = (d.get("title") or "").lower()
        if base_id in u or base_id in title:
            return row.get("key")
    return None


def download_pdf(canonical_id: str) -> Path:
    url = f"https://arxiv.org/pdf/{canonical_id}.pdf"
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    if "pdf" not in (r.headers.get("Content-Type") or "").lower() and not r.content.startswith(b"%PDF"):
        fail(f"Downloaded content does not look like PDF: {url}")

    tmp_dir = Path(tempfile.mkdtemp(prefix="zotero_pdf_"))
    out = tmp_dir / f"{canonical_id}.pdf"
    out.write_bytes(r.content)
    return out


def upload_imported_with_pyzotero(library_id: str, library_type: str, api_key: str, parent_key: str, pdf_path: Path):
    if zotero is None:
        fail("pyzotero is required. Install with: python3 -m pip install pyzotero")
    z = zotero.Zotero(library_id, library_type, api_key)
    return z.attachment_simple([str(pdf_path)], parentid=parent_key)


def resolve_webdav_config(args: argparse.Namespace) -> tuple[Optional[str], Optional[str], Optional[str], str]:
    url = (args.webdav_url or os.getenv("JIANGUOYUN_WEBDAV_URL") or os.getenv("WEBDAV_URL") or "").strip()
    user = (args.webdav_user or os.getenv("JIANGUOYUN_WEBDAV_USER") or os.getenv("WEBDAV_USER") or "").strip()
    pwd = (args.webdav_pass or os.getenv("JIANGUOYUN_WEBDAV_PASSWORD") or os.getenv("WEBDAV_PASS") or "").strip()
    d = (args.webdav_dir or "zotero-pdfs").strip("/")
    return (url or None), (user or None), (pwd or None), d


def normalize_webdav_base(url: str) -> str:
    if not url.endswith("/"):
        return url + "/"
    return url


def quote_rel_path(rel: str) -> str:
    return "/".join(urllib.parse.quote(part) for part in rel.split("/") if part)


def normalize_zotero_webdav_root(url: str) -> str:
    base = normalize_webdav_base(url)
    if base.rstrip("/").endswith("/zotero"):
        return base
    return urllib.parse.urljoin(base, "zotero/")


def mkcol_path(base_url: str, auth: tuple[str, str], rel_dir: str) -> None:
    rel_dir = rel_dir.strip("/")
    if not rel_dir:
        return
    acc = []
    for part in rel_dir.split("/"):
        acc.append(part)
        u = base_url + quote_rel_path("/".join(acc))
        r = requests.request("MKCOL", u, auth=auth, timeout=20)
        if r.status_code not in (201, 405, 409):
            fail(f"MKCOL failed for {u}: HTTP {r.status_code} {r.text[:200]}")


def upload_to_webdav(base_url: str, user: str, pwd: str, rel_dir: str, local_pdf: Path, force: bool) -> str:
    b = normalize_webdav_base(base_url)
    auth = (user, pwd)

    mkcol_path(b, auth, rel_dir)

    rel_file = f"{rel_dir}/{local_pdf.name}" if rel_dir else local_pdf.name
    remote_url = b + quote_rel_path(rel_file)

    if not force:
        h = requests.head(remote_url, auth=auth, timeout=20)
        if h.status_code == 200:
            return remote_url

    data = local_pdf.read_bytes()
    r = requests.put(remote_url, auth=auth, data=data, headers={"Content-Type": "application/pdf"}, timeout=120)
    if r.status_code not in (200, 201, 204):
        fail(f"WebDAV PUT failed: HTTP {r.status_code} {r.text[:300]}")
    return remote_url


def create_imported_attachment(
    base_url: str,
    headers: dict,
    parent_key: str,
    filename: str,
    md5: str,
    mtime: int,
) -> str:
    payload = [
        {
            "itemType": "attachment",
            "parentItem": parent_key,
            "linkMode": "imported_file",
            "title": "PDF",
            "filename": filename,
            "contentType": "application/pdf",
            "md5": md5,
            "mtime": mtime,
            "note": "",
            "tags": [],
        }
    ]
    r = requests.post(
        f"{base_url}/items",
        headers={**headers, "Content-Type": "application/json"},
        json=payload,
        timeout=30,
    )
    r.raise_for_status()
    data = r.json()
    ok = (data.get("successful") or {}).get("0")
    if not ok:
        fail(f"Create imported attachment failed: {json.dumps(data)[:500]}")
    return ok.get("key")


def upload_imported_to_zotero_webdav(
    webdav_url: str,
    user: str,
    pwd: str,
    attachment_key: str,
    filename: str,
    pdf_bytes: bytes,
    md5: str,
    mtime: int,
) -> dict:
    root = normalize_zotero_webdav_root(webdav_url)
    auth = (user, pwd)
    mkcol_path(root, auth, "")

    zip_buf = tempfile.SpooledTemporaryFile()
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(filename, pdf_bytes)
    zip_buf.seek(0)
    zip_bytes = zip_buf.read()
    prop_xml = f'<properties version="1"><mtime>{mtime}</mtime><hash>{md5}</hash></properties>'.encode("utf-8")

    zip_url = urllib.parse.urljoin(root, f"{attachment_key}.zip")
    prop_url = urllib.parse.urljoin(root, f"{attachment_key}.prop")

    rz = requests.put(zip_url, auth=auth, data=zip_bytes, headers={"Content-Type": "application/zip"}, timeout=120)
    rp = requests.put(
        prop_url,
        auth=auth,
        data=prop_xml,
        headers={"Content-Type": "application/octet-stream"},
        timeout=30,
    )
    if rz.status_code not in (200, 201, 204):
        fail(f"WebDAV PUT failed for {zip_url}: HTTP {rz.status_code} {rz.text[:300]}")
    if rp.status_code not in (200, 201, 204):
        fail(f"WebDAV PUT failed for {prop_url}: HTTP {rp.status_code} {rp.text[:300]}")

    return {"zip_url": zip_url, "prop_url": prop_url}


def create_linked_url_attachment(base_url: str, headers: dict, parent_key: str, title: str, url: str) -> str:
    payload = [
        {
            "itemType": "attachment",
            "parentItem": parent_key,
            "linkMode": "linked_url",
            "title": title,
            "url": url,
            "contentType": "application/pdf",
        }
    ]
    r = requests.post(
        f"{base_url}/items",
        headers={**headers, "Content-Type": "application/json"},
        json=payload,
        timeout=30,
    )
    r.raise_for_status()
    data = r.json()
    ok = (data.get("successful") or {}).get("0")
    if not ok:
        fail(f"Create linked attachment failed: {json.dumps(data)[:500]}")
    return ok.get("key")


def delete_items(base_url: str, headers: dict, item_keys: list[str]) -> None:
    keys = [k for k in item_keys if k]
    if not keys:
        return
    version_req = requests.get(f"{base_url}/items", headers=headers, params={"limit": 1}, timeout=30)
    version_req.raise_for_status()
    version = version_req.headers.get("Last-Modified-Version") or "0"
    delete_req = requests.delete(
        f"{base_url}/items",
        headers={**headers, "If-Unmodified-Since-Version": version},
        params={"itemKey": ",".join(keys)},
        timeout=30,
    )
    if delete_req.status_code != 204:
        fail(f"Delete items failed: HTTP {delete_req.status_code} {delete_req.text[:300]}")


def resolve_target(target: str, webdav_ready: bool) -> str:
    if target == "auto":
        if not webdav_ready:
            fail(
                "Jianguoyun WebDAV credentials are required for the default Zotero PDF flow. "
                "Set JIANGUOYUN_WEBDAV_URL, JIANGUOYUN_WEBDAV_USER and JIANGUOYUN_WEBDAV_PASSWORD."
            )
        return "webdav_imported"
    if target == "webdav":
        return "linked_url"
    if target == "both":
        return "webdav_imported"
    return target


def main() -> None:
    load_env_file()
    args = parse_args()

    api_key = get_api_key()
    lib_prefix, library_id = get_library_context(args)
    base_id, canonical_id = normalize_arxiv_id(args.arxiv)
    doi = f"10.48550/arXiv.{base_id}"

    base_url = f"https://api.zotero.org/{lib_prefix}/{library_id}"
    headers = {"Zotero-API-Key": api_key}

    webdav_url, webdav_user, webdav_pass, webdav_dir = resolve_webdav_config(args)
    webdav_ready = bool(webdav_url and webdav_user and webdav_pass)
    target = resolve_target(args.target, webdav_ready)

    if target in ("linked_url", "webdav_imported") and not webdav_ready:
        fail("WebDAV target selected but missing credentials. Set --webdav-url/--webdav-user/--webdav-pass or env vars.")

    meta = fetch_arxiv_metadata(base_id)

    parent_key = (args.parent_item or "").strip()
    collection_key = None

    if not parent_key:
        if not args.collection:
            fail("Provide --parent-item or --collection")
        collection_key = resolve_collection_key(base_url, headers, args.collection)
        parent_key = find_existing_item_in_collection(
            base_url,
            headers,
            collection_key,
            base_id,
            canonical_id,
            doi,
            meta["title"],
        )
        if not parent_key:
            if args.dry_run:
                print(
                    json.dumps(
                        {
                            "action": "create_parent_item",
                            "collection": collection_key,
                            "title": meta["title"],
                            "target": target,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return
            parent_key = create_parent_item(base_url, headers, collection_key, canonical_id, base_id, meta)

    imported_exists = has_similar_imported_pdf(base_url, headers, parent_key, base_id)
    linked_exists = has_similar_linked_url(base_url, headers, parent_key, base_id)

    if args.dry_run:
        print(
            json.dumps(
                {
                    "action": "attach_pdf",
                    "target": target,
                    "parent_item": parent_key,
                    "arxiv": canonical_id,
                    "existing_imported": imported_exists,
                    "existing_linked": linked_exists,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    out = {
        "status": "ok",
        "target": target,
        "parent_item": parent_key,
        "collection": collection_key,
        "arxiv": canonical_id,
        "title": meta["title"],
    }

    if target == "zotero":
        pdf_path = download_pdf(canonical_id)
        if imported_exists and not args.force:
            out["zotero"] = {
                "status": "skipped_existing_imported_attachment",
                "attachment_key": imported_exists,
            }
        else:
            zresp = upload_imported_with_pyzotero(library_id, args.library_type, api_key, parent_key, pdf_path)
            out["zotero"] = {
                "status": "uploaded_imported_attachment",
                "response": zresp,
            }

    if target == "linked_url":
        pdf_path = download_pdf(canonical_id)
        remote_url = upload_to_webdav(webdav_url or "", webdav_user or "", webdav_pass or "", webdav_dir, pdf_path, args.force)
        if linked_exists and not args.force:
            out["webdav"] = {
                "status": "uploaded_file_but_skipped_existing_linked_attachment",
                "remote_url": remote_url,
                "attachment_key": linked_exists,
            }
        else:
            linked_key = create_linked_url_attachment(base_url, headers, parent_key, pdf_path.name, remote_url)
            out["webdav"] = {
                "status": "uploaded_and_linked",
                "remote_url": remote_url,
                "linked_attachment_key": linked_key,
            }

    if target == "webdav_imported":
        filename = f"{canonical_id}.pdf"
        if imported_exists and not args.force:
            delete_items(base_url, headers, [linked_exists] if linked_exists else [])
            out["webdav_imported"] = {
                "status": "skipped_existing_imported_attachment",
                "attachment_key": imported_exists,
                "removed_linked_url_attachment": linked_exists,
            }
        else:
            pdf_path = download_pdf(canonical_id)
            pdf_bytes = pdf_path.read_bytes()
            md5 = hashlib.md5(pdf_bytes).hexdigest()
            mtime = int(time.time() * 1000)
            attachment_key = create_imported_attachment(base_url, headers, parent_key, filename, md5, mtime)
            webdav_result = upload_imported_to_zotero_webdav(
                webdav_url or "",
                webdav_user or "",
                webdav_pass or "",
                attachment_key,
                filename,
                pdf_bytes,
                md5,
                mtime,
            )
            delete_items(base_url, headers, [linked_exists] if linked_exists else [])
            out["webdav_imported"] = {
                "status": "uploaded_imported_attachment_via_webdav",
                "attachment_key": attachment_key,
                "filename": filename,
                "md5": md5,
                "mtime": mtime,
                "zip_url": webdav_result["zip_url"],
                "prop_url": webdav_result["prop_url"],
                "removed_linked_url_attachment": linked_exists,
            }

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
