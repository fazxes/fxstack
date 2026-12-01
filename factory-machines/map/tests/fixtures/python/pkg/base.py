def atomic_write(path, text):
    with open(path, "w") as handle:
        handle.write(text)


def touch(path):
    atomic_write(path, "")
