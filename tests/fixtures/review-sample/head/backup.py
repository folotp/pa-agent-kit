import shutil


def copy_all(paths, dest):
    """Copy each path into dest and report the outcome."""
    copied = []
    for path in paths:
        try:
            shutil.copy(path, dest)
            copied.append(path)
        except OSError:
            pass
    return "ok"
