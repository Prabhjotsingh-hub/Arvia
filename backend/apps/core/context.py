import contextvars

_ctx = contextvars.ContextVar("arvia_request_context", default={})


def set_context(**values):
    return _ctx.set({**_ctx.get(), **values})


def reset_context(token):
    _ctx.reset(token)


def get_context():
    return _ctx.get()
