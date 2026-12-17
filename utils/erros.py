"""Somente mensagens controladas pela aplicação são apresentadas ao usuário."""


class FormularioInvalido(ValueError):
    pass


class LoginRecusado(Exception):
    pass


class ConfiguracaoInvalida(ValueError):
    pass


class InfraestruturaIndisponivel(RuntimeError):
    pass
