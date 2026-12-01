def atomic_write(path, text):
    return (path, text)


def use():
    return atomic_write("c", "d")
