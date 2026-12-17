"""Firestore em memória, só com o necessário para os testes (create/get/set/update/delete/where/stream)."""
import copy
import threading

from config.firebase_config import AlreadyExists


class Snap:
    def __init__(self, id_, data):
        self.id, self._data, self.exists = id_, data, data is not None

    def to_dict(self):
        return copy.deepcopy(self._data) if self._data is not None else None


class DocRef:
    def __init__(self, store, id_):
        self._store, self.id = store, id_

    def get(self, transaction=None):
        return Snap(self.id, self._store.get(self.id))

    def create(self, data):
        if self.id in self._store:
            raise AlreadyExists(self.id)
        self._store[self.id] = copy.deepcopy(data)

    def set(self, data):
        self._store[self.id] = copy.deepcopy(data)

    def update(self, data):
        if self.id not in self._store:
            raise KeyError(self.id)
        self._store[self.id].update(copy.deepcopy(data))

    def delete(self):
        self._store.pop(self.id, None)


class Query:
    def __init__(self, store, filtros=(), limite=None):
        self._store, self._filtros = store, tuple(filtros)
        self._limite = limite

    def where(self, *, filter):
        campo, op, valor = filter.field_path, filter.op_string, filter.value
        assert op == "=="
        return Query(self._store, self._filtros + ((campo, valor),), self._limite)

    def limit(self, n):
        return Query(self._store, self._filtros, n)

    def stream(self, transaction=None):
        itens = [Snap(id_, d) for id_, d in list(self._store.items()) if all(d.get(c) == v for c, v in self._filtros)]
        yield from itens[:self._limite]


class Collection(Query):
    def document(self, id_):
        return DocRef(self._store, id_)


class FakeDB:
    def __init__(self):
        self._cols = {}
        self._lock = threading.RLock()

    def collection(self, nome):
        return Collection(self._cols.setdefault(nome, {}))

    def dump(self, nome):
        return self._cols.get(nome, {})

    def executar_transacao(self, operacao):
        with self._lock:
            anterior = copy.deepcopy(self._cols)
            try:
                return operacao(FakeTransaction())
            except Exception:
                self._cols = anterior
                raise


class FakeTransaction:
    def create(self, ref, dados): ref.create(dados)
    def update(self, ref, dados): ref.update(dados)
    def delete(self, ref): ref.delete()
