from .base import atomic_write


def save(path):
    atomic_write(path, "saved")


class Store:
    def write(self, path):
        atomic_write(path, "stored")

    def flush(self):
        self.write("/tmp/flush")
