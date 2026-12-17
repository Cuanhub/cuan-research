import os

# The read-only venue client spaces its requests for the real API; the fakes
# in these tests answer at once.
os.environ.setdefault("LEVELS_MIN_REQUEST_GAP_SEC", "0")
