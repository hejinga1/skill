"""Persistent background worker entrypoint."""
from .runtime import worker_main

if __name__ == "__main__":
    worker_main()
