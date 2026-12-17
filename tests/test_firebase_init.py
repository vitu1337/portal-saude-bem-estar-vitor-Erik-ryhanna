"""Testes de inicialização sem rede ou credenciais reais."""
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

from config import firebase_config as config


class FirebaseInitTests(unittest.TestCase):
    def setUp(self):
        original = config._db
        self.addCleanup(config.set_db, original)
        config.set_db(None)
        self.firebase = ModuleType('firebase_admin')
        self.app = None
        self.client = object()
        self.firebase.get_app = Mock(side_effect=self.get_app)
        self.firebase.initialize_app = Mock(side_effect=self.initialize_app)
        self.firebase.firestore = SimpleNamespace(client=Mock(return_value=self.client))
        patcher = patch.dict(sys.modules, {'firebase_admin': self.firebase})
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(config, '_carregar_credenciais', return_value=object())
        patcher.start()
        self.addCleanup(patcher.stop)

    def get_app(self):
        if self.app is None:
            raise ValueError('App inexistente')
        return self.app

    def initialize_app(self, *args):
        time.sleep(0.02)
        if self.app is not None:
            raise ValueError('App já existe')
        self.app = object()
        return self.app

    def test_requisicoes_simultaneas_inicializam_uma_vez(self):
        with ThreadPoolExecutor(max_workers=16) as pool:
            clientes = list(pool.map(lambda _: config.get_db(), range(32)))
        self.assertTrue(all(c is self.client for c in clientes))
        self.firebase.initialize_app.assert_called_once()
        self.firebase.firestore.client.assert_called_once_with(app=self.app)

    def test_reutiliza_app_existente(self):
        self.app = object()
        self.assertIs(config.get_db(), self.client)
        self.firebase.initialize_app.assert_not_called()
        self.firebase.firestore.client.assert_called_once_with(app=self.app)

    def test_recupera_app_criado_por_outro_modulo(self):
        def concorrente(*args):
            self.app = object()
            raise ValueError('App já existe')
        self.firebase.initialize_app.side_effect = concorrente
        self.assertIs(config.get_db(), self.client)
        self.firebase.firestore.client.assert_called_once_with(app=self.app)

    def test_nao_esconde_erro_real(self):
        self.firebase.initialize_app.side_effect = ValueError('Credencial inválida')
        with self.assertRaisesRegex(ValueError, 'Credencial inválida'):
            config.get_db()
