"""Small, dependency-free error contract shared by Blender handlers."""


class AgentError(Exception):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code = code
        self.details = details


def require(condition, code, message, **details):
    if not condition:
        raise AgentError(code, message, **details)
