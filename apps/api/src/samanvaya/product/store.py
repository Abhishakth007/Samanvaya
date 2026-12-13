"""Workspace-scoped Firestore and private Storage. Local mode is explicit and ephemeral."""
from copy import deepcopy
from functools import lru_cache
import os
import re
from threading import RLock

from fastapi import HTTPException


def local_mode():
    return os.getenv("SAMANVAYA_LOCAL") == "1" and not os.getenv("K_SERVICE")


def segment(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_@.~-]{1,240}", value) or value in (".", ".."):
        raise HTTPException(422, "Invalid record identifier")
    return value


def path(wid, collection):
    parts = collection.split("/")
    if len(parts) % 2 != 1:
        raise ValueError("Expected collection path")
    return "/".join(["workspaces", segment(wid), *map(segment, parts)])


@lru_cache
def db():
    from google.cloud import firestore
    return firestore.Client(project=os.environ["GOOGLE_CLOUD_PROJECT"], database=os.getenv("FIRESTORE_DATABASE", "(default)"))


@lru_cache
def bucket():
    from google.cloud import storage
    return storage.Client().bucket(os.environ["EVIDENCE_BUCKET"])


class Transaction:
    def __init__(self, wid, transaction=None, memory=None):
        self.wid, self.transaction, self.memory = wid, transaction, memory

    def get(self, collection, id):
        key = f"{path(self.wid, collection)}/{segment(id)}"
        if self.memory is not None:
            return deepcopy(self.memory.get(key))
        return db().document(key).get(transaction=self.transaction).to_dict()

    def put(self, collection, id, data):
        key = f"{path(self.wid, collection)}/{segment(id)}"
        if self.memory is not None:
            self.memory[key] = deepcopy(data)
        elif self.transaction is not None:
            self.transaction.set(db().document(key), data)
        else:
            db().document(key).set(data)

    def marketplace(self):
        """Use the same atomic commit for the source and its discovery projection."""
        return Transaction("_marketplace", self.transaction, self.memory)

    def supplier_accounts(self, supplier_id):
        """Include memberships created before the marketplace affiliation index."""
        collection = path(self.wid, "members")
        if self.memory is not None:
            prefix = collection + "/"
            rows = (v for k, v in self.memory.items()
                    if k.startswith(prefix) and "/" not in k[len(prefix):])
        else:
            fields = ["uid", "supplier_ids", "excluded_supplier_ids"]
            query = db().collection(collection).select(fields)
            rows = (doc.to_dict() for doc in query.stream(transaction=self.transaction))
        return {m["uid"] for m in rows if supplier_id in m.get("supplier_ids", ())
                or supplier_id in m.get("excluded_supplier_ids", ())}

    def remove_listing(self, listing_id):
        key = f"{path('_marketplace', 'listings')}/{segment(listing_id)}"
        if self.memory is not None:
            self.memory.pop(key, None)
        else:
            self.transaction.delete(db().document(key))


class Store:
    def __init__(self):
        self.lock = RLock()
        self.records = {}
        self.files = {}

    def reset(self):
        with self.lock:
            self.records.clear()
            self.files.clear()

    def get(self, wid, collection, id):
        if local_mode():
            with self.lock:
                return Transaction(wid, memory=self.records).get(collection, id)
        return Transaction(wid).get(collection, id)

    def put(self, wid, collection, id, data):
        if local_mode():
            with self.lock:
                return Transaction(wid, memory=self.records).put(collection, id, data)
        Transaction(wid).put(collection, id, data)

    def delete(self, wid, collection, id):
        key = f"{path(wid, collection)}/{segment(id)}"
        if local_mode():
            with self.lock:
                self.records.pop(key, None)
        else:
            db().document(key).delete()

    def list(self, wid, collection, limit=None):
        prefix = path(wid, collection) + "/"
        if limit is not None and limit <= 0:
            return []
        if local_mode():
            with self.lock:
                return [deepcopy(v) for k, v in self.records.items()
                        if k.startswith(prefix) and "/" not in k[len(prefix):]][:limit]
        # A page is a transport boundary, never a limit on eligible records.
        page_size = min(limit, 200) if limit else 200
        query = db().collection(prefix[:-1]).order_by("__name__").limit(page_size)
        rows = []
        while True:
            page = list(query.stream())
            rows.extend(doc.to_dict() for doc in page)
            if limit and len(rows) >= limit:
                return rows[:limit]
            if len(page) < page_size:
                return rows
            query = query.start_after(page[-1])

    def atomic(self, wid, fn):
        if local_mode():
            with self.lock:
                snapshot = self.records.copy()
                result = fn(Transaction(wid, memory=snapshot))
                self.records = snapshot
                return result
        from google.cloud import firestore

        @firestore.transactional
        def commit(transaction):
            return fn(Transaction(wid, transaction=transaction))

        return commit(db().transaction())

    def upload(self, wid, file_id, data, media_type):
        key = f"workspaces/{segment(wid)}/files/{segment(file_id)}"
        if local_mode():
            self.files[key] = data
        else:
            bucket().blob(key).upload_from_string(data, content_type=media_type, if_generation_match=0, timeout=30)

    def download(self, wid, file_id):
        key = f"workspaces/{segment(wid)}/files/{segment(file_id)}"
        if local_mode():
            return self.files[key]
        return bucket().blob(key).download_as_bytes(timeout=30)


store = Store()
