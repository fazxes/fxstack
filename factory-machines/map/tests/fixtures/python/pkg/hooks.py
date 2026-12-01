from pkg import base


def register(fn):
    return fn


@register
def on_save(path):
    return path


def retry(path, callback=None):
    return callback(path) if callback else path


def notify(path):
    return path


def run(path):
    return retry(path, callback=notify)


def orphan(path):
    return path


TABLE = [base.touch]
